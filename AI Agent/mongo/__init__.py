# mongo package
# Lazy imports to avoid eager connection attempts
def __getattr__(name):
    if name == "get_db":
        from mongo.client import get_db
        return get_db
    if name in ("parliament_records", "pdf_chunks", "indexed_pdfs", "metadata"):
        from mongo import collections
        return getattr(collections, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")