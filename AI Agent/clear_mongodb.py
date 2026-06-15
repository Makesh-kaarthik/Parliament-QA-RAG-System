#!/usr/bin/env python
# Clear MongoDB collections for fresh indexing test

from mongo.collections import get_pdf_chunks, get_parliament_records, get_indexed_pdfs

def clear_collections():
    pdf_chunks = get_pdf_chunks()
    parliament = get_parliament_records()
    indexed = get_indexed_pdfs()

    print("Clearing MongoDB collections...")

    # Clear pdf_chunks
    result = pdf_chunks.delete_many({})
    print(f"  pdf_chunks: deleted {result.deleted_count} documents")

    # Clear parliament_records
    result = parliament.delete_many({})
    print(f"  parliament_records: deleted {result.deleted_count} documents")

    # Clear indexed_pdfs
    result = indexed.delete_many({})
    print(f"  indexed_pdfs: deleted {result.deleted_count} documents")

    print("\nMongoDB cleared successfully!")
    print("Run: python scripts/build_pdf_index.py to reindex")

if __name__ == "__main__":
    clear_collections()