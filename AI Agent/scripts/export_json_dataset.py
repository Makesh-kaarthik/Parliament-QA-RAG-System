# scripts/export_json_dataset.py
#
# Converts an XLSX dataset into parliament_records.json (source of truth for PDF index builder).
#
# REFACTORED: Each PDF URL row is treated as one indexable document
# - Each row with a valid PDF URL becomes one record
# - Synthetic q_no generated for rows (row_index or UUID if raw q_no missing)
# - Merged cell values (q_no, subject, etc.) are carried forward
# - No merging of multi-member rows — each row is separate
# - Date serial number → human-readable string
# - Dynamic sheet detection instead of hardcoded sheet1.xml
#
# Usage examples:
#   python scripts/export_json_dataset.py --input Q_A_Dataset.xlsx
#   python scripts/export_json_dataset.py --input path/to.xlsx --output data/parliament_records.json
#   python scripts/export_json_dataset.py --input path/to.xlsx --output data/parliament_records.json --max-questions 100
#
# MAX-QUESTIONS:
#   Limits by PDF URL row count (total rows with valid URLs), NOT by distinct q_nos.

import json
import zipfile
import xml.etree.ElementTree as ET
import re
import sys
import os
from datetime import datetime, timedelta
from pathlib import Path
from datetime import datetime

import argparse

# MongoDB configuration
_MONGO_WRITE_ENABLED = os.getenv("MONGO_WRITE_ENABLED", "true").lower() == "true"

if _MONGO_WRITE_ENABLED:
    try:
        from mongo.collections import get_parliament_records
    except ImportError:
        _MONGO_WRITE_ENABLED = False

ROOT_DIR    = Path(__file__).parent.parent

DEFAULT_INPUT_XLSX  = ROOT_DIR / "Q_A_Dataset.xlsx"
DEFAULT_OUTPUT_JSON = ROOT_DIR / "data" / "parliament_records.json"

OUTPUT_DIR_DEFAULT = (ROOT_DIR / "data")
OUTPUT_DIR_DEFAULT.mkdir(exist_ok=True)

# Temp.txt for observability logs persistence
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
        pass  # Don't fail the export on logging errors


NS     = "http://purl.oclc.org/ooxml/spreadsheetml/main"
NS_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_DOC = "http://purl.oclc.org/ooxml/officeDocument/relationships"

# ── Excel date serial bounds for valid parliamentary dates ─
# Serial 43831 = 2020-01-01,  Serial 46753 = 2027-12-31
# Any serial outside this window is treated as a plain number.
_DATE_SERIAL_MIN = 43831
_DATE_SERIAL_MAX = 46753

def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--input-xlsx", "--input", dest="input_xlsx", default=str(DEFAULT_INPUT_XLSX))
    p.add_argument("--output-json", "--output", dest="output_json", default=str(DEFAULT_OUTPUT_JSON))

    # PDF record range selection (1-based index into PDF records list)
    p.add_argument("--start-pdf-index", dest="start_pdf_index", type=int, default=1)
    p.add_argument("--end-pdf-index", dest="end_pdf_index", type=int, default=0)

    # Legacy cap: PDF URL row count cap (kept for compatibility)
    p.add_argument("--max-questions", dest="max_questions", type=int, default=0)

    return p.parse_args()



def _normalize_max_questions(v: int) -> int | None:
    # 0 / negative means "no limit"
    if v is None:
        return None
    try:
        v = int(v)
    except Exception:
        return None
    return None if v <= 0 else v


# =========================================================
# HELPERS
# =========================================================

def _excel_date(serial: str) -> str:
    """
    Convert Excel date serial number → readable string.
    Excel epoch is 1899-12-30 (with the Lotus 1-2-3 leap year bug).

    Only converts serials that fall within the expected parliamentary
    date range (2020–2027). Everything else is returned as-is so that
    genuine numeric values like question numbers are not misread as dates.
    """
    try:
        n = int(float(serial))
        if not (_DATE_SERIAL_MIN <= n <= _DATE_SERIAL_MAX):
            return serial   # outside parliamentary date range — plain number
        dt = datetime(1899, 12, 30) + timedelta(days=n)
        return dt.strftime("%d-%b-%Y")
    except (ValueError, TypeError):
        return serial


def _get_sheet_path(z: zipfile.ZipFile) -> tuple[str, str]:
    """
    Dynamically find the first worksheet path from workbook.xml.rels
    instead of hardcoding sheet1.xml — handles renamed/reordered sheets.
    Returns (sheet_xml_path, sheet_rels_path).
    """
    wb_rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    for rel in wb_rels:
        if "worksheet" in rel.get("Type", ""):
            target = rel.get("Target", "")          # e.g. "worksheets/sheet1.xml"
            sheet_path = f"xl/{target}"
            rels_path  = f"xl/worksheets/_rels/{target.split('/')[-1]}.rels"
            return sheet_path, rels_path
    raise FileNotFoundError("No worksheet found in workbook.xml.rels")


# =========================================================
# MAIN
# =========================================================

def main():
    args = _parse_args()
    input_xlsx = Path(args.input_xlsx)
    output_json = Path(args.output_json)
    max_questions = _normalize_max_questions(args.max_questions)
    start_pdf_index = args.start_pdf_index
    end_pdf_index = args.end_pdf_index


    if not input_xlsx.exists():
        print(f"ERROR: {input_xlsx} not found.")
        sys.exit(1)

    output_json.parent.mkdir(exist_ok=True)

    print(f"\nReading: {input_xlsx}")
    print(f"Writing: {output_json}")
    if max_questions is not None:
        print(f"   WARNING: MAX-QUESTIONS: {max_questions} PDF URL rows")


    with zipfile.ZipFile(input_xlsx) as z:

        # ── 1. Shared strings ────────────────────────────────
        ss_root = ET.fromstring(z.read("xl/sharedStrings.xml"))
        shared  = [
            "".join(t.text or "" for t in si.iter(f"{{{NS}}}t"))
            for si in ss_root.findall(f"{{{NS}}}si")
        ]

        # ── 2. Dynamic sheet detection ───────────────────────
        sheet_path, rels_path = _get_sheet_path(z)
        print(f"   Sheet: {sheet_path}")
        
        print("Worksheet rels:", rels_path)
        
        try:
            print(z.read(rels_path)[:1000].decode(errors="ignore"))
        except Exception as e:
            print("ERROR:", e)

        # ── 3. Hyperlink map: rId → URL ──────────────────────
        rid_to_url = {}
        try:
            rels_root = ET.fromstring(z.read(rels_path))
            rid_to_url = {
                r.get("Id"): r.get("Target")
                for r in rels_root.findall(f"{{{NS_REL}}}Relationship")
                if "hyperlink" in r.get("Type", "")
            }
        except KeyError:
            print("   ⚠️  No hyperlink relationships found — PDF URLs will be empty.")

        # ── 4. Parse sheet: cells + hyperlinks ───────────────
        sh_root = ET.fromstring(z.read(sheet_path))

        # Collect hyperlinks {row_number: rId}
        row_to_rid = {}
        for hl in sh_root.iter(f"{{{NS}}}hyperlink"):
            ref = hl.get("ref", "")
            rid = hl.get(f"{{{NS_DOC}}}id") or hl.get(f"{{{NS_REL}}}id")

            row_num = int(re.sub(r"[A-Z]", "", ref)) if ref else None

            if row_num and rid:
                row_to_rid[row_num] = rid

        # Parse all row/cell values
        raw_rows: dict[int, dict[str, str]] = {}
        for row_el in sh_root.iter(f"{{{NS}}}row"):
            rvalue = row_el.get("r")
            if rvalue is None:
                continue
            rnum = int(rvalue)
            row_data: dict[str, str] = {}
            for c in row_el.findall(f"{{{NS}}}c"):
                cell_ref = c.get("r")
                col = "".join(filter(str.isalpha, cell_ref)) if cell_ref else ""
                v   = c.find(f"{{{NS}}}v")
                val = ""
                if v is not None and v.text is not None:
                    if c.get("t") == "s":
                        val = shared[int(v.text)]
                    else:
                        # Could be a date serial — try converting
                        val = _excel_date(v.text)
                row_data[col] = val
            raw_rows[rnum] = row_data

    # ── 5. Build all PDF records first (ordered list)
    #
    # Step 1: Collect ALL rows with valid PDF URLs into an ordered list
    # Step 2: Apply PDF record range to that list

    all_pdf_records = []       # Step 1: all records with PDF URLs
    records = []              # Step 2: filtered by range
    carry = {}                # last seen values for mergeable columns
    url_row_count = 0          # count of rows with valid PDF URLs

    # PDF record range selection (1-based index into PDF records list)
    start_idx = int(start_pdf_index) if start_pdf_index is not None else 1
    end_idx = int(end_pdf_index) if end_pdf_index is not None else 0

    MERGE_COLS = ("A", "B", "C", "D", "F", "G", "H", "I")   # everything except member (E)

    # Clear log file at start of each run
    if TEMP_LOG_PATH.exists():
        try:
            TEMP_LOG_PATH.unlink()
        except Exception:
            pass

    # Step 1: Collect all rows with valid PDF URLs into ordered list
    for rnum in sorted(raw_rows):
        if rnum <= 2:
            continue  # skip header rows

        row = raw_rows[rnum]

        # Carry forward merged columns
        for col in MERGE_COLS:
            if row.get(col, "").strip():
                carry[col] = row[col].strip()

        q_no = carry.get("A", "").strip()
        member = row.get("E", "").strip()
        pdf_url = rid_to_url.get(row_to_rid.get(rnum, ""), "")

        # Skip rows without PDF URLs
        if not pdf_url or not pdf_url.strip():
            continue

        # Generate synthetic q_no if missing (use row number as fallback)
        if not q_no:
            q_no = f"row_{rnum}"

        url_row_count += 1

        # Create record
        record = {
            "q_no": q_no,
            "subject": carry.get("B", ""),
            "lok_sabha": carry.get("C", ""),
            "session": carry.get("D", ""),
            "member": member,
            "ministry": carry.get("F", ""),
            "type": carry.get("G", ""),
            "date": carry.get("H", ""),
            "status": carry.get("I", ""),
            "pdf_url": pdf_url.strip(),
        }
        all_pdf_records.append(record)

    # Log total available PDF records
    print(f"Total PDF records available: {len(all_pdf_records)}")

    # Step 2: Apply PDF record range to filtered list
    start_pos = start_idx - 1  # Convert 1-based to 0-based index
    end_pos = len(all_pdf_records) if end_idx == 0 else end_idx

    for idx, record in enumerate(all_pdf_records, start=1):
        # PDF record range filter
        if idx < start_idx:
            _log_to_temp_and_print("[PDF_RECORD_SKIPPED]", f"#={idx} q_no={record.get('q_no')} reason=before_start({start_idx})")
            continue
        if end_idx > 0 and idx > end_idx:
            _log_to_temp_and_print("[PDF_RECORD_SKIPPED]", f"#={idx} q_no={record.get('q_no')} reason=after_end({end_idx})")
            break

        # Legacy max_questions cap check
        if max_questions is not None and len(records) >= max_questions:
            _log_to_temp_and_print("[PDF_RECORD_SKIPPED]", f"#={idx} q_no={record.get('q_no')} reason=max_questions({max_questions})")
            break

        # Log the selected PDF record
        _log_to_temp_and_print("[PDF_RECORD]", f"#{idx} q_no={record.get('q_no')} pdf_url={record.get('pdf_url')}")

        records.append(record)

        # Log PDF export
        _log_to_temp_and_print("[PDF_EXPORT]", f"q_no={record.get('q_no')} url={record.get('pdf_url')}")

    # ── 6. Save ───────────────────────────────────────────────
    # Save to JSON file (keep as backup)
    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)

    # Also save to MongoDB if enabled
    if _MONGO_WRITE_ENABLED:
        try:
            collection = get_parliament_records()
            # Delete all existing and insert new records
            result = collection.delete_many({})
            if records:
                collection.insert_many(records)
            _log_to_temp_and_print("[MONGO_WRITE]", f"collection=parliament_records inserted={len(records)}")
        except Exception as e:
            _log_to_temp_and_print("[MONGO_ERROR]", f"collection=parliament_records error={e}")

    multi    = sum(1 for r in records if "|" in r.get("member", ""))
    synthetic_q_nos = sum(1 for r in records if str(r.get("q_no", "")).startswith("row_"))

    print(f"SUCCESS: Exported  : {len(records)} PDF URL rows - {output_json}")
    print(f"PIPELINE|EXPORT|rows={len(records)}|url_rows={url_row_count}")
    print(f"   Multi-member rows: {multi}")
    print(f"   Synthetic q_no generated: {synthetic_q_nos}")
    if max_questions is not None:
        print(f"   WARNING: MAX-QUESTIONS ACTIVE: {max_questions} PDF URL rows cap")


if __name__ == "__main__":
    main()

