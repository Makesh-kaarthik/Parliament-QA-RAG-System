# upload/utils.py
#
# Utility functions for PDF upload handling:
# - extract_question_number: Extract question number from PDF text
# - normalize_question_number: Normalize extracted question numbers

import re
import logging

logger = logging.getLogger(__name__)


def extract_question_number(text: str) -> tuple[str | None, list[str]]:
    """
    Extract Question Number from PDF text.

    Supports:
    - Question No. 558
    - QUESTION NO 558
    - Question Number 558
    - Q. 558
    - Q No 558

    Args:
        text: Full text extracted from PDF

    Returns:
        Tuple of (normalized_string or None, list of all matches)
    """
    if not text:
        return None, []

    # Patterns to search for question numbers
    patterns = [
        r"(?i)Question\s*No\.?\s*(\d+)",
        r"(?i)QUESTION\s*NO\.?\s*(\d+)",
        r"(?i)Question\s*Number\s*(\d+)",
        r"(?i)Q\.?\s*No\.?\s*(\d+)",
    ]

    matches = []
    for pattern in patterns:
        found = re.findall(pattern, text)
        matches.extend(found)

    if not matches:
        logger.info("UPLOAD|QUESTION_NOT_FOUND|nothing matched")
        return None, []

    # Log all matches if multiple found
    if len(matches) > 1:
        logger.info("UPLOAD|MULTIPLE_QUESTIONS_FOUND|matches=%s", matches)

    # Use first match
    first_match = matches[0]
    normalized = first_match

    logger.info("UPLOAD|QUESTION_FOUND|q_no=%s", normalized)
    return normalized, matches


def normalize_question_number(q_no: str) -> str | None:
    """
    Normalize question number string.

    Args:
        q_no: Question number string (e.g., "558")

    Returns:
        Normalized string or None if invalid
    """
    if not q_no:
        return None

    # Strip whitespace
    q_no = q_no.strip()

    # Ensure it's all digits
    if q_no.isdigit():
        return q_no

    return None