# =========================================================
# CONFIG
# All settings live here. Everything else imports from this.
# =========================================================

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# ── Paths ─────────────────────────────────────────────────
ROOT_DIR       = Path(__file__).parent
DATA_DIR       = ROOT_DIR / "data"
FRONTEND_DIR   = ROOT_DIR.parent / "Frontend" / "dist"

PDF_INDEX_PATH = DATA_DIR / "pdf_index.json"
RECORDS_PATH   = DATA_DIR / "parliament_records.json"

# ── OpenRouter (default model) ────────────────────────────
# DEFAULT_MODEL uses OpenRouter model names.
GROQ_API_KEY   = os.getenv("GROQ_API_KEY", "")  # Unused - kept for legacy
DEFAULT_MODEL = os.getenv(
    "OPENROUTER_MODEL",
    "google/gemma-3-4b-it"
)


# ── OpenRouter ─────────────────────────────────────────────
# Production chat uses OpenRouter API (set via OPENROUTER_API_KEY).
OPENROUTER_API_KEY   = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL  = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")


AVAILABLE_MODELS = [
    "meta-llama/llama-3.1-8b-instruct",
    "google/gemma-3-4b-it",
    "microsoft/phi-4-mini-instruct",
    "mistralai/ministral-8b-2512",
    "qwen/qwen-2.5-7b-instruct",
]





# ── HuggingFace (Evaluation) ───────────────────────────────
HF_MODEL_CACHE_DIR = os.getenv("HF_MODEL_CACHE_DIR", str(Path(__file__).parent / "hf_cache"))
DEFAULT_EVAL_MODELS = [m.strip() for m in os.getenv(
    "DEFAULT_EVAL_MODELS",
    "mixtral,llama,qwen,gemma,flan_t5",
).split(",") if m.strip()]

# Generation constraints (used by hf model wrapper)
MAX_GENERATION_TOKENS = int(os.getenv("MAX_GENERATION_TOKENS", "256"))
EVAL_TEMPERATURE = float(os.getenv("EVAL_TEMPERATURE", "0.0"))
EVAL_TOP_P = float(os.getenv("EVAL_TOP_P", "1.0"))  # reserved for future tuning



# ── Context limits (prompt construction) ──────────────────
# Allow more context to include all chunks from retrieved questions
PRODUCTION_MAX_CONTEXT_CHARS = 50000
EVALUATION_MAX_CONTEXT_CHARS = 50000


# ── Retrieval ─────────────────────────────────────────────
TOP_K             = 10      # Number of questions to retrieve (increased for more context)
MAX_CHARS_PER_PDF = 3000    # Max text chars per PDF sent to LLM

# ── AI Output Limit ──────────────────────────────────────
# 14k tokens ≈ 14k characters max output from LLM
MAX_OUTPUT_TOKENS = 14000


# ── Semantic Retrieval ────────────────────────────────────
EMBEDDING_MODEL   = "all-MiniLM-L6-v2"   # sentence-transformers model
SEMANTIC_TOP_K    = 10    # candidates fetched per method before RRF fusion
RRF_K             = 60    # RRF constant (standard value, don't change unless tuning)

# ── Re-ranking ────────────────────────────────────────────
RERANKER_MODEL    = "cross-encoder/ms-marco-MiniLM-L-6-v2"
RERANK_CANDIDATES = 15    # how many RRF results go into re-ranker
MMR_LAMBDA        = 0.7   # 0 = max diversity, 1 = max relevance

# ── Server ────────────────────────────────────────────────
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", 8000))