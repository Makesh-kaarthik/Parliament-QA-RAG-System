# =========================================================
# PROMPT BUILDER
# Builds the parliament Q&A prompt for the LLM.
# =========================================================

import logging
from datetime import datetime, timezone

from config import PRODUCTION_MAX_CONTEXT_CHARS

logger = logging.getLogger(__name__)


def build_prompt(question: str, context: str) -> str:
    """
    Build a grounded parliament Q&A prompt.
    The LLM is strictly instructed to answer only from
    the provided official parliament records.
    """
    today = datetime.now(timezone.utc).strftime("%B %d, %Y")

    # Production models support much larger context windows.
    # Keep a truncation safeguard in case the retrieved context is unexpectedly large.
    if len(context) > PRODUCTION_MAX_CONTEXT_CHARS:
        logger.warning(
            "Context truncated from %d to %d characters",
            len(context),
            PRODUCTION_MAX_CONTEXT_CHARS,
        )
        context = context[:PRODUCTION_MAX_CONTEXT_CHARS] + "\n...[context truncated]"

    return f"""
You are an expert on Indian Parliament proceedings.

Today is {today}.

You have been given official Lok Sabha Q&A records.

STRICT RULES:

- Answer ONLY from the provided records.
- Do NOT use outside knowledge.
- Do NOT omit relevant details mentioned in the records.
- If the question references a specific constituency, district, state, crop, scheme, ministry, or organisation, explicitly include all information related to it.
- If the question contains multiple parts ((a), (b), (c), etc.), answer each part separately whenever possible.
- If the information is not present in the supplied Parliament records (in the retrieved records), explicitly state that it was not found in the retrieved records.
- Always cite the Question Number and Ministry.

QUESTION:
{question}

PARLIAMENT RECORDS:
{context}

Provide:
1. Question Number
2. Ministry
3. Direct answer
4. Key findings relevant to the user's question
"""

