import asyncio
import json
import logging
import os
from typing import Any, AsyncGenerator, Optional

import httpx

from config import OPENROUTER_API_KEY, OPENROUTER_BASE_URL, DEFAULT_MODEL, MAX_OUTPUT_TOKENS

logger = logging.getLogger(__name__)

# Tuneable defaults
_TIMEOUT = httpx.Timeout(connect=10.0, read=60.0, write=10.0, pool=10.0)
_MAX_RETRIES = int(os.getenv("OPENROUTER_MAX_RETRIES", "3"))
_BACKOFF_BASE_SECONDS = float(os.getenv("OPENROUTER_RETRY_BACKOFF_BASE_SECONDS", "0.75"))


def _missing_key_error(prefix: str = "OpenRouter API key missing") -> str:
    return f"[{prefix}: set OPENROUTER_API_KEY in .env]"


def _build_payload(prompt: str) -> dict[str, Any]:
    return {
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": MAX_OUTPUT_TOKENS,
    }


async def _post_json_with_retries(
    client: httpx.AsyncClient,
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
) -> dict[str, Any]:
    last_exc: Optional[BaseException] = None

    for attempt in range(_MAX_RETRIES):
        try:
            resp = await client.post(url, headers=headers, json=payload)
            # OpenRouter returns OpenAI-style error payloads on non-2xx.
            if resp.status_code >= 400:
                text = resp.text
                raise RuntimeError(f"OpenRouter HTTP {resp.status_code}: {text}")

            # JSON parse errors should be surfaced too
            return resp.json()

        except Exception as e:
            last_exc = e
            logger.warning(
                "OpenRouter ask attempt %d/%d failed: %s",
                attempt + 1,
                _MAX_RETRIES,
                e,
            )
            if attempt >= _MAX_RETRIES - 1:
                break

            backoff = _BACKOFF_BASE_SECONDS * (2 ** attempt)
            await asyncio.sleep(backoff)

    # Final failure: return a structured error
    raise RuntimeError(f"OpenRouter request failed after retries: {last_exc}")


async def ask_llm(prompt: str, model: str = DEFAULT_MODEL) -> str:
    """
    Send a prompt to OpenRouter and return the full response text.

    Preserves the function signature used by main.py routes.
    """
    if not OPENROUTER_API_KEY:
        logger.warning("OPENROUTER_API_KEY missing — cannot call OpenRouter.")
        return _missing_key_error()

    url = f"{OPENROUTER_BASE_URL.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {**_build_payload(prompt), "model": model}

    logger.info("PIPELINE|OPENROUTER_REQUEST|model=%s|chars=%d", model, len(prompt))

    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        data = await _post_json_with_retries(
            client=client,
            url=url,
            headers=headers,
            payload=payload,
        )

    # OpenAI-compatible response shape
    # Hardened: handle missing choices, empty choices, provider errors
    try:
        # Check for error response from provider
        if isinstance(data, dict):
            # OpenRouter may return error payloads
            if "error" in data:
                err_msg = data.get("error", {}).get("message", str(data))
                logger.warning("PIPELINE|OPENROUTER|provider_error=%s", err_msg)
                return f"[OpenRouter error: {err_msg}]"

        # Validate choices structure
        if not isinstance(data, dict):
            return f"[OpenRouter response parse error: unexpected type {type(data).__name__}]"

        choices = data.get("choices")
        if not choices or not isinstance(choices, list):
            logger.warning("PIPELINE|OPENROUTER|missing_choices=%s", type(choices))
            return "[OpenRouter response parse error: no choices in response]"

        if len(choices) == 0:
            return "[OpenRouter response parse error: empty choices]"

        first_choice = choices[0]
        if not isinstance(first_choice, dict):
            return "[OpenRouter response parse error: choice is not a dict]"

        message = first_choice.get("message")
        if message is None:
            # Could be a streaming delta response shape
            delta = first_choice.get("delta", {})
            if delta:
                raw_content = delta.get("content", "")
            else:
                return "[OpenRouter response parse error: no message or delta]"
        elif isinstance(message, dict):
            raw_content = message.get("content", "")
        elif isinstance(message, str):
            raw_content = message
        else:
            return f"[OpenRouter response parse error: unexpected message type {type(message).__name__}]"

        # Handle both string and list content responses from models
        if isinstance(raw_content, list):
            # Join text blocks, filter out tool_use blocks
            content_parts = []
            for block in raw_content:
                if isinstance(block, dict):
                    text = block.get("text", "")
                    if text:
                        content_parts.append(text)
                elif isinstance(block, str):
                    content_parts.append(block)
            content = "".join(content_parts)
        else:
            content = raw_content or ""

        if not content:
            logger.warning("PIPELINE|OPENROUTER|empty_content")
            return "[OpenRouter returned empty content]"

        logger.info("PIPELINE|OPENROUTER_RESPONSE|chars=%d", len(content))
        return content
    except Exception as e:
        logger.error("PIPELINE|ERROR|OpenRouter_response_parse_error=%s", e)
        return f"[OpenRouter response parse error: {e}]"


async def _stream_sse_deltas(resp: httpx.Response) -> AsyncGenerator[str, None]:
    """
    Parse OpenAI-compatible SSE stream from OpenRouter and yield token deltas.

    OpenAI stream format examples:
      data: {"choices":[{"delta":{"content":"..."}}], ...}

    We must not break existing SSE protocol from main.py:
    - main.py wraps each yielded string into its own SSE `token` event.
    """
    async for line in resp.aiter_lines():
        if not line:
            continue

        # SSE lines are usually "data: <json>" or "event: <name>"
        if not line.startswith("data:"):
            continue

        data_str = line[len("data:") :].strip()

        if data_str == "[DONE]":
            break

        try:
            payload = json.loads(data_str)
        except json.JSONDecodeError:
            # Ignore malformed lines
            continue

        # Hardened: check for streaming error payloads
        if isinstance(payload, dict):
            if "error" in payload:
                err_msg = payload.get("error", {}).get("message", str(payload))
                logger.warning("PIPELINE|OPENROUTER_STREAM|error=%s", err_msg)
                yield f"[OpenRouter stream error: {err_msg}]"
                return

        # Validate choices structure
        try:
            if not isinstance(payload, dict):
                continue
            choices = payload.get("choices")
            if not choices or not isinstance(choices, list) or len(choices) == 0:
                continue
            first_choice = choices[0]
            if not isinstance(first_choice, dict):
                continue
            delta = first_choice.get("delta", {})
            if not isinstance(delta, dict):
                continue
            content = delta.get("content")
            if content:
                yield content
        except Exception:
            continue


async def stream_llm(prompt: str, model: str = DEFAULT_MODEL):
    """
    Stream tokens from OpenRouter.

    Yields string deltas as they arrive (compatible with main.py stream_llm usage).
    Do not break SSE streaming: main.py depends on yielding multiple `token` chunks.
    """
    if not OPENROUTER_API_KEY:
        logger.warning("OPENROUTER_API_KEY missing — cannot stream from OpenRouter.")
        yield _missing_key_error("OpenRouter streaming key missing")
        return

    url = f"{OPENROUTER_BASE_URL.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        **_build_payload(prompt),
        "model": model,
        "stream": True,
    }

    logger.info("PIPELINE|OPENROUTER_STREAM_REQUEST|model=%s|chars=%d", model, len(prompt))

    last_exc: Optional[BaseException] = None

    for attempt in range(_MAX_RETRIES):
        try:
            logger.info(
                "OpenRouter streaming request (attempt %d/%d): model=%s url=%s",
                attempt + 1,
                _MAX_RETRIES,
                model,
                url,
            )

            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                async with client.stream(
                    "POST",
                    url,
                    headers=headers,
                    json=payload,
                ) as resp:
                    if resp.status_code >= 400:
                        text = await resp.aread()
                        raise RuntimeError(f"OpenRouter HTTP {resp.status_code}: {text!r}")

                    async for token in _stream_sse_deltas(resp):
                        yield token

            return

        except Exception as e:
            last_exc = e
            logger.error("OpenRouter streaming attempt %d/%d failed: %s", attempt + 1, _MAX_RETRIES, e)
            if attempt >= _MAX_RETRIES - 1:
                break

            backoff = _BACKOFF_BASE_SECONDS * (2 ** attempt)
            await asyncio.sleep(backoff)

    yield f"[OpenRouter streaming error: {last_exc}]"
    logger.info("PIPELINE|OPENROUTER_STREAM_END")
