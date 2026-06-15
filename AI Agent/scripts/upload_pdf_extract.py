# =========================================================
# PDF Upload Text & Table Extraction
# =========================================================
#
# Extracted from main.py - used for direct PDF uploads.
# Provides table extraction similar to build_pdf_index.py.

import io
import re as regex_lib
import uuid as uuid_lib
from typing import Any

import pdfplumber

MAX_TABLE_ROWS = 50
MAX_TABLES_PER_PAGE = 3


def _collapse_cell(cell):
    """Collapse cell text to single line."""
    if cell is None:
        return ""
    text = str(cell).strip()
    return regex_lib.sub(r"\s+", " ", text)


def _compact_row_text(header, row):
    """Compact row into searchable text."""
    if not row:
        return "", ""

    cols = list(row)
    nl = ""
    if len(cols) > 4:
        nl = " | ".join(str(c) for c in cols[4:] if c)
        cols = cols[:4]

    compact = " | ".join(
        f"{h}={_collapse_cell(c)}" if c else h
        for h, c in zip(header, cols)
    )
    return compact, nl


def extract_text_and_tables(pdf_bytes):
    """
    Extract text and tables from PDF.

    Returns:
      prose_text: extracted prose (tables excluded from prose)
      tables: list of (table_idx, empty_str, raw_table_matrix)
    """
    tables_out = []

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        prose_parts = []
        table_global_idx = 0

        for page in pdf.pages:
            # Extract prose
            text = page.extract_text()
            if text:
                prose_parts.append(text)

            # Extract tables
            tables_on_page = page.extract_tables() or []
            for table in tables_on_page[:MAX_TABLES_PER_PAGE]:
                table_global_idx += 1
                # Store raw table matrix
                tables_out.append((table_global_idx, "", table))

        full_text = "\n\n".join(prose_parts)

    return full_text, tables_out


def create_table_chunks(*, q_no, subject, ministry, date, table, table_idx):
    """Create table and table_row chunks from raw table matrix."""
    if not table or len(table) < 2:
        return [], []

    cleaned = [[_collapse_cell(c) for c in row] for row in table]
    if len(cleaned[0]) < 2:
        return [], []

    # Truncate if too many rows
    if len(cleaned) > MAX_TABLE_ROWS + 1:
        cleaned = cleaned[: MAX_TABLE_ROWS + 1]

    header = cleaned[0]
    body = cleaned[1:]

    # Default header names if empty
    if all(h == "" for h in header):
        header = [f"Col{i + 1}" for i in range(len(header))]

    table_chunks = []
    row_chunks = []

    for row_idx, row in enumerate(body, 1):
        compact, nl = _compact_row_text(header, row)
        if not compact and not nl:
            continue

        text = compact
        if nl:
            text = (text + "\n" + nl).strip()

        chunk_id = f"{q_no}|{table_idx}|row{row_idx}|{uuid_lib.uuid4().hex[:8]}"

        row_chunks.append({
            "chunk_id": chunk_id,
            "q_no": q_no,
            "subject": subject,
            "ministry": ministry,
            "date": date,
            "chunk_type": "table_row",
            "text": text,
        })

        if len(row_chunks) >= MAX_TABLE_ROWS:
            break

    # Also create a table summary chunk
    if row_chunks:
        table_headers = " | ".join(str(h) for h in header[:4])
        table_text = f"[Table {table_idx}] {table_headers}"
        table_chunks.append({
            "chunk_id": f"{q_no}|table|{table_idx}|{uuid_lib.uuid4().hex[:8]}",
            "q_no": q_no,
            "subject": subject,
            "ministry": ministry,
            "date": date,
            "chunk_type": "table",
            "text": table_text,
        })

    return table_chunks, row_chunks