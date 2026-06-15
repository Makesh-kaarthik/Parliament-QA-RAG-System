# =========================================================
# QUERY OPTIMIZER
# Strips filler words from user questions so BM25
# gets clean, signal-rich keyword tokens.
# =========================================================

import re

# Words that add noise but zero search signal
FILLER_WORDS = {
    # Question words
    "who", "what", "when", "where", "why", "how", "which",
    # Auxiliaries
    "did", "do", "does", "is", "are", "was", "were",
    "has", "have", "had", "will", "would", "could", "should",
    # Articles / prepositions
    "the", "a", "an", "of", "in", "on", "at", "to", "for",
    "with", "by", "from", "into", "onto", "upon",
    # Polite meta-words
    "tell", "me", "about", "please", "give", "show",
    "kindly", "sir", "madam", "whether", "regarding",
    # Parliament-specific noise
    "parliament", "question", "asked", "lok", "sabha",
    "rajya", "member", "mp", "minister",
    "session", "house", "government",
}

# Phrases that are meaningless without context
DEPENDENT_PHRASES = [
    "the details thereof", "if so the details",
    "details therein", "therein", "thereof",
]


def _split_camel_case(text: str) -> str:
    """Split CamelCase words — e.g. TamilNadu → Tamil Nadu."""
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", text)


def optimize_query(question: str) -> str:
    """
    Clean a raw user question into a compact keyword string.
    Returns the original if everything gets stripped.
    """
    if not question.strip():
        return ""

    # Preserve original casing for acronym detection before lowercasing
    camel_split = _split_camel_case(question)
    original_words = camel_split.split()

    # Build a set of tokens that were ALL-CAPS in the original
    # (e.g. GST, RBI, PM, UP, EV) — these are meaningful even if short
    acronyms = {
        w.lower()
        for w in original_words
        if re.match(r"^[A-Z0-9]{1,5}$", w)   # up to 5-char all-caps token
    }

    q = camel_split.lower().strip()

    # Normalise separators
    q = re.sub(r"[/\-]", " ", q)

    # Tokenise, drop fillers
    # Keep a token if:
    #   a) it's longer than 2 chars, OR
    #   b) it was an all-caps acronym in the original (PM, UP, RBI, GST…)
    words = re.sub(r"[^a-z0-9 ]", "", q).split()
    keywords = [
        w for w in words
        if w not in FILLER_WORDS and (len(w) > 2 or w in acronyms)
    ]

    # Remove duplicates, preserve order
    keywords = list(dict.fromkeys(keywords))

    # Fallback: nothing survived → use original words
    return " ".join(keywords) if keywords else q