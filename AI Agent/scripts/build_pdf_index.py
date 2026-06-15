# =========================================================
# BUILD PDF INDEX  —  Chunk-level extraction for BM25
# =========================================================
#
# IMPORTANT FRESH-REBUILD GUARANTEE (required for range-limited indexing):
#   - Never reuses an existing pdf_index.json
#   - Never resumes from already-indexed q_no
#   - Always rebuilds from scratch on every run
#   - Therefore, smaller XLSX ranges cannot leak stale records.
#
# Output format (CHUNKS only):
#   {
#     "chunk_id": "...",
#     "q_no": "...",
#     "subject": "...",
#     "ministry": "...",
#     "date": "...",
#     "chunk_type": "question|answer|annexure|table|table_row",
#     "text": "..."
#   }
#
# Tables:
#   - Render full table as markdown in a "table" chunk (optional)
#   - Create one chunk per table row as "table_row" with:
#       text: compact keyword-ish + natural language fact sentence
#
# Usage:  python scripts/build_pdf_index.py
# =========================================================


import io
import json
import sys
import time
from pathlib import Path
from datetime import datetime
import os

import pdfplumber
import requests
import uuid
import argparse

# MongoDB configuration
_MONGO_WRITE_ENABLED = os.getenv("MONGO_WRITE_ENABLED", "true").lower() == "true"

if _MONGO_WRITE_ENABLED:
    try:
        from mongo.collections import get_pdf_chunks
    except ImportError:
        _MONGO_WRITE_ENABLED = False

ROOT_DIR = Path(__file__).parent.parent
DEFAULT_RECORDS_JSON = ROOT_DIR / "data" / "parliament_records.json"
DEFAULT_OUTPUT_JSON = ROOT_DIR / "data" / "pdf_index.json"

DELAY = 1.2
RETRIES = 3
TIMEOUT = 30
SAVE_EVERY = 10  # keep periodic saves, but always start from scratch

# Table extraction settings
MAX_TABLE_ROWS = 50
MAX_TABLES_PER_PAGE = 3

# Chunk sizing
MAX_PROSE_CHARS_PER_SECTION = 6000
MAX_QUESTION_CHARS = 800

# Temp.txt path for observability logs persistence
TEMP_LOG_PATH = ROOT_DIR / "Temp.txt"

# Max Temp.txt size before rotation (1MB)
MAX_TEMP_SIZE_BYTES = 1024 * 1024


def _log_to_temp_and_print(prefix: str, message: str):
    """Write to Temp.txt and print for console visibility."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_line = f"[{timestamp}] {prefix} {message}"
    print(log_line)
    try:
        # Check file size and rotate if too large
        if TEMP_LOG_PATH.exists():
            try:
                if TEMP_LOG_PATH.stat().st_size > MAX_TEMP_SIZE_BYTES:
                    # Rotate: keep last 200 lines
                    with open(TEMP_LOG_PATH, "r", encoding="utf-8") as f:
                        lines = f.readlines()
                    with open(TEMP_LOG_PATH, "w", encoding="utf-8") as f:
                        f.writelines(lines[-200:])
            except Exception:
                pass  # Ignore rotation errors

        with open(TEMP_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(log_line + "\n")
    except Exception:
        pass  # Don't fail on logging errors


HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--records-json", "--input", dest="records_json", default=str(DEFAULT_RECORDS_JSON))
    p.add_argument("--output-json", "--output", dest="output_json", default=str(DEFAULT_OUTPUT_JSON))
    p.add_argument("--max-questions", dest="max_questions", type=int, default=0)
    return p.parse_args()


def _normalize_max_questions(v: int) -> int | None:
    if v is None:
        return None
    try:
        v = int(v)
    except Exception:
        return None
    return None if v <= 0 else v


def download_pdf(url: str):
    for attempt in range(1, RETRIES + 1):
        try:
            r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
            if r.status_code == 200 and r.content:
                return r.content
            print(f"    WARNING: HTTP {r.status_code} (attempt {attempt})")
        except requests.RequestException as e:
            print(f"    WARNING: {e} (attempt {attempt})")
        if attempt < RETRIES:
            time.sleep(2 * attempt)
    return None


def _collapse_cell(cell) -> str:
    if cell is None:
        return ""
    return str(cell).replace("\n", " ").strip()


def _table_to_markdown(table: list[list]) -> str:
    """Convert a pdfplumber table into a clean markdown table."""
    if not table:
        return ""

    cleaned = [[_collapse_cell(c) for c in row] for row in table]

    if not cleaned or len(cleaned[0]) < 2:
        return ""

    truncated = False
    if len(cleaned) > MAX_TABLE_ROWS + 1:
        cleaned = cleaned[: MAX_TABLE_ROWS + 1]
        truncated = True

    header = cleaned[0]
    if all(h == "" for h in header):
        header = [f"Col{i + 1}" for i in range(len(header))]
        body = cleaned[1:]
    else:
        body = cleaned[1:]

    col_count = len(header)

    lines: list[str] = []
    lines.append("| " + " | ".join(header) + " |")
    lines.append("| " + " | ".join(["---"] * col_count) + " |")

    for row in body:
        padded = (row + [""] * col_count)[:col_count]
        lines.append("| " + " | ".join(padded) + " |")

    if truncated:
        lines.append(f"| *(table truncated at {MAX_TABLE_ROWS} rows)* |")

    return "\n".join(lines)


def _compact_row_text(header: list[str], row: list[str]) -> tuple[str, str]:
    """Return (compact_text_for_bm25, natural_language_text)."""
    header = [str(h).strip() for h in header]
    row = [str(c).strip() for c in row]

    if len(row) < len(header):
        row = row + [""] * (len(header) - len(row))
    row = row[: len(header)]

    pairs = [(header[i], row[i]) for i in range(len(header)) if row[i] != ""]
    if not pairs:
        return "", ""

    compact_parts: list[str] = []
    nl_parts: list[str] = []

    for label, value in pairs:
        label_clean = label.lower().replace("_", " ").strip()
        compact_parts.append(f"{label_clean} {value}")
        nl_parts.append(f"{label} {value}")

    compact_text = " ".join(compact_parts)
    nl_text = " ".join(nl_parts) + "."
    return compact_text, nl_text


def _table_to_table_row_chunks(
    *,
    q_no: str,
    subject: str,
    ministry: str,
    date: str,
    table: list[list],
    table_idx: int,
) -> list[dict]:
    """Create one table_row chunk per table row."""
    if not table:
        return []

    cleaned = [[_collapse_cell(c) for c in row] for row in table]
    if not cleaned or len(cleaned[0]) < 2:
        return []

    truncated = False
    if len(cleaned) > MAX_TABLE_ROWS + 1:
        cleaned = cleaned[: MAX_TABLE_ROWS + 1]
        truncated = True

    header = cleaned[0]
    body = cleaned[1:]

    if all(h == "" for h in header):
        header = [f"Col{i + 1}" for i in range(len(header))]

    chunks: list[dict] = []
    for row_idx, row in enumerate(body, 1):
        compact, nl = _compact_row_text(header, row)
        if not compact and not nl:
            continue

        chunk_id = f"{q_no}|{table_idx}|row{row_idx}|{uuid.uuid4().hex[:8]}"

        text = compact
        if nl:
            text = (text + "\n" + nl).strip()

        # Keep row even on last-row truncation.
        if truncated and row_idx == len(body):
            pass

        chunks.append(
            {
                "chunk_id": chunk_id,
                "q_no": q_no,
                "subject": subject,
                "ministry": ministry,
                "date": date,
                "chunk_type": "table_row",
                "text": text,
            }
        )

    return chunks


def _extract_text_and_tables(pdf_bytes: bytes) -> tuple[str, list[tuple[int, str, list[list]]]]:
    """
    Returns:
      prose_text: extracted prose (tables excluded)
      tables: list of (table_idx, markdown_table, raw_table_matrix)
    """
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            prose_parts: list[str] = []
            tables_out: list[tuple[int, str, list[list]]] = []

            table_global_idx = 0

            for _, page in enumerate(pdf.pages, 1):
                tables_on_page = page.extract_tables() or []

                for table in tables_on_page[:MAX_TABLES_PER_PAGE]:
                    md = _table_to_markdown(table)
                    if md:
                        table_global_idx += 1
                        tables_out.append((table_global_idx, md, table))

                # Exclude table bboxes from prose
                page_text_obj = page
                for table_obj in (page.find_tables() or []):
                    try:
                        bbox = table_obj.bbox
                        page_text_obj = page_text_obj.outside_bbox(bbox)
                    except Exception:
                        pass

                prose = (page_text_obj.extract_text() or "").strip()
                if prose:
                    prose_parts.append(prose)

            prose_text = "\n\n".join(prose_parts)
            return prose_text, tables_out

    except Exception as e:
        print(f"    WARNING: Extraction error: {e}")
        return "", []


def main():
    args = _parse_args()
    records_json = Path(args.records_json)
    output_json = Path(args.output_json)
    max_questions = _normalize_max_questions(args.max_questions)

    if not records_json.exists():
        print(f"ERROR: {records_json} not found.")
        print("Run scripts/export_json_dataset.py first.")
        sys.exit(1)

    output_json.parent.mkdir(exist_ok=True)

    print(f"\n{'=' * 60}")
    print("  PARLIAMENT PDF INDEX BUILDER  (fresh rebuild) ")
    print(f"{'=' * 60}\n")

    if max_questions is not None:
        print(f"  WARNING: MAX-QUESTIONS ACTIVE : {max_questions} PDF URL rows\n")

    with open(records_json, "r", encoding="utf-8") as f:
        all_records = json.load(f)

    # Fresh rebuild input is only the currently exported records_json.
    records = all_records
    total = len(records)

    # Fresh rebuild means these are reset every time.
    # We do NOT load or merge an existing pdf_index.json.
    index: list[dict] = []
    succeeded = 0
    failed = 0
    newly_indexed_count = 0
    exported_pdf_count = 0



    for i, record in enumerate(records, 1):
        q_no = str(record.get("q_no", "")).strip()
        pdf_url = str(record.get("pdf_url", "")).strip()
        subject = str(record.get("subject", ""))[:55]
        ministry = str(record.get("ministry", ""))
        date = str(record.get("date", ""))

        if pdf_url and pdf_url.startswith("http"):
            exported_pdf_count += 1


        if not q_no:
            continue

        print(f"  [{i:>4}/{total}]  Q.{q_no}  {subject}")
        # ISSUE 4 FIX: Add vector store diagnostics - log PDF name for traceability
        pdf_name = pdf_url.split("/")[-1] if pdf_url and "/" in pdf_url else pdf_url
        print(
            f"[VECTOR_STORE] "
            f"q_no={q_no} "
            f"pdf={pdf_name}"
        )
        # PIPELINE observability marker
        print(f"PIPELINE|INDEX_START|q_no={q_no}")


        # Row count cap is applied to PDF URL rows we index in this run.
        if max_questions is not None and newly_indexed_count >= max_questions:
            print(f"           STOPPING (reached max-questions={max_questions})\n")
            break

        if not pdf_url or not pdf_url.startswith("http"):
            print("           WARNING: No valid URL\n")
            if subject:
                index.append(
                    {
                        "chunk_id": f"{q_no}|question|{uuid.uuid4().hex[:8]}",
                        "q_no": q_no,
                        "subject": subject,
                        "ministry": ministry,
                        "date": date,
                        "chunk_type": "question",
                        "text": str(record.get("question", "") or "").strip()[:MAX_QUESTION_CHARS],
                    }
                )
            failed += 1
            continue

        print(f"           URL: {pdf_url}")
        pdf_bytes = download_pdf(pdf_url)
        if pdf_bytes is None:
            print(f"PIPELINE|DOWNLOAD|q_no={q_no}|status=fail")
            _log_to_temp_and_print("[PDF_DOWNLOAD]", f"q_no={q_no} url={pdf_url} status=failed")
        else:
            print(f"PIPELINE|DOWNLOAD|q_no={q_no}|status=success|bytes={len(pdf_bytes)}")
            _log_to_temp_and_print("[PDF_DOWNLOAD]", f"q_no={q_no} url={pdf_url} status=success bytes={len(pdf_bytes)}")

        if not pdf_bytes:
            print("           ERROR: Download failed\n")
            failed += 1
            continue

        prose_text, tables_out = _extract_text_and_tables(pdf_bytes)

        chunks_for_q: list[dict] = []

        # ═══════════════════════════════════════════════════════════════════════════════
        # SYNTHETIC QUESTION CHUNK FROM METADATA (when XLSX has no question field)
        # ═══════════════════════════════════════════════════════════════════════════════
        question_text = str(record.get("question", "") or "").strip()

        # Create synthetic question from metadata if no XLSX question field
        if not question_text:
            member = str(record.get("member", "")).strip()
            ministry = str(record.get("ministry", "")).strip()
            date = str(record.get("date", ""))
            lok_sabha = str(record.get("lok_sabha", ""))
            session = str(record.get("session", ""))

            # Format: "Subject raised by Member to Ministry on Date"
            synthetic_parts = []
            if subject:
                synthetic_parts.append(subject)
            if member:
                synthetic_parts.append(f"raised by {member}")
            if ministry:
                synthetic_parts.append(f"to {ministry}")
            if date:
                synthetic_parts.append(f"on {date}")
            if lok_sabha and session:
                synthetic_parts.append(f"Lok Sabha {lok_sabha}, Session {session}")

            synthetic_text = " | ".join(synthetic_parts)
            if synthetic_text:
                question_text = synthetic_text
                print(f"           [SYNTHETIC_QUESTION] {question_text[:60]}...")

        # Create question chunk if we now have question_text
        if question_text:
            chunks_for_q.append(
                {
                    "chunk_id": f"{q_no}|question|{uuid.uuid4().hex[:8]}",
                    "q_no": q_no,
                    "subject": subject,
                    "ministry": ministry,
                    "date": date,
                    "chunk_type": "question",
                    "text": question_text[:MAX_QUESTION_CHARS],
                }
            )

        answer_text = str(record.get("answer", "") or "").strip()
        if answer_text:
            chunks_for_q.append(
                {
                    "chunk_id": f"{q_no}|answer|{uuid.uuid4().hex[:8]}",
                    "q_no": q_no,
                    "subject": subject,
                    "ministry": ministry,
                    "date": date,
                    "chunk_type": "answer",
                    "text": answer_text[:MAX_PROSE_CHARS_PER_SECTION],
                }
            )

        annexure_text = str(record.get("annexure", "") or "").strip()
        if annexure_text:
            chunks_for_q.append(
                {
                    "chunk_id": f"{q_no}|annexure|{uuid.uuid4().hex[:8]}",
                    "q_no": q_no,
                    "subject": subject,
                    "ministry": ministry,
                    "date": date,
                    "chunk_type": "annexure",
                    "text": annexure_text[:MAX_PROSE_CHARS_PER_SECTION],
                }
            )

        if prose_text:
            # Narrative chunk as annexure-like searchable text
            chunks_for_q.append(
                {
                    "chunk_id": f"{q_no}|narrative|{uuid.uuid4().hex[:8]}",
                    "q_no": q_no,
                    "subject": subject,
                    "ministry": ministry,
                    "date": date,
                    "chunk_type": "annexure",
                    "text": prose_text[:MAX_PROSE_CHARS_PER_SECTION],
                }
            )

        # Emit extraction observability marker
        prose_chars = len(prose_text or "")
        print(f"PIPELINE|EXTRACT|q_no={q_no}|tables={len(tables_out)}|chars={prose_chars}")

        # Tables
        table_chunks_added = 0
        for table_idx, _, raw_table in tables_out:

            # keep table markdown as a searchable chunk
            table_md = _table_to_markdown(raw_table)
            if table_md:
                chunks_for_q.append(
                    {
                        "chunk_id": f"{q_no}|table|{table_idx}|{uuid.uuid4().hex[:8]}",
                        "q_no": q_no,
                        "subject": subject,
                        "ministry": ministry,
                        "date": date,
                        "chunk_type": "table",
                        "text": table_md,
                    }
                )
                table_chunks_added += 1

            row_chunks = _table_to_table_row_chunks(
                q_no=q_no,
                subject=subject,
                ministry=ministry,
                date=date,
                table=raw_table,
                table_idx=table_idx,
            )
            chunks_for_q.extend(row_chunks)

        if not chunks_for_q:
            print("           WARNING: No chunks created (scanned PDF?)\n")
            failed += 1
            continue

        index.extend(chunks_for_q)
        newly_indexed_count += 1
        succeeded += 1

        # ISSUE 4 FIX: Log chunk creation for vector store visibility
        print(
            f"[VECTOR_STORE] "
            f"q_no={q_no} "
            f"chunks={len(chunks_for_q)}"
        )

        print(f"           SUCCESS: chunks: {len(chunks_for_q)}  (tables: {table_chunks_added})\n")
        print(f"PIPELINE|INDEX|q_no={q_no}|chunks={len(chunks_for_q)}")
        _log_to_temp_and_print("[PDF_INDEXED]", f"q_no={q_no} chunks={len(chunks_for_q)}")

        if i % SAVE_EVERY == 0:
            with open(output_json, "w", encoding="utf-8") as f:
                json.dump(index, f, ensure_ascii=False, indent=2)
            print(f"  SAVED: Progress saved ({i}/{total})\n")

        time.sleep(DELAY)

    # Save to JSON file (keep as backup)
    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)

    # Also save to MongoDB if enabled
    if _MONGO_WRITE_ENABLED and index:
        try:
            collection = get_pdf_chunks()
            # Delete all existing and insert new records
            result = collection.delete_many({})
            collection.insert_many(index)
            _log_to_temp_and_print("[MONGO_WRITE]", f"collection=pdf_chunks inserted={len(index)}")
        except Exception as e:
            _log_to_temp_and_print("[MONGO_ERROR]", f"collection=pdf_chunks error={e}")

    print(f"PIPELINE|WRITE|pdf_index_count={len(index)}")

    # ═══════════════════════════════════════════════════════════════════════
    # INDEX STATS (chunk type breakdown)
    # ═══════════════════════════════════════════════════════════════════════
    if index:
        from collections import Counter
        chunk_type_counts = Counter(c.get("chunk_type", "unknown") for c in index)
        question_chunks = chunk_type_counts.get("question", 0)
        table_chunks = chunk_type_counts.get("table", 0)
        table_row_chunks = chunk_type_counts.get("table_row", 0)
        annexure_chunks = chunk_type_counts.get("annexure", 0)
        answer_chunks = chunk_type_counts.get("answer", 0)

        print(f"INDEX_STATS:")
        print(f"  question_chunks={question_chunks}")
        print(f"  answer_chunks={answer_chunks}")
        print(f"  annexure_chunks={annexure_chunks}")
        print(f"  table_chunks={table_chunks}")
        print(f"  table_row_chunks={table_row_chunks}")

        # Also print PIPELINE marker for programmatic parsing
        print(f"PIPELINE|INDEX_STATS|question={question_chunks}|answer={answer_chunks}|annexure={annexure_chunks}|table={table_chunks}|table_row={table_row_chunks}")

    # Collect unique PDF filenames for VECTOR_STORE summary
    unique_pdfs = set()
    for record in records:
        pdf_url = str(record.get("pdf_url", "")).strip()
        if pdf_url and pdf_url.startswith("http"):
            # Extract filename from URL for logging
            filename = pdf_url.split("/")[-1] if "/" in pdf_url else pdf_url
            unique_pdfs.add(filename)

    print(f"\n{'=' * 60}")
    print("  DONE")
    print(f"  Indexed  : {succeeded}")
    print(f"  Failed   : {failed}")
    print(f"  Output   : {output_json}")
    print(f"  Exported record count  : {exported_pdf_count}")
    if max_questions is not None:
        print(f"  Indexed PDF URL rows : {newly_indexed_count}")

    print(f"{'=' * 60}\n")

    # VECTOR_STORE summary logging
    # ISSUE 4 FIX: Print final vector store summary for visibility
    print(
        f"[VECTOR_STORE] "
        f"total_chunks={len(index)} "
        f"unique_pdfs={len(unique_pdfs)}"
    )
    unique_pdf_list = sorted(unique_pdfs)
    _log_to_temp_and_print("[VECTOR_STORE]", f"total_chunks={len(index)} unique_pdfs={len(unique_pdfs)}")
    for pdf_name in unique_pdf_list:
        _log_to_temp_and_print("[VECTOR_STORE]", f"pdf={pdf_name}")


if __name__ == "__main__":
    main()

