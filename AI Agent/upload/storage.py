# upload/storage.py
#
# GridFS storage for uploaded PDFs
# - store_pdf: Store PDF binary in GridFS, metadata in uploaded_pdfs collection
# - get_pdf: Retrieve PDF binary by token
# - list_uploaded: List all uploaded PDFs

import secrets
import logging
from datetime import datetime, timedelta
from typing import BinaryIO

from gridfs import GridFS
from pymongo.errors import PyMongoError

from mongo.client import get_db
from mongo.collections import get_uploaded_pdfs

logger = logging.getLogger(__name__)

# GridFS bucket name
GRIDFS_BUCKET = "pdfs"


def _get_gridfs() -> GridFS:
    """Get GridFS instance."""
    db = get_db()
    return GridFS(db)


def store_pdf(
    q_no: str,
    filename: str,
    pdf_content: bytes,
    content_type: str = "application/pdf",
) -> dict:
    """
    Store PDF in GridFS and metadata in uploaded_pdfs collection.

    Args:
        q_no: Question number
        filename: Original filename
        pdf_content: PDF binary content
        content_type: MIME type (default: application/pdf)

    Returns:
        Dict with success status, token, and gridfs_file_id
    """
    logger.info("UPLOAD|START|q_no=%s|filename=%s", q_no, filename)

    # Generate secure temp token
    temp_token = secrets.token_urlsafe(32)
    logger.info("UPLOAD|TOKEN_CREATED|token=%s", temp_token)

    # Calculate expiration (30 days from now)
    uploaded_at = datetime.now()
    expires_at = uploaded_at + timedelta(days=30)

    try:
        # Store PDF in GridFS
        gridfs = _get_gridfs()
        gridfs_file = gridfs.put(
            pdf_content,
            filename=filename,
            content_type=content_type,
            metadata={
                "q_no": q_no,
                "temp_token": temp_token,
            }
        )
        logger.info("UPLOAD|GRIDFS_STORED|file_id=%s", gridfs_file)

        # Store metadata in uploaded_pdfs collection
        uploaded_pdfs = get_uploaded_pdfs()
        doc = {
            "q_no": q_no,
            "filename": filename,
            "content_type": content_type,
            "gridfs_file_id": gridfs_file,
            "temp_token": temp_token,
            "uploaded_at": uploaded_at,
            "expires_at": expires_at,
        }
        uploaded_pdfs.insert_one(doc)
        logger.info("UPLOAD|SUCCESS|q_no=%s", q_no)

        return {
            "success": True,
            "q_no": q_no,
            "temp_token": temp_token,
            "gridfs_file_id": str(gridfs_file),
        }

    except PyMongoError as e:
        logger.error("UPLOAD|ERROR|%s", e)
        return {
            "success": False,
            "error": str(e),
        }


def get_pdf(temp_token: str) -> tuple[bytes | None, str | None, str | None]:
    """
    Retrieve PDF by temp token.

    Args:
        temp_token: Temporary token from uploaded_pdfs document

    Returns:
        Tuple of (pdf_bytes, filename, content_type) or (None, None, None)
    """
    try:
        uploaded_pdfs = get_uploaded_pdfs()
        doc = uploaded_pdfs.find_one({"temp_token": temp_token})

        if not doc:
            logger.warning("UPLOAD|TOKEN_NOT_FOUND|token=%s", temp_token)
            return None, None, None

        gridfs_file_id = doc.get("gridfs_file_id")
        if not gridfs_file_id:
            logger.warning("UPLOAD|GRIDFS_ID_MISSING|token=%s", temp_token)
            return None, None, None

        # Fetch from GridFS
        gridfs = _get_gridfs()
        pdf_file = gridfs.get(gridfs_file_id)

        if not pdf_file:
            logger.warning("UPLOAD|GRIDFS_FILE_MISSING|file_id=%s", gridfs_file_id)
            return None, None, None

        # Read content
        pdf_bytes = pdf_file.read()
        filename = pdf_file.filename or "document.pdf"
        content_type = pdf_file.content_type or "application/pdf"

        logger.info("UPLOAD|RETRIEVED|token=%s|size=%d", temp_token, len(pdf_bytes))
        return pdf_bytes, filename, content_type

    except Exception as e:
        logger.error("UPLOAD|GET_ERROR|%s", e)
        return None, None, None


def check_duplicate(q_no: str) -> dict | None:
    """
    Check if question number already exists in uploaded_pdfs.

    Args:
        q_no: Question number to check

    Returns:
        Existing document if found, None otherwise
    """
    try:
        uploaded_pdfs = get_uploaded_pdfs()
        existing = uploaded_pdfs.find_one({"q_no": q_no})
        if existing:
            logger.info("UPLOAD|DUPLICATE|q_no=%s", q_no)
            return existing
        return None
    except Exception as e:
        logger.error("UPLOAD|CHECK_ERROR|%s", e)
        return None


def list_uploaded() -> list[dict]:
    """
    List all uploaded PDFs.

    Returns:
        List of dicts with q_no and view_url
    """
    try:
        uploaded_pdfs = get_uploaded_pdfs()
        records = list(uploaded_pdfs.find({}, {
            "_id": 0,
            "q_no": 1,
            "temp_token": 1,
            "filename": 1,
            "uploaded_at": 1,
        }))
        return records
    except Exception as e:
        logger.error("UPLOAD|LIST_ERROR|%s", e)
        return []


def remove_pdf(q_no: str) -> bool:
    """
    Remove an uploaded PDF by question number.

    Also removes associated chunks from pdf_chunks collection.

    Args:
        q_no: Question number to remove

    Returns:
        True if deleted, False if not found or error
    """
    logger.info("UPLOAD|DELETE_START|q_no=%s", q_no)

    try:
        uploaded_pdfs = get_uploaded_pdfs()

        # Find the document first
        doc = uploaded_pdfs.find_one({"q_no": q_no})
        if not doc:
            logger.warning("UPLOAD|DELETE_NOT_FOUND|q_no=%s", q_no)
            return False

        # Delete from GridFS if gridfs_file_id exists
        gridfs_file_id = doc.get("gridfs_file_id")
        if gridfs_file_id:
            try:
                gridfs = _get_gridfs()
                gridfs.delete(gridfs_file_id)
                logger.info("UPLOAD|DELETE_GRIDFS|q_no=%s|file_id=%s", q_no, gridfs_file_id)
            except Exception as e:
                logger.warning("UPLOAD|DELETE_GRIDFS_ERROR|q_no=%s|%s", q_no, e)

        # Delete metadata document
        result = uploaded_pdfs.delete_one({"q_no": q_no})
        logger.info("UPLOAD|DELETE_COMPLETE|q_no=%s|deleted=%s", q_no, result.deleted_count > 0)

        # Also delete from pdf_chunks collection to remove from search index
        try:
            from mongo.collections import get_pdf_chunks
            pdf_chunks = get_pdf_chunks()
            chunks_result = pdf_chunks.delete_many({"q_no": q_no})
            if chunks_result.deleted_count > 0:
                logger.info("UPLOAD|DELETE_CHUNKS|q_no=%s|count=%d", q_no, chunks_result.deleted_count)
        except Exception as e:
            logger.warning("UPLOAD|DELETE_CHUNKS_ERROR|q_no=%s|%s", q_no, e)

        return result.deleted_count > 0
    except Exception as e:
        logger.error("UPLOAD|DELETE_ERROR|q_no=%s|%s", q_no, e)
        return False