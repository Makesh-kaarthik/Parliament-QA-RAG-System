# =========================================================
# Migrate data folder JSON files to MongoDB
# =========================================================
#
# Uploads:
# - pdf_index.json -> pdf_chunks collection
# - pdf_json.json -> indexed_pdfs collection
# - parliament_records.json -> parliament_records collection

import json
import os
import sys

# Add parent to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from mongo.client import get_db
from mongo.collections import get_pdf_chunks, get_indexed_pdfs, get_parliament_records


def migrate_pdf_chunks(json_path: str) -> int:
    """Upload pdf_index.json to pdf_chunks collection."""
    print(f"Loading {json_path}...")
    with open(json_path, encoding="utf-8") as f:
        chunks = json.load(f)

    print(f"Found {len(chunks)} chunks")

    collection = get_pdf_chunks()

    # Clear existing and insert new
    print("Clearing existing pdf_chunks...")
    collection.delete_many({})

    # Insert in batches
    batch_size = 500
    for i in range(0, len(chunks), batch_size):
        batch = chunks[i:i + batch_size]
        collection.insert_many(batch)
        print(f"  Inserted {min(i + batch_size, len(chunks))}/{len(chunks)}")

    print(f"Done: {len(chunks)} chunks in pdf_chunks")
    return len(chunks)


def migrate_indexed_pdfs(json_path: str) -> int:
    """Upload pdf_json.json to indexed_pdfs collection."""
    print(f"Loading {json_path}...")
    with open(json_path, encoding="utf-8") as f:
        data = json.load(f)

    records = data.get("pdf_json", [])
    print(f"Found {len(records)} PDF records")

    collection = get_indexed_pdfs()

    # Clear existing and insert new
    print("Clearing existing indexed_pdfs...")
    collection.delete_many({})

    # Insert records
    if records:
        collection.insert_many(records)
        print(f"Inserted {len(records)} records")

    print(f"Done: {len(records)} records in indexed_pdfs")
    return len(records)


def migrate_parliament_records(json_path: str) -> int:
    """Upload parliament_records.json to parliament_records collection."""
    print(f"Loading {json_path}...")
    with open(json_path, encoding="utf-8") as f:
        records = json.load(f)

    print(f"Found {len(records)} records")

    collection = get_parliament_records()

    # Clear existing and insert new
    print("Clearing existing parliament_records...")
    collection.delete_many({})

    # Insert in batches
    batch_size = 500
    for i in range(0, len(records), batch_size):
        batch = records[i:i + batch_size]
        collection.insert_many(batch)
        print(f"  Inserted {min(i + batch_size, len(records))}/{len(records)}")

    print(f"Done: {len(records)} records in parliament_records")
    return len(records)


def main():
    data_dir = os.path.join(os.path.dirname(__file__), "..", "data")
    os.chdir(os.path.dirname(__file__))

    print("="*50)
    print("Migrating data to MongoDB")
    print("="*50)

    total = 0

    # 1. pdf_index.json -> pdf_chunks
    pdf_index_path = os.path.join(data_dir, "pdf_index.json")
    if os.path.exists(pdf_index_path):
        total += migrate_pdf_chunks(pdf_index_path)
    else:
        print(f"Skipping: {pdf_index_path} not found")

    print()

    # 2. pdf_json.json -> indexed_pdfs
    pdf_json_path = os.path.join(data_dir, "pdf_json.json")
    if os.path.exists(pdf_json_path):
        total += migrate_indexed_pdfs(pdf_json_path)
    else:
        print(f"Skipping: {pdf_json_path} not found")

    print()

    # 3. parliament_records.json -> parliament_records
    records_path = os.path.join(data_dir, "parliament_records.json")
    if os.path.exists(records_path):
        total += migrate_parliament_records(records_path)
    else:
        print(f"Skipping: {records_path} not found")

    print()
    print("="*50)
    print(f"Total: {total} documents migrated")
    print("="*50)


if __name__ == "__main__":
    main()