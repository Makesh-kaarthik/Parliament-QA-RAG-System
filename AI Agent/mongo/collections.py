# mongo/collections.py
#
# Exposes the five MongoDB collections for parliament_rag database:
# - parliament_records
# - pdf_chunks
# - indexed_pdfs
# - metadata
# - uploaded_pdfs  (new - stores uploaded PDF metadata with GridFS references)

from mongo.client import get_db


def _get_collections():
    """Get all collections (lazy-loaded)."""
    db = get_db()
    return {
        "parliament_records": db["parliament_records"],
        "pdf_chunks": db["pdf_chunks"],
        "indexed_pdfs": db["indexed_pdfs"],
        "metadata": db["metadata"],
        "uploaded_pdfs": db["uploaded_pdfs"],
    }


# Lazy-loaded collection references
_collections: dict | None = None


def _get_collection(name: str):
    """Get a specific collection by name."""
    global _collections
    if _collections is None:
        _collections = _get_collections()
    return _collections[name]


# Direct module-level accessors (preferred pattern)
def get_parliament_records():
    """Get parliament_records collection."""
    return _get_collection("parliament_records")


def get_pdf_chunks():
    """Get pdf_chunks collection."""
    return _get_collection("pdf_chunks")


def get_indexed_pdfs():
    """Get indexed_pdfs collection."""
    return _get_collection("indexed_pdfs")


def get_metadata():
    """Get metadata collection."""
    return _get_collection("metadata")


def get_uploaded_pdfs():
    """Get uploaded_pdfs collection (stores uploaded PDF metadata with GridFS references)."""
    return _get_collection("uploaded_pdfs")


# Note: Use get_* functions instead of module-level aliases to avoid
# eager connection attempts that fail when MongoDB is unavailable.