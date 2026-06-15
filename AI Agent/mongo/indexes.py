# mongo/indexes.py
#
# Creates indexes for MongoDB collections:
#
# parliament_records:
#   - q_no
#   - pdf_url
#
# pdf_chunks:
#   - q_no
#   - chunk_type
#   - chunk_id
#
# indexed_pdfs:
#   - q_no
#   - pdf_url
#
# uploaded_pdfs:
#   - q_no (unique)
#   - temp_token

from pymongo import ASCENDING
from pymongo.errors import PyMongoError

from mongo.client import get_db


def create_indexes():
    """Create all indexes for the collections."""
    db = get_db()

    indexes_created = []

    # parliament_records indexes
    parliament_records = db["parliament_records"]
    try:
        result = parliament_records.create_index(
            [("q_no", ASCENDING)],
            name="idx_parliament_records_q_no"
        )
        indexes_created.append(f"parliament_records.q_no: {result}")
    except PyMongoError as e:
        print(f"Warning: Could not create parliament_records.q_no index: {e}")

    try:
        result = parliament_records.create_index(
            [("pdf_url", ASCENDING)],
            name="idx_parliament_records_pdf_url"
        )
        indexes_created.append(f"parliament_records.pdf_url: {result}")
    except PyMongoError as e:
        print(f"Warning: Could not create parliament_records.pdf_url index: {e}")

    # pdf_chunks indexes
    pdf_chunks = db["pdf_chunks"]
    try:
        result = pdf_chunks.create_index(
            [("q_no", ASCENDING)],
            name="idx_pdf_chunks_q_no"
        )
        indexes_created.append(f"pdf_chunks.q_no: {result}")
    except PyMongoError as e:
        print(f"Warning: Could not create pdf_chunks.q_no index: {e}")

    try:
        result = pdf_chunks.create_index(
            [("chunk_type", ASCENDING)],
            name="idx_pdf_chunks_chunk_type"
        )
        indexes_created.append(f"pdf_chunks.chunk_type: {result}")
    except PyMongoError as e:
        print(f"Warning: Could not create pdf_chunks.chunk_type index: {e}")

    try:
        result = pdf_chunks.create_index(
            [("chunk_id", ASCENDING)],
            name="idx_pdf_chunks_chunk_id"
        )
        indexes_created.append(f"pdf_chunks.chunk_id: {result}")
    except PyMongoError as e:
        print(f"Warning: Could not create pdf_chunks.chunk_id index: {e}")

    # indexed_pdfs indexes
    indexed_pdfs = db["indexed_pdfs"]
    try:
        result = indexed_pdfs.create_index(
            [("q_no", ASCENDING)],
            name="idx_indexed_pdfs_q_no"
        )
        indexes_created.append(f"indexed_pdfs.q_no: {result}")
    except PyMongoError as e:
        print(f"Warning: Could not create indexed_pdfs.q_no index: {e}")

    try:
        result = indexed_pdfs.create_index(
            [("pdf_url", ASCENDING)],
            name="idx_indexed_pdfs_pdf_url"
        )
        indexes_created.append(f"indexed_pdfs.pdf_url: {result}")
    except PyMongoError as e:
        print(f"Warning: Could not create indexed_pdfs.pdf_url index: {e}")

    # uploaded_pdfs indexes (unique q_no for duplicate prevention)
    uploaded_pdfs = db["uploaded_pdfs"]
    try:
        result = uploaded_pdfs.create_index(
            [("q_no", ASCENDING)],
            unique=True,
            name="idx_uploaded_pdfs_q_no_unique"
        )
        indexes_created.append(f"uploaded_pdfs.q_no (unique): {result}")
    except PyMongoError as e:
        print(f"Warning: Could not create uploaded_pdfs.q_no unique index: {e}")

    try:
        result = uploaded_pdfs.create_index(
            [("temp_token", ASCENDING)],
            name="idx_uploaded_pdfs_temp_token"
        )
        indexes_created.append(f"uploaded_pdfs.temp_token: {result}")
    except PyMongoError as e:
        print(f"Warning: Could not create uploaded_pdfs.temp_token index: {e}")

    return indexes_created


if __name__ == "__main__":
    print("Creating MongoDB indexes...")
    try:
        results = create_indexes()
        print("Indexes created:")
        for r in results:
            print(f"  - {r}")
        print("SUCCESS: All indexes created")
    except PyMongoError as e:
        print(f"ERROR: {e}")
        exit(1)