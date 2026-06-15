# =========================================================
# PDF SEARCH  —  Chunk-level Keyword RAG (BM25)
# =========================================================
#
# Uses data/pdf_index.json built by scripts/build_pdf_index.py.
# The index is CHUNK-LEVEL and each record has:
#   {
#     "chunk_id": ...,
#     "q_no": ...,
#     "subject": ...,
#     "ministry": ...,
#     "date": ...,
#     "chunk_type": "question|answer|annexure|table|table_row",
#     "text": ...
#   }
#
# Public API (FastAPI compatibility):
#   - load_index()
#   - get_context(query) -> (context_str, sources_list)
#

import json
import logging
import os
import re
from typing import Any

from rank_bm25 import BM25Okapi

from config import PDF_INDEX_PATH, TOP_K, MAX_CHARS_PER_PDF

# MongoDB configuration - try to load from MongoDB first
# Check env var at import time; lazily import to allow JSON-only mode
_MONGO_READ_ENABLED = os.getenv("MONGO_READ_ENABLED", "true").lower() == "true"
_mongo_reader = None  # Lazy-loaded function

if _MONGO_READ_ENABLED:
    try:
        from mongo.collections import get_pdf_chunks as _get_pdf_chunks
        _mongo_reader = _get_pdf_chunks
    except ImportError:
        _MONGO_READ_ENABLED = False

logger = logging.getLogger(__name__)

# Retrieval-time weighting to improve precision when chunk types differ in usefulness.
CHUNK_TYPE_BOOST = {
    "table_row": 1.30,
    "table": 1.15,
    "answer": 1.10,
    "annexure": 1.00,
    "question": 0.90,
}


STOPWORDS = {
    "what",
    "is",
    "the",
    "of",
    "a",
    "an",
    "and",
    "to",
    "in",
    "for",
    "on",
    "with",
    "status",
    "how",
    "why",
    "when",
    "where",
    "which",
    "are",
    "was",
    "were",
    "be",
    "been",
    "being",
    "that",
    "this",
    "it",
    "by",
    "from",
    "as",
    "at",
    "or",
    "about",
    "into",
    "their",
    "there",
    "any",
    "has",
    "have",
    "had",
    "under",
}

# ── Module-level state — reloaded on demand ──────────
# Note: we guard reload/search with a lock to avoid readers observing
# partially-updated globals during a live refresh.
import threading

_state_lock = threading.RLock()

_records: list[dict[str, Any]] = []
_bm25: BM25Okapi | None = None

# q_no -> chunks lookup (built at load time) for atomic reconstruction
_chunks_by_qno: dict[str, list[dict[str, Any]]] = {}

# === QUESTION-LEVEL BM25 INDEX ===
# Separate index for ranking ONLY question chunks (not tables/answers/annexures)
# This ensures ranking is based on question relevance, not table row keyword density
_question_records: list[dict[str, Any]] = []
_question_bm25: BM25Okapi | None = None



def _tokenize(text: str) -> list[str]:
    return [
        token
        for token in re.findall(r"\b[a-zA-Z0-9]+\b", (text or "").lower())
        if token and token not in STOPWORDS
    ]


def load_index() -> None:
    """Load pdf_index.json (or MongoDB) and build BM25 keyword index.

    This mutates module-level globals.
    Callers that need thread-safety should prefer reload_index().

    Priority: MongoDB (if enabled) > JSON file
    """
    global _records, _bm25, _chunks_by_qno, _question_records, _question_bm25

    logger.info("PIPELINE|LOAD_INDEX|path=%s", PDF_INDEX_PATH)

    all_records: list[dict[str, Any]] = []

    # Try MongoDB first if enabled
    if _MONGO_READ_ENABLED and _mongo_reader:
        try:
            collection = _mongo_reader()
            # Add diagnostic: warn if collection is large
            total_docs = collection.count_documents({})
            logger.info("PIPELINE|LOAD_INDEX|mongodb_total_docs=%d", total_docs)

            # Warn if large collection (potential memory issue)
            if total_docs > 50000:
                logger.warning(
                    "PIPELINE|LOAD_INDEX|large_collection|docs=%d - consider pagination",
                    total_docs
                )

            mongo_records = list(collection.find({}))
            if mongo_records:
                # Remove ObjectId from each document
                for doc in mongo_records:
                    doc.pop("_id", None)
                all_records = mongo_records
                logger.info("PIPELINE|LOAD_INDEX|source=mongodb|chunks=%d", len(all_records))
            else:
                logger.info("PIPELINE|LOAD_INDEX|mongodb_empty, trying JSON file")
        except Exception as e:
            logger.warning("PIPELINE|LOAD_INDEX|mongodb_error=%s, trying JSON file", e)

    # Fall back to JSON file if MongoDB is empty or disabled
    if not all_records:
        if not PDF_INDEX_PATH.exists():
            logger.warning(
                "pdf_index.json not found at %s. "
                "Run: python scripts/build_pdf_index.py — starting with empty index.",
                PDF_INDEX_PATH,
            )
            _records = []
            _bm25 = None
            _chunks_by_qno = {}
            return

        with open(PDF_INDEX_PATH, "r", encoding="utf-8") as f:
            all_records = json.load(f)
        logger.info("PIPELINE|LOAD_INDEX|source=json_file|chunks=%d", len(all_records))

    # Keep chunks with some text; atomic reconstruction will include all chunks for a selected q_no.
    _records = [r for r in all_records if (r.get("text") or "").strip()]

    skipped = len(all_records) - len(_records)
    logger.info("PIPELINE|LOAD_INDEX|chunks=%d|skipped=%d", len(_records), skipped)

    if not _records:
        logger.warning("No indexed chunks with text — search will return empty.")
        _bm25 = None
        _chunks_by_qno = {}
        return

    # BM25 corpus uses (subject, ministry, chunk_type, text)
    tokenized = [
        _tokenize(
            f"{r.get('subject','')} "
            f"{r.get('ministry','')} "
            f"{r.get('chunk_type','')} "
            f"{r.get('text','')}"
        )
        for r in _records
    ]

    _bm25 = BM25Okapi(tokenized)

    # === BUILD QUESTION-LEVEL BM25 INDEX ===
    # Filter to only question chunks for ranking
    global _question_records, _question_bm25
    _question_records = [r for r in _records if r.get("chunk_type") == "question"]

    if _question_records:
        q_tokenized = [
            _tokenize(
                f"{r.get('subject','')} "
                f"{r.get('ministry','')} "
                f"{r.get('text','')}"
            )
            for r in _question_records
        ]
        _question_bm25 = BM25Okapi(q_tokenized)
        logger.info("PIPELINE|QUESTION_BM25_READY|question_chunks=%d", len(_question_records))
    else:
        _question_bm25 = None
        logger.warning("PIPELINE|QUESTION_BM25|no_question_chunks_found")

    # Build q_no lookup for atomic question reconstruction
    _chunks_by_qno = {}
    for c in _records:
        q_no = str(c.get("q_no", ""))
        if not q_no:
            continue
        _chunks_by_qno.setdefault(q_no, []).append(c)

    logger.info("PIPELINE|BM25_READY|chunks=%d", len(_records))
    if _records:
        logger.info("Sample chunk type: %s", _records[0].get("chunk_type"))
        logger.info("First chunk: %s", _records[0])
    logger.info("Boost map: %s", CHUNK_TYPE_BOOST)


def _bm25_search(query: str, top_k: int) -> list[tuple[int, float]]:
    """Returns [(record_index, bm25_score), ...]."""
    if _bm25 is None:
        return []

    tokens = _tokenize(query)
    if not tokens:
        return []

    scores = _bm25.get_scores(tokens)
    ranked = sorted(enumerate(scores), key=lambda x: x[1], reverse=True)[:top_k]
    return [(idx, float(score)) for idx, score in ranked if score > 0]


def _question_bm25_search(query: str, top_k: int) -> list[tuple[int, float]]:
    """Question-level BM25 search: ranks ONLY question chunks.

    Returns [(question_record_index, bm25_score), ...] using _question_records index.
    """
    if _question_bm25 is None:
        return []

    tokens = _tokenize(query)
    if not tokens:
        return []

    scores = _question_bm25.get_scores(tokens)
    ranked = sorted(enumerate(scores), key=lambda x: x[1], reverse=True)[:top_k]
    return [(idx, float(score)) for idx, score in ranked if score > 0]


def search(query: str, top_k: int) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """Chunk-level BM25 retrieval (scores chunks).

    Thread-safe: captures immutable snapshot of _records while lock is held.
    Returns (results, chunks_by_qno_snapshot).
    """
    with _state_lock:
        if not _records:
            logger.warning("PIPELINE|SEARCH|status=empty_index")
            return [], {}

        hits = _bm25_search(query, top_k=top_k)

        # CRITICAL: create immutable snapshot while lock is held
        records_snapshot = list(_records)
        chunks_by_qno_snapshot = dict(_chunks_by_qno)

    logger.info("PIPELINE|SEARCH|query=%s|bm25_hits=%d", query, len(hits))

    results: list[dict[str, Any]] = []

    for idx, bm25_score in hits:
        # Use snapshot instead of live _records (lock may be released)
        if idx >= len(records_snapshot):
            continue
        record = records_snapshot[idx].copy()
        bm25_score_f = float(bm25_score)

        chunk_type = str(record.get("chunk_type", ""))
        boost = float(CHUNK_TYPE_BOOST.get(chunk_type, 1.0))

        boosted_score = bm25_score_f * boost
        record["bm25_score"] = round(bm25_score_f, 6)
        record["score"] = round(boosted_score, 6)

        results.append(record)

    return results, chunks_by_qno_snapshot


def _format_record_for_context(record: dict[str, Any], *, truncate: bool = True) -> str:
    """Format a single chunk.

    truncate=True keeps existing behavior.
    truncate=False is required so selected question evidence is never reduced.
    """
    text = record.get("text", "") or ""
    if truncate and len(text) > MAX_CHARS_PER_PDF:
        text = text[:MAX_CHARS_PER_PDF] + "\n...[truncated]"

    return (
        f"[{record.get('chunk_type','')}]\n"
        f"{text}"
    )


def get_context(query: str) -> tuple[str, list[dict[str, Any]]]:
    """Return (context_string_for_prompt, sources_list).

    Thread-safe: uses snapshot from search() and deduplicates sources
    to show one source per parliamentary question.
    """

    # Keep a consistent snapshot of the in-memory state for the whole retrieval.
    # IMPORTANT: Use question-level BM25 to rank ONLY question chunks.
    # This prevents table rows from incorrectly winning ranking over actual questions.
    with _state_lock:
        question_chunks_snapshot = list(_question_records)
        chunks_by_qno_snapshot = dict(_chunks_by_qno)
        question_bm25_ready = _question_bm25 is not None
        # Also check regular BM25 for fallback
        regular_bm25_ready = _bm25 is not None
        records_snapshot = list(_records) if _records else []

    # Fallback to regular BM25 if question BM25 not ready (e.g., for uploaded PDFs)
    if not question_bm25_ready or not question_chunks_snapshot:
        if regular_bm25_ready and records_snapshot:
            logger.warning("PIPELINE|GET_CONTEXT|falling_back_to_regular_bm25")
            # Use regular search as fallback - get TOP_K questions via BM25
            hits = _bm25_search(query, top_k=TOP_K)

            # Get q_nos from hits and get ALL chunks per question
            seen_qnos = set()
            ordered_qnos = []
            for idx, bm25_score in hits:
                if idx >= len(records_snapshot):
                    continue
                record = records_snapshot[idx]
                q_no = str(record.get("q_no", ""))
                if q_no and q_no not in seen_qnos:
                    seen_qnos.add(q_no)
                    ordered_qnos.append(q_no)

            # Build context: ALL chunks per question (same as main path)
            priority = {
                "question": 0,
                "answer": 1,
                "annexure": 2,
                "table": 3,
                "table_row": 4,
            }

            blocks: list[str] = []
            sources = []
            for q_no in ordered_qnos:
                full_chunks = chunks_by_qno_snapshot.get(str(q_no), [])
                if not full_chunks:
                    continue

                def _chunk_sort_key(c: dict[str, Any]):
                    ct = str(c.get("chunk_type", ""))
                    return (
                        priority.get(ct, 999),
                        float(c.get("seq", 0.0)),
                        str(c.get("chunk_id", "")),
                    )

                full_chunks_sorted = sorted(full_chunks, key=_chunk_sort_key)

                subject = str(full_chunks_sorted[0].get("subject", ""))
                ministry = str(full_chunks_sorted[0].get("ministry", ""))

                evidence_lines: list[str] = []
                for c in full_chunks_sorted:
                    evidence_lines.append(_format_record_for_context(c, truncate=False))
                    sources.append(c)

                blocks.append(
                    "\n".join(
                        [
                            "=" * 58,
                            f"QUESTION {q_no}",
                            f"SUBJECT: {subject}",
                            f"MINISTRY: {ministry}",
                            "",
                            "\n\n".join(evidence_lines),
                        ]
                    )
                )

            context = "\n\n".join(blocks)
            return context, sources
        else:
            logger.warning("PIPELINE|GET_CONTEXT|no_bm25_available")
            return "", []

    # Run BM25 against question chunks only (not tables/answers/annexures)
    top_k_questions = max(TOP_K * 4, 20)
    question_hits = _question_bm25_search(query, top_k=top_k_questions)
    total_candidates = len(question_hits)
    logger.info("PIPELINE|QUESTION_RETRIEVE|query=%s|candidates=%d", query[:50], total_candidates)

    # Build question scores from question chunk hits (map from _question_records index)
    question_best_score: dict[str, float] = {}
    for q_idx, bm25_score in question_hits:
        if q_idx >= len(question_chunks_snapshot):
            continue
        q_chunk = question_chunks_snapshot[q_idx]
        q_no = str(q_chunk.get("q_no", ""))
        if not q_no:
            continue
        question_best_score[q_no] = max(question_best_score.get(q_no, 0.0), float(bm25_score))

    if not question_best_score:
        logger.warning("PIPELINE|GET_CONTEXT|no_question_matches|query=%s", query[:50])
        return "", []

    # Select top questions by question score (BEFORE building context)
    # This must be done BEFORE observability logging
    ordered_qnos = sorted(question_best_score.keys(), key=lambda q: -question_best_score[q])[:TOP_K]

    # === OBSERVABILITY: Log selection details ===
    top_3_scores = sorted(question_best_score.values(), reverse=True)[:3]
    selected_count = min(len(question_best_score), TOP_K)
    logger.info(
        "PIPELINE|QUESTION_RETRIEVAL|query=%s|candidates=%d|selected=%d|selected_qnos=%s|top_scores=%s",
        query[:50],
        total_candidates,
        selected_count,
        list(ordered_qnos[:5]),
        [round(s, 2) for s in top_3_scores]
    )

    # Priority of chunk types within each question
    priority = {
        "question": 0,
        "answer": 1,
        "annexure": 2,
        "table": 3,
        "table_row": 4,
    }

    # For each selected q_no, use ALL chunks in that q_no (atomic reconstruction)
    blocks: list[str] = []
    for q_no in ordered_qnos:
        full_chunks = chunks_by_qno_snapshot.get(str(q_no), [])
        if not full_chunks:
            continue

        # Sort within question by required chunk type order, and then preserve doc order using seq when available.
        def _chunk_sort_key(c: dict[str, Any]):
            ct = str(c.get("chunk_type", ""))
            return (
                priority.get(ct, 999),
                float(c.get("seq", 0.0)),
                str(c.get("chunk_id", "")),
            )

        full_chunks_sorted = sorted(full_chunks, key=_chunk_sort_key)

        subject = str(full_chunks_sorted[0].get("subject", ""))
        ministry = str(full_chunks_sorted[0].get("ministry", ""))

        evidence_lines: list[str] = []
        for c in full_chunks_sorted:
            evidence_lines.append(_format_record_for_context(c, truncate=False))

        blocks.append(
            "\n".join(
                [
                    "=" * 58,
                    f"QUESTION {q_no}",
                    f"SUBJECT: {subject}",
                    f"MINISTRY: {ministry}",
                    "",
                    "\n\n".join(evidence_lines),
                ]
            )
        )

    context = "\n\n".join(blocks)
    logger.info("PIPELINE|CONTEXT|unique_q_nos=%d|char_count=%d", len(ordered_qnos), len(context))

    # Build sources from question-level ranking results
    # Use question_best_score for ranking, get metadata from chunks_by_qno_snapshot
    seen_qnos: set[str] = set()
    sources: list[dict[str, Any]] = []

    # Sort ordered_qnos by question score descending
    for q_no in ordered_qnos:
        if q_no in seen_qnos:
            continue
        seen_qnos.add(q_no)

        # Get metadata from first chunk in that question
        question_chunks = chunks_by_qno_snapshot.get(q_no, [])
        if not question_chunks:
            continue
        first_chunk = question_chunks[0]

        sources.append({
            "q_no": q_no,
            "subject": first_chunk.get("subject", ""),
            "ministry": first_chunk.get("ministry", ""),
            "date": first_chunk.get("date", ""),
            "score": question_best_score.get(q_no, 0.0),
            "bm25_score": question_best_score.get(q_no, 0.0),
            "semantic_score": 0.0,
            "rerank_score": 0.0,
            "pdf_url": first_chunk.get("pdf_url", ""),
        })

    logger.info("PIPELINE|SOURCES|unique_questions=%d", len(sources))

    return context, sources


def reload_index() -> dict[str, Any]:
    """Reload BM25 data structures from the latest pdf_index.json.

    Behavior:
      - Thread-safe (blocks concurrent retrievals while rebuilding)
      - Returns status payload for FastAPI.

    Note:
      - This reloads only the BM25 keyword index (pdf_index.json).
      - pdf_json.json used by the sidebar is updated by indexing scripts.
    """
    try:
        # Rebuild in-place under lock to avoid readers observing
        # partially-updated globals.
        with _state_lock:
            load_index()
            logger.info("PIPELINE|RELOAD|chunks=%d|question_chunks=%d", len(_records), len(_question_records))
            return {
                "success": True,
                "message": "Index reloaded",
                "chunks": len(_records),
                "question_chunks": len(_question_records),
            }

    except Exception as e:
        logger.exception("reload_index failed: %s", e)
        return {
            "success": False,
            "message": "Index reload failed",
            "error": str(e),
        }


