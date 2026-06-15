# =========================================================
# PARLIAMENT Q&A  —  FastAPI Backend
#
# Start:  uvicorn main:app --reload --port 8000
#
# Routes:
#   POST /ask           ->  Parliament Q&A (full response)
#   POST /ask/stream    ->  Parliament Q&A (SSE streaming)
#   GET  /health        ->  Health check
#   GET  /models        ->  List available models
#   GET  /*             ->  Serve React frontend (production)
# =========================================================

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import (
    FileResponse,
    StreamingResponse,
    HTMLResponse,
)

from pydantic import BaseModel, Field, field_validator

import retrieval.pdf_search as pdf_search
from mongo.client import get_db, ping_db
from mongo.collections import get_parliament_records, get_pdf_chunks, get_indexed_pdfs as get_indexed_pdfs_collection
from retrieval.query_optimizer import optimize_query
from ai.openrouter_client import ask_llm, stream_llm
from ai.prompt_builder         import build_prompt
from upload.utils import extract_question_number
from upload.storage import store_pdf, get_pdf, check_duplicate, list_uploaded, remove_pdf



# MongoDB configuration for /indexed-pdfs
# Check env var at import time; lazily import to allow JSON-only mode
_MONGO_READ_ENABLED = os.getenv("MONGO_READ_ENABLED", "true").lower() == "true"
_mongo_indexed_pdfs = None  # Lazy-loaded function

if _MONGO_READ_ENABLED:
    try:
        from mongo.collections import get_indexed_pdfs as _get_indexed_pdfs
        _mongo_indexed_pdfs = _get_indexed_pdfs
    except ImportError:
        _MONGO_READ_ENABLED = False


from config import DEFAULT_MODEL, AVAILABLE_MODELS, FRONTEND_DIR

# Script paths (for indexing pipeline)
AGENT_ROOT_DIR = os.path.dirname(__file__)
EXPORT_SCRIPT  = os.path.join(AGENT_ROOT_DIR, "scripts", "export_json_dataset.py")
INDEX_SCRIPT   = os.path.join(AGENT_ROOT_DIR, "scripts", "build_pdf_index.py")
INDEX_PROGRESS_WRAPPER_SCRIPT = os.path.join(
    AGENT_ROOT_DIR,
    "scripts",
    "build_pdf_index_progress_wrapper.py",
)
CHECK_SCRIPT   = os.path.join(AGENT_ROOT_DIR, "scripts", "check_pdf_index_questions.py")



# =========================================================
# LOGGING
# =========================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


# =========================================================
# LIFESPAN
# =========================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Phase 1 hardening: do NOT prevent backend startup when OpenRouter key is missing.
    from config import OPENROUTER_API_KEY

    if not OPENROUTER_API_KEY:
        logger.warning(
            "OPENROUTER_API_KEY is missing — continuing startup. "
            "Only /evaluate and /benchmark will error."
        )

    logger.info("Starting up — loading PDF index...")
    pdf_search.load_index()
    logger.info("Ready to accept requests ✅")
    yield
    logger.info("Shutting down.")


# =========================================================
# APP
# =========================================================

# Build allowed origins from env (comma-separated) or use defaults
_raw_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:3000")
ALLOWED_ORIGINS = [o.strip() for o in _raw_origins.split(",") if o.strip()]

app = FastAPI(
    title="Parliament Q&A API",
    description="Lok Sabha Budget Session 2026 — BM25 + Semantic + Re-ranking + Groq",
    version="2.3.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


# =========================================================
# SCHEMAS
# =========================================================

class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    model:    str = Field(default=DEFAULT_MODEL)

    @field_validator("model")
    @classmethod
    def validate_model(cls, v: str) -> str:
        if v not in AVAILABLE_MODELS:
            raise ValueError(
                f"Model '{v}' is not available. "
                f"Choose from: {AVAILABLE_MODELS}"
            )
        return v


class Source(BaseModel):
    q_no:            str | int
    subject:         str
    ministry:        str
    date:            str
    score:           float          # rerank_score (falls back to rrf_score)
    bm25_score:      float = 0.0
    semantic_score:  float = 0.0
    rerank_score:    float = 0.0   # cross-encoder score — higher = more relevant


class AskResponse(BaseModel):
    question:        str
    optimized_query: str
    answer:          str
    sources:         list[Source]
    model:           str


class ModelsResponse(BaseModel):
    available: list[str]
    default:   str


class IndexedPdfRecord(BaseModel):
    q_no: str
    pdf_url: str


class IndexedPdfResponse(BaseModel):
    records: list[IndexedPdfRecord]


# =========================================================
# HELPERS
# =========================================================


def _sse(event: str, payload: dict) -> str:
    """Format a single Server-Sent Event line."""
    return f"data: {json.dumps({'event': event, **payload})}\n\n"


def _load_indexed_pdfs_from_pdf_json() -> list[dict[str, str]]:
    """Load indexed PDFs from MongoDB (primary) or pdf_json.json (fallback).

    Contract:
      - Do NOT use pdf_index.json
      - Do NOT use parliament_records.json
      - Return an empty list on any failure.
    """
    records: list[dict[str, str]] = []

    # Try MongoDB first if enabled
    if _MONGO_READ_ENABLED and _mongo_indexed_pdfs:
        try:
            collection = _mongo_indexed_pdfs()
            mongo_records = list(collection.find({}, {"_id": 0}))
            if mongo_records:
                # Resolve uploaded: URLs from uploaded_pdfs collection
                uploaded_map = {}
                try:
                    from upload.storage import list_uploaded
                    for up in list_uploaded():
                        q_no = up.get("q_no")
                        token = up.get("temp_token")
                        if q_no and token:
                            uploaded_map[q_no] = f"/uploaded-pdf/view/{token}"
                except Exception:
                    pass  # uploaded_pdfs may not be available

                records = []
                for r in mongo_records:
                    q_no = r.get("q_no")
                    pdf_url = r.get("pdf_url")
                    if q_no and pdf_url:
                        # Resolve uploaded: prefix to actual view URL
                        if str(pdf_url).startswith("uploaded:"):
                            filename = str(pdf_url).replace("uploaded:", "")
                            resolved = uploaded_map.get(q_no)
                            if resolved:
                                pdf_url = resolved
                            else:
                                pdf_url = ""  # Can't resolve, skip
                        if q_no and pdf_url:
                            records.append({"q_no": str(q_no), "pdf_url": str(pdf_url)})
                logger.info("indexed-pdfs: loaded from MongoDB, count=%d", len(records))
                return records
            else:
                logger.info("indexed-pdfs: MongoDB empty, trying JSON file")
        except Exception as e:
            logger.warning("indexed-pdfs: MongoDB error: %s, trying JSON file", e)

    # Fall back to JSON file
    pdf_json_path = os.path.join(os.path.dirname(__file__), "data", "pdf_json.json")

    try:
        with open(pdf_json_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except FileNotFoundError:
        logger.warning("indexed-pdfs: pdf_json.json missing at %s", pdf_json_path)
        return []
    except Exception as e:
        logger.error("indexed-pdfs: failed reading/parsing pdf_json.json: %s", e)
        return []

    # Expected shape (from repository export):
    # { "pdf_json": [ {"q_no": "...", "pdf_url": "..."}, ... ] }
    try:
        pdf_list = raw.get("pdf_json")
        if not isinstance(pdf_list, list):
            logger.warning("indexed-pdfs: unexpected json shape (pdf_json not a list)")
            return []

        for item in pdf_list:
            if not isinstance(item, dict):
                continue
            q_no = item.get("q_no")
            pdf_url = item.get("pdf_url")
            if q_no is None or pdf_url is None:
                continue
            records.append({"q_no": str(q_no), "pdf_url": str(pdf_url)})

        return records
    except Exception as e:
        logger.error("indexed-pdfs: error processing pdf_json shape: %s", e)
        return []


# =========================================================
# XLSX INFO / INDEXING HELPERS
# =========================================================

def _run_python_script(args: list[str], cwd: str | None = None) -> tuple[int, str]:
    """

    Run python script and return (exit_code, combined_output).

    Hardened for Windows consoles / mixed encodings:
    - Avoid UnicodeDecodeError inside subprocess output reader threads.
    - Decode with errors="replace" so callers always receive a valid string.
    """
    # ISSUE 1 FIX: Use sys.executable to ensure correct Python interpreter in virtual environments
    proc = subprocess.run(
        [sys.executable, *args],
        cwd=cwd,
        capture_output=True,
        text=False,  # decode manually to control errors
    )
    stdout_bytes = proc.stdout or b""
    stderr_bytes = proc.stderr or b""

    stdout = stdout_bytes.decode("utf-8", errors="replace")
    stderr = stderr_bytes.decode("utf-8", errors="replace")

    combined = stdout + stderr
    return proc.returncode, combined


def _save_upload_to_temp(upload: UploadFile) -> str:
    suffix = ""
    if upload.filename and "." in upload.filename:
        suffix = os.path.splitext(upload.filename)[1]
    fd, tmp_path = tempfile.mkstemp(prefix="upload_", suffix=suffix)
    os.close(fd)

    with open(tmp_path, "wb") as f:
        shutil.copyfileobj(upload.file, f)

    return tmp_path


# =========================================================
# ROUTES
# =========================================================


@app.get("/health", tags=["Meta"])
async def health():
    """Quick health check — also reports index and reranker status."""
    return {
        "status":          "ok",
        "index_loaded":    pdf_search._bm25 is not None,
        "records_count":   len(pdf_search._records),

    }


@app.get("/mongo-status", tags=["Meta"])
async def mongo_status():
    """Check MongoDB connection status."""
    connected = ping_db()
    return {
        "connected": connected,
        "database": "parliament_rag"
    }


@app.get("/mongo-stats", tags=["Meta"])
async def mongo_stats():
    """Get MongoDB collection document counts."""
    try:
        records_count = get_parliament_records().count_documents({})
        chunks_count = get_pdf_chunks().count_documents({})
        indexed_count = get_indexed_pdfs_collection().count_documents({})
        return {
            "parliament_records": records_count,
            "pdf_chunks": chunks_count,
            "indexed_pdfs": indexed_count
        }
    except Exception as e:
        return {
            "parliament_records": 0,
            "pdf_chunks": 0,
            "indexed_pdfs": 0,
            "error": str(e)
        }


@app.get("/mongo-debug", tags=["Meta"])
async def mongo_debug():
    """Get detailed MongoDB collection debug info with samples."""
    try:
        records = list(get_parliament_records().find({}, {"_id": 0}).limit(1))
        chunks = list(get_pdf_chunks().find({}, {"_id": 0}).limit(1))
        indexed = list(get_indexed_pdfs_collection().find({}, {"_id": 0}).limit(1))
        return {
            "parliament_records": {
                "count": get_parliament_records().count_documents({}),
                "sample": records
            },
            "pdf_chunks": {
                "count": get_pdf_chunks().count_documents({}),
                "sample": chunks
            },
            "indexed_pdfs": {
                "count": get_indexed_pdfs_collection().count_documents({}),
                "sample": indexed
            }
        }
    except Exception as e:
        return {
            "error": str(e)
        }


@app.get("/models", response_model=ModelsResponse, tags=["Meta"])
async def list_models():
    """Return available Groq models."""
    return ModelsResponse(available=AVAILABLE_MODELS, default=DEFAULT_MODEL)


@app.get("/indexed-pdfs", response_model=IndexedPdfResponse, tags=["Meta"])
async def get_indexed_pdfs():
    """Return indexed PDFs loaded directly from pdf_json.json."""
    try:
        records = _load_indexed_pdfs_from_pdf_json()
        # Structured logging for observability to Temp.txt
        temp_log_path = os.path.join(AGENT_ROOT_DIR, "Temp.txt")
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            # Check file size and rotate if too large (max 1MB)
            MAX_TEMP_SIZE = 1024 * 1024
            if os.path.exists(temp_log_path):
                if os.path.getsize(temp_log_path) > MAX_TEMP_SIZE:
                    # Rotate: keep last 200 lines
                    with open(temp_log_path, "r", encoding="utf-8") as f:
                        lines = f.readlines()
                    with open(temp_log_path, "w", encoding="utf-8") as f:
                        f.writelines(lines[-200:])

            with open(temp_log_path, "a", encoding="utf-8") as f:
                f.write(f"[{timestamp}] [/indexed-pdfs] Returning {len(records)} records\n")
                for rec in records:
                    f.write(f"[{timestamp}] [/indexed-pdfs] q_no={rec.get('q_no')} pdf_url={rec.get('pdf_url')}\n")
        except Exception:
            pass  # Don't fail on logging errors
        # Also log to standard logger
        logger.info("[/indexed-pdfs] Returning %d records", len(records))
        for rec in records:
            logger.info("[/indexed-pdfs] q_no=%s pdf_url=%s", rec.get("q_no"), rec.get("pdf_url"))
        return IndexedPdfResponse(records=[IndexedPdfRecord(**r) for r in records])
    except Exception as e:
        logger.error("indexed-pdfs: unexpected error: %s", e)
        return IndexedPdfResponse(records=[])


@app.delete("/indexed-pdf/{q_no}", tags=["Indexed"])
async def delete_indexed_pdf(q_no: str):
    """
    Delete an indexed PDF by question number.

    Also removes associated chunks from:
    - pdf_chunks MongoDB collection (for uploaded PDFs)
    - The index will be reloaded automatically

    Args:
        q_no: The question number to delete

    Returns:
        {"success": true} on success
    """
    logger.info("[/indexed-pdf/%s] DELETE requested", q_no)

    try:
        # First delete from pdf_chunks collection (for both uploaded and indexed PDFs)
        # This ensures chunks are removed from search index
        chunks_deleted = 0
        try:
            pdf_chunks_col = get_pdf_chunks()
            chunks_result = pdf_chunks_col.delete_many({"q_no": q_no})
            chunks_deleted = chunks_result.deleted_count
            if chunks_deleted > 0:
                logger.info("[/indexed-pdf/%s] Deleted %d chunks from pdf_chunks", q_no, chunks_deleted)
        except Exception as e:
            logger.warning("[/indexed-pdf/%s] pdf_chunks delete error: %s", q_no, e)

        # Try delete from indexed_pdfs MongoDB collection
        if _MONGO_READ_ENABLED and _mongo_indexed_pdfs:
            try:
                collection = _mongo_indexed_pdfs()
                result = collection.delete_one({"q_no": q_no})
                if result.deleted_count > 0:
                    logger.info("[/indexed-pdf/%s] Deleted from MongoDB indexed_pdfs", q_no)
            except Exception as e:
                logger.warning("[/indexed-pdf/%s] MongoDB indexed_pdfs delete error: %s, trying JSON file", q_no, e)

        # Reload the BM25 index to reflect deletions
        try:
            reload_payload = pdf_search.reload_index()
            if reload_payload.get("success"):
                logger.info("[/indexed-pdf/%s] Reloaded BM25, chunks=%d", q_no, reload_payload.get("chunks"))
                if _AUTO_RESTART:
                    _restart_server()
            else:
                logger.warning("[/indexed-pdf/%s] Reload error: %s", q_no, reload_payload.get("error"))
        except Exception as e:
            logger.warning("[/indexed-pdf/%s] Reload index error: %s", q_no, e)

        # Continue with JSON file fallback logic
        pdf_json_path = os.path.join(os.path.dirname(__file__), "data", "pdf_json.json")

        if not os.path.exists(pdf_json_path):
            logger.error("[/indexed-pdf/%s] pdf_json.json not found", q_no)
            return {"success": False, "error": "File not found"}

        with open(pdf_json_path, "r", encoding="utf-8") as f:
            raw = json.load(f)

        pdf_list = raw.get("pdf_json", [])
        original_len = len(pdf_list)
        pdf_list = [item for item in pdf_list if str(item.get("q_no")) != q_no]

        if len(pdf_list) == original_len:
            logger.warning("[/indexed-pdf/%s] Not found in JSON", q_no)
            return {"success": False, "error": "Not found"}

        raw["pdf_json"] = pdf_list
        with open(pdf_json_path, "w", encoding="utf-8") as f:
            json.dump(raw, f, indent=2)

        logger.info("[/indexed-pdf/%s] Deleted from JSON, removed %d entries", q_no, original_len - len(pdf_list))
        return {"success": True}
    except Exception as e:
        logger.error("[/indexed-pdf/%s] Delete error: %s", q_no, e)
        return {"success": False, "error": str(e)}


@app.post("/ask", response_model=AskResponse, tags=["Q&A"])
async def ask(req: AskRequest):

    """Full (non-streaming) parliament Q&A."""
    optimized = optimize_query(req.question)
    logger.info("PIPELINE|ASK|query=%s|optimized=%s", req.question, optimized)

    context, sources = pdf_search.get_context(optimized)
    logger.info("PIPELINE|PROMPT|chars=%d|sources=%d", len(context), len(sources))

    if context:
        prompt = build_prompt(req.question, context)
        answer = await ask_llm(prompt, model=req.model)
    else:
        answer = "No relevant Parliament Q&A records found for your query."

    sources_typed = [Source(**s) if isinstance(s, dict) else s for s in sources]

    return AskResponse(
        question        = req.question,
        optimized_query = optimized,
        answer          = answer,
        sources         = sources_typed,
        model           = req.model,
    )



@app.get("/xlsx/health", tags=["Meta"])
async def xlsx_health():
    return {"ok": True}


# Server restart: controlled by env var
_AUTO_RESTART = os.getenv("AUTO_RESTART_AFTER_INDEX", "false").lower() == "true"


def _restart_server():
    """
    Restart the uvicorn server process.

    Called after indexing completes to reload all in-memory state
    (BM25 index, MongoDB connections, etc.) cleanly.

    Uses the same host/port from config, runs uvicorn in background.
    """
    if not _AUTO_RESTART:
        logger.info("[RESTART] Auto-restart disabled (AUTO_RESTART_AFTER_INDEX=false)")
        return False

    # Get current PID for logging
    current_pid = os.getpid()
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", 8000))

    logger.info("[RESTART] Restarting server: pid=%d host=%s port=%d", current_pid, host, port)

    try:
        # Spawn new server process (in background)
        # Uses --run-in-background flag to avoid blocking the response
        # ISSUE 1 FIX: Use sys.executable to ensure correct Python interpreter in virtual environments
        subprocess.Popen([
            sys.executable, "-m", "uvicorn", "main:app",
            "--host", host,
            "--port", str(port),
            "--reload",
        ], cwd=os.path.dirname(__file__))

        logger.info("[RESTART] New server spawned, exiting PID=%d", current_pid)

        # Exit current process to allow new server to take over
        os._exit(0)  # Clean exit without cleanup (uvicorn --reload handles it)
        return True

    except Exception as e:
        logger.error("[RESTART] Failed: %s", e)
        return False


@app.post("/reload-index", tags=["Indexing"])
async def reload_index():
    payload = pdf_search.reload_index()
    logger.info("PIPELINE|RELOAD_INDEX|success=%s|chunks=%s", payload.get("success"), payload.get("chunks"))
    # VECTOR_STORE summary logging after index reload
    if payload.get("success"):
        chunks = payload.get("chunks", 0)
        logger.info("[VECTOR_STORE] Index reloaded: total_chunks=%d", chunks)

    # Auto-restart if enabled
    if payload.get("success") and _AUTO_RESTART:
        _restart_server()

    return payload

# =========================================================
# XLSX Upload Info / Indexing
# =========================================================


@app.post("/xlsx/info", tags=["Indexing"])
async def xlsx_info(file: UploadFile = File(...)):
    """
    Inspect uploaded XLSX and return total valid PDF URL row count.
    Refactored: counts rows with valid PDF URLs (not distinct q_no values).
    """
    tmp_path = _save_upload_to_temp(file)
    try:
        # Export to a temporary records json
        with tempfile.TemporaryDirectory() as td:
            out_json = os.path.join(td, "parliament_records.json")
            code, out = _run_python_script([
                EXPORT_SCRIPT,
                "--input-xlsx", tmp_path,
                "--output-json", out_json,
                "--max-questions", "0"
            ], cwd=AGENT_ROOT_DIR)

            if code != 0:
                return {
                    "success": False,
                    "total_questions": 0,
                    "error": "Failed to parse XLSX",
                    "details": out[:2000],
                }

            with open(out_json, "r", encoding="utf-8") as f:
                records = json.load(f)

            # Count valid PDF URL rows (each record is one row)
            valid_url_rows = len(records)

            return {"success": True, "total_questions": valid_url_rows}
    finally:
        try:
            os.remove(tmp_path)
        except Exception:
            pass


@app.post("/index/xlsx/progress", tags=["Indexing"])
async def index_xlsx_progress(
    file: UploadFile = File(...),
    start_pdf_index: int = Form(...),
    end_pdf_index: int = Form(...),
):


    if start_pdf_index is None or start_pdf_index < 1:
        return {"success": False, "error": "start_pdf_index must be >= 1"}

    if end_pdf_index is None or end_pdf_index < start_pdf_index:
        return {"success": False, "error": "end_pdf_index must be >= start_pdf_index"}



    tmp_path = _save_upload_to_temp(file)

    async def event_generator():
        try:
            if end_pdf_index - start_pdf_index + 1 > 500000:
                yield _sse(
                    "error",
                    {
                        "message": "PDF record range too large",
                        "details": "max (end_pdf_index-start_pdf_index+1) exceeded",
                    },
                )
                return

            total_pdfs_to_index = end_pdf_index - start_pdf_index + 1
            # ISSUE 5 FIX: Log indexing start for pipeline traceability
            logger.info(
                "[INDEX_START] rows=%s-%s",
                start_pdf_index,
                end_pdf_index
            )

            # 0) Initial + cleanup (required: no stale artifacts)
            yield _sse(
                "progress",
                {"completed": 0, "total": total_pdfs_to_index, "percent": 0},
            )

            # Cleanup persisted artifacts so every Index press is a full rebuild.
            final_dir = os.path.join(os.path.dirname(__file__), "data")
            cleanup_paths = [
                os.path.join(final_dir, "parliament_records.json"),
                os.path.join(final_dir, "pdf_json.json"),
                os.path.join(final_dir, "pdf_index.json"),
            ]
            for p in cleanup_paths:
                try:
                    if os.path.exists(p):
                        os.remove(p)
                        logger.info("[INDEX] Removing old artifact: %s", p)
                except Exception as ce:
                    logger.warning("[INDEX] Cleanup failed for %s: %s", p, ce)



            # Note: there is intentionally no second cleanup block; the earlier block
            # removes persisted artifacts used by reload/search.


            with tempfile.TemporaryDirectory() as td:

                records_json = os.path.join(td, "parliament_records.json")


                # 1) export (no progress markers in this step)
                code1, out1 = _run_python_script([
                    EXPORT_SCRIPT,
                    "--input-xlsx", tmp_path,
                    "--output-json", records_json,
                    "--start-pdf-index", str(start_pdf_index),
                    "--end-pdf-index", str(end_pdf_index),
                ], cwd=AGENT_ROOT_DIR)


                if code1 != 0:
                    yield _sse(
                        "error",
                        {
                            "message": "export_json_dataset failed",
                            "details": out1[:3000],
                        },
                    )
                    return

                # 2) build pdf index with progress wrapper
                final_pdf_index = os.path.join(os.path.dirname(__file__), "data", "pdf_index.json")
                final_records_json = os.path.join(os.path.dirname(__file__), "data", "parliament_records.json")

                shutil.copyfile(records_json, final_records_json)

                # ISSUE 1 FIX: Use sys.executable to ensure correct Python interpreter in virtual environments
                proc = subprocess.Popen(
                    [
                        sys.executable,
                        INDEX_PROGRESS_WRAPPER_SCRIPT,
                        "--records-json",
                        final_records_json,
                        "--output-json",
                        final_pdf_index,
                        "--max-questions",
                        str(total_pdfs_to_index),
                    ],

                    cwd=AGENT_ROOT_DIR,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                )

                total = total_pdfs_to_index
                done = 0


                assert proc.stdout is not None
                for line in proc.stdout:
                    # wrapper forwards stdout + emits PROGRESS markers
                    if line.startswith("PROGRESS:"):
                        # PROGRESS: i total
                        parts = line.replace("PROGRESS:", "").strip().split()
                        if len(parts) >= 2:
                            try:
                                done = int(parts[0])
                                total = int(parts[1])
                            except Exception:
                                pass
                        import math
                        percent = 0
                        if total > 0:
                            percent = max(0, min(100, math.floor((done / total) * 100)))
                        # ISSUE 5 FIX: Log indexing progress for traceability
                        logger.info(
                            "[INDEX_PROGRESS] %s/%s",
                            done,
                            total
                        )
                        # send to frontend
                        yield _sse("progress", {"completed": done, "total": total, "percent": percent})
                    else:
                        # For debugging progress parsing.
                        logger.debug("index/xlsx/progress: non-progress line: %s", line.strip())


                rc = proc.wait()

                if rc != 0:
                    yield _sse(
                        "error",
                        {
                            "message": "build_pdf_index failed",
                            "details": f"Process exited with code {rc}",
                        },
                    )
                    return

                # 3) generate pdf_json.json mapping
                code3, out3 = _run_python_script([CHECK_SCRIPT], cwd=AGENT_ROOT_DIR)


                if code3 != 0:
                    yield _sse(
                        "error",
                        {
                            "message": "check_pdf_index_questions failed",
                            "details": out3[:3000],
                        },
                    )
                    return

                # Reload in-memory BM25 index WITHOUT restarting the server.
                reload_payload = pdf_search.reload_index()
                if not reload_payload.get("success"):
                    yield _sse(
                        "error",
                        {
                            "message": "reload-index failed",
                            "details": reload_payload.get("error") or reload_payload.get("message"),
                        },
                    )
                    return

                # Debug counts (fresh rebuild)
                exported_records_count = None
                indexed_pdf_chunks = None
                try:
                    with open(records_json, "r", encoding="utf-8") as fr:
                        exported_records_count = len(json.load(fr))
                except Exception:
                    pass

                try:
                    with open(final_pdf_index, "r", encoding="utf-8") as fi:
                        indexed_pdf_chunks = len(json.load(fi))
                except Exception:
                    pass

                # ISSUE 5 FIX: Log indexing completion for full pipeline traceability
                logger.info(
                    "[INDEX_DONE] "
                    "indexed_questions=%s "
                    "exported_records=%s "
                    "pdf_chunks=%s",
                    total_pdfs_to_index,
                    exported_records_count,
                    indexed_pdf_chunks
                )

                yield _sse(
                    "done",
                    {
                        "success": True,
                        "indexed_questions": total_pdfs_to_index,
                        "exported_records_count": exported_records_count,
                        "indexed_pdf_chunks": indexed_pdf_chunks,
                        "reloaded_bm25_chunks": reload_payload.get("chunks"),
                    },
                )
                return





        except Exception as e:
            # ISSUE 5 FIX: Log indexing failure with exception details
            logger.error("[INDEX_FAILED] %s", str(e))
            yield _sse("error", {"message": "Indexing failed", "details": str(e)})
        finally:
            try:
                os.remove(tmp_path)
            except Exception:
                pass

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# =========================================================
# PDF Upload Indexing
# =========================================================

import io
import uuid as uuid_lib

# Import table extraction from separate script
from scripts.upload_pdf_extract import (
    extract_text_and_tables,
    create_table_chunks,
    MAX_TABLE_ROWS,
    MAX_TABLES_PER_PAGE,
)

# Lazy import for pdfplumber (may not be available in all environments)
_pdfplumber = None
try:
    import pdfplumber as _pdfplumber
except ImportError:
    _pdfplumber = None


@app.post("/index/pdf", tags=["Indexing"])
async def index_pdf(
    file: UploadFile = File(...),
):
    """
    Index a directly uploaded PDF file.

    Flow:
    1. Receive uploaded PDF
    2. Save temporary file
    3. Extract text using pdfplumber
    4. Chunk document
    5. Generate embeddings (store text for BM25)
    6. Store chunks in MongoDB pdf_chunks collection
    7. Insert PDF metadata into indexed_pdfs collection
    8. Return SSE progress events
    """
    logger.info("[PDF_UPLOAD_RECEIVED] filename=%s", file.filename)

    # Validate PDF
    if not (file.filename and file.filename.lower().endswith(".pdf")):
        return {"success": False, "error": "Only PDF files are supported."}

    tmp_path = _save_upload_to_temp(file)

    async def event_generator():
        try:
            # Check pdfplumber availability
            if _pdfplumber is None:
                yield _sse("error", {"message": "pdfplumber not installed"})
                return

            yield _sse("progress", {"completed": 0, "total": 100, "percent": 10})

            # Read PDF
            with open(tmp_path, "rb") as f:
                pdf_bytes = f.read()

            logger.info("[PDF_TEXT_EXTRACTED] filename=%s bytes=%d", file.filename, len(pdf_bytes))

            yield _sse("progress", {"completed": 0, "total": 100, "percent": 30})

            # Extract text and tables from PDF
            try:
                full_text, tables = extract_text_and_tables(pdf_bytes)
                logger.info("[PDF_EXTRACTED] filename=%s chars=%d tables=%d",
                         file.filename, len(full_text), len(tables))
            except Exception as e:
                logger.error("[PDF_EXTRACT_ERROR] %s", e)
                yield _sse("error", {"message": f"Failed to extract text: {e}"})
                return

            if not full_text or not full_text.strip():
                yield _sse("error", {"message": "No text found in PDF (may be scanned/image-based)"})
                return

            logger.info("[PDF_CHUNKED] filename=%s chars=%d", file.filename, len(full_text))

            yield _sse("progress", {"completed": 0, "total": 100, "percent": 50})

            # Safety limit: prevent excessive chunk generation
            CHUNK_SIZE = 3000
            MAX_CHUNKS_PER_UPLOAD = 500
            max_chars = MAX_CHUNKS_PER_UPLOAD * CHUNK_SIZE
            if len(full_text) > max_chars:
                logger.warning("[PDF_TRUNCATED] filename=%s chars=%d limit=%d", file.filename, len(full_text), max_chars)
                full_text = full_text[:max_chars]

            # Create chunks
            chunks = []
            # Extract question number from PDF text
            extracted_q_no, _ = extract_question_number(full_text)
            if extracted_q_no:
                q_no = extracted_q_no
                logger.info("[PDF_QUESTION_EXTRACTED] q_no=%s", q_no)
            else:
                # Fallback: use filename without extension
                filename = file.filename or ""
                q_no = os.path.splitext(filename)[0] if filename else "unknown"
                logger.warning("[PDF_QUESTION_NOT_FOUND] using filename=%s", q_no)
            # Use current timestamp as default date for uploaded PDFs
            index_timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            for i in range(0, len(full_text), CHUNK_SIZE):
                chunk_text = full_text[i:i + CHUNK_SIZE].strip()
                if chunk_text:
                    chunks.append({
                        "chunk_id": f"{q_no}|chunk{len(chunks)}|{uuid_lib.uuid4().hex[:8]}",
                        "q_no": q_no,
                        "subject": file.filename,
                        "ministry": "Uploaded Document",
                        "date": index_timestamp,
                        "chunk_type": "document",
                        "text": chunk_text,
                    })

            # Add table chunks
            table_chunks_count = 0
            row_chunks_count = 0
            for table_idx, _, raw_table in tables:
                table_chunks, row_chunks = create_table_chunks(
                    q_no=q_no,
                    subject=file.filename,
                    ministry="Uploaded Document",
                    date=index_timestamp,
                    table=raw_table,
                    table_idx=table_idx,
                )
                chunks.extend(table_chunks)
                chunks.extend(row_chunks)
                table_chunks_count += len(table_chunks)
                row_chunks_count += len(row_chunks)

            logger.info("[PDF_EMBEDDED] filename=%s doc_chunks=%d table_chunks=%d row_chunks=%d",
                      file.filename, len(chunks) - table_chunks_count - row_chunks_count,
                      table_chunks_count, row_chunks_count)

            yield _sse("progress", {"completed": 0, "total": 100, "percent": 70})

            # Store in MongoDB
            mongo_write_enabled = os.getenv("MONGO_WRITE_ENABLED", "true").lower() == "true"

            # Track previous chunk count for reporting
            previous_chunk_count = 0

            if mongo_write_enabled:
                try:
                    # Append new chunks instead of replacing
                    pdf_chunks_collection = get_pdf_chunks()
                    try:
                        previous_chunk_count = pdf_chunks_collection.count_documents({})
                    except Exception:
                        pass
                    if chunks:
                        pdf_chunks_collection.insert_many(chunks)
                    total_chunks = previous_chunk_count + len(chunks)
                    logger.info("[PDF_STORED] collection=pdf_chunks count=%d", total_chunks)

                    # Insert PDF metadata - store in GridFS first to get view URL
                    try:
                        store_result = store_pdf(
                            q_no=q_no,
                            filename=file.filename or f"q_{q_no}.pdf",
                            pdf_content=pdf_bytes,
                            content_type="application/pdf"
                        )
                        if store_result.get("success"):
                            view_url = f"/uploaded-pdf/view/{store_result.get('temp_token')}"
                        else:
                            view_url = f"uploaded://{file.filename}"  # Fallback
                    except Exception as e:
                        logger.warning("[PDF_GRIDFS_ERROR] %s, using fallback", e)
                        view_url = f"uploaded://{file.filename}"

                    indexed_pdfs_collection = get_indexed_pdfs_collection()
                    indexed_pdfs_collection.insert_one({
                        "q_no": q_no,
                        "pdf_url": view_url,
                        "subject": file.filename,
                        "file_name": file.filename,
                        "indexed_at": datetime.now().isoformat(),
                    })
                    logger.info("[PDF_STORED] collection=indexed_pdfs count=1")

                except Exception as e:
                    logger.error("[PDF_MONGO_ERROR] %s", e)
                    yield _sse("error", {"message": f"MongoDB error: {e}"})
                    return
            else:
                # JSON fallback - save to file
                import json
                data_dir = os.path.join(os.path.dirname(__file__), "data")
                chunks_file = os.path.join(data_dir, "pdf_chunks.json")
                pdfs_file = os.path.join(data_dir, "indexed_pdfs.json")

                os.makedirs(data_dir, exist_ok=True)

                with open(chunks_file, "w", encoding="utf-8") as f:
                    json.dump(chunks, f, ensure_ascii=False, indent=2)

                # Append to indexed_pdfs
                existing_pdfs = []
                if os.path.exists(pdfs_file):
                    with open(pdfs_file, "r", encoding="utf-8") as f:
                        existing_pdfs = json.load(f)
                        if not isinstance(existing_pdfs, list):
                            existing_pdfs = []

                existing_pdfs.append({
                    "q_no": q_no,
                    "pdf_url": f"uploaded://{file.filename}",
                    "subject": file.filename,
                })

                with open(pdfs_file, "w", encoding="utf-8") as f:
                    json.dump(existing_pdfs, f, ensure_ascii=False, indent=2)

                logger.info("[PDF_STORED] file=%s chunks=%d", chunks_file, len(chunks))

            yield _sse("progress", {"completed": 0, "total": 100, "percent": 90})

            # Reload in-memory BM25 index so newly uploaded PDFs are searchable immediately
            reload_payload = pdf_search.reload_index()
            if not reload_payload.get("success"):
                logger.warning("[PDF_RELOAD] failed: %s", reload_payload.get("error"))
            else:
                logger.info("[PDF_RELOAD] success: chunks=%d", reload_payload.get("chunks"))
                if _AUTO_RESTART:
                    _restart_server()

            logger.info("[PDF_INDEX_COMPLETE] filename=%s", file.filename)

            yield _sse("done", {
                "success": True,
                "indexed_pdf_chunks": len(chunks),
                "file_name": file.filename,
            })

        except Exception as e:
            logger.error("[PDF_UPLOAD_ERROR] %s", e)
            yield _sse("error", {"message": str(e)})
        finally:
            try:
                os.remove(tmp_path)
            except Exception:
                pass

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/index/xlsx", tags=["Indexing"])
async def index_xlsx(
    file: UploadFile = File(...),
    questions_to_index: int = Form(...),
):


    """
    Run: export_json_dataset -> build_pdf_index -> check_pdf_index_questions
    and generate/update pdf_json.json for IndexedPdfSidebar.
    
    Refactored: questions_to_index now represents PDF URL rows to process,
    not distinct q_no count. Each row with a valid PDF URL is treated as
    one indexable document.
    """
    if questions_to_index is None or questions_to_index <= 0:
        return {"success": False, "error": "questions_to_index must be > 0"}

    tmp_path = _save_upload_to_temp(file)
    try:
        if questions_to_index > 500000:
            return {"success": False, "error": "questions_to_index too large"}

        with tempfile.TemporaryDirectory() as td:
            records_json = os.path.join(td, "parliament_records.json")
            pdf_index_json = os.path.join(td, "pdf_index.json")

            # 1) export (limited to PDF URL rows)
            code1, out1 = _run_python_script([
                EXPORT_SCRIPT,
                "--input-xlsx", tmp_path,
                "--output-json", records_json,
                "--max-questions", str(questions_to_index),
            ], cwd=AGENT_ROOT_DIR)

            if code1 != 0:
                return {
                    "success": False,
                    "error": "export_json_dataset failed",
                    "details": out1[:3000],
                }

            # 2) build pdf index (processes each row as one document)
            # Resume logic will skip already indexed q_no
            final_pdf_index = os.path.join(os.path.dirname(__file__), "data", "pdf_index.json")
            final_pdf_json  = os.path.join(os.path.dirname(__file__), "data", "pdf_json.json")
            # Also final parliament_records.json should be updated (pipeline uses it as source-of-truth)
            final_records_json = os.path.join(os.path.dirname(__file__), "data", "parliament_records.json")

            # Copy limited export records into final location
            shutil.copyfile(records_json, final_records_json)

            code2, out2 = _run_python_script([
                INDEX_SCRIPT,
                "--records-json", final_records_json,
                "--output-json", final_pdf_index,
                "--max-questions", str(questions_to_index),
            ], cwd=AGENT_ROOT_DIR)

            if code2 != 0:
                return {
                    "success": False,
                    "error": "build_pdf_index failed",
                    "details": out2[:3000],
                }

            # 3) generate pdf_json.json mapping q_no -> pdf_url
            code3, out3 = _run_python_script([
                CHECK_SCRIPT,
            ], cwd=AGENT_ROOT_DIR)

            if code3 != 0:
                return {
                    "success": False,
                    "error": "check_pdf_index_questions failed",
                    "details": out3[:3000],
                }

            # 4) Reload in-memory BM25 index to pick up new data
            reload_payload = pdf_search.reload_index()
            if not reload_payload.get("success"):
                logger.warning("[XLSX_RELOAD] failed: %s", reload_payload.get("error"))
            else:
                logger.info("[XLSX_RELOAD] success: chunks=%d", reload_payload.get("chunks"))
                if _AUTO_RESTART:
                    _restart_server()

            return {"success": True, "indexed_questions": questions_to_index}
    finally:
        try:
            os.remove(tmp_path)
        except Exception:
            pass


@app.post("/ask/stream", tags=["Q&A"])
async def ask_stream(req: AskRequest):
    """
    SSE streaming endpoint.

    Event sequence:
      0.  debug    — retrieval diagnostics (ISSUE 4: debug event)
      1.  sources  — retrieval results + pdf_url metadata (ISSUE 3)
      2.  token    — one per LLM text chunk (streamed)
      3.  done     — signals end of stream
      4.  error    — only if something goes wrong
    """
    optimized = optimize_query(req.question)
    logger.info("PIPELINE|STREAM_ASK|query=%s|optimized=%s", req.question, optimized)

    context, sources = pdf_search.get_context(optimized)

    async def event_generator():
        # ISSUE 4: Emit debug event with retrieval metrics
        yield _sse("debug", {
            "retrieval_chunks": len(sources),
            "unique_questions": len({s.get("q_no") for s in sources if s.get("q_no")}),
            "context_chars": len(context),
            "query": req.question,
            "optimized_query": optimized,
        })

        # ── Event 1: sources (instant — no waiting for LLM) ──
        yield _sse("sources", {
            "optimized_query": optimized,
            "sources": sources,
            "model":   req.model,
        })

        # ── No results case ───────────────────────────────────
        if not context:
            yield _sse("token", {
                "content": "No relevant Parliament Q&A records found for your query."
            })
            yield _sse("done", {})
            return

        # ── Events 2…N: stream LLM tokens ────────────────────
        prompt = build_prompt(req.question, context)

        try:
            async for token in stream_llm(prompt, model=req.model):
                yield _sse("token", {"content": token})
        except Exception as e:
            logger.error("Streaming error: %s", e)
            yield _sse("error", {"message": str(e)})
            return

        # ── Final event ───────────────────────────────────────
        yield _sse("done", {})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control":     "no-cache",
            "X-Accel-Buffering": "no",     # disables nginx buffering if deployed
        },
    )


# =========================================================
# UPLOADED PDFs (NEW)
# =========================================================


@app.get("/uploaded-pdfs", tags=["Uploaded"])
async def get_uploaded_pdfs():
    """
    List all uploaded PDFs.

    Returns:
        List of records with q_no and view_url
    """
    records = list_uploaded()
    return {
        "records": [
            {
                "q_no": r.get("q_no"),
                "filename": r.get("filename"),
                "view_url": f"/uploaded-pdf/view/{r.get('temp_token')}"
            }
            for r in records
        ]
    }


@app.delete("/uploaded-pdf/{q_no}", tags=["Uploaded"])
async def delete_uploaded_pdf(q_no: str):
    """
    Delete an uploaded PDF by question number.

    Also removes chunks from pdf_chunks and reloads BM25 index.

    Args:
        q_no: The question number to delete

    Returns:
        {"success": true} on success
    """
    logger.info("[/uploaded-pdf/%s] DELETE requested", q_no)

    success = remove_pdf(q_no)
    if success:
        logger.info("[/uploaded-pdf/%s] Deleted successfully", q_no)

        # Reload BM25 index to reflect deletion
        try:
            reload_payload = pdf_search.reload_index()
            if reload_payload.get("success"):
                logger.info("[/uploaded-pdf/%s] Reloaded BM25, chunks=%d", q_no, reload_payload.get("chunks"))
                if _AUTO_RESTART:
                    _restart_server()
            else:
                logger.warning("[/uploaded-pdf/%s] Reload error: %s", q_no, reload_payload.get("error"))
        except Exception as e:
            logger.warning("[/uploaded-pdf/%s] Reload index error: %s", q_no, e)

        return {"success": True}
    else:
        logger.warning("[/uploaded-pdf/%s] Delete failed or not found", q_no)
        return {"success": False, "error": "Not found"}


@app.get("/uploaded-pdf/view/{token}", tags=["Uploaded"])
async def view_uploaded_pdf(token: str):
    """
    View a specific uploaded PDF by token.

    Args:
        token: Temporary token from uploaded_pdfs document

    Returns:
        PDF file streaming response
    """
    pdf_bytes, filename, content_type = get_pdf(token)

    if not pdf_bytes:
        return {"success": False, "error": "PDF not found"}

    from fastapi.responses import StreamingResponse
    import io

    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{filename}"'
        }
    )


@app.post("/upload/pdf", tags=["Uploaded"])
async def upload_pdf(file: UploadFile = File(...)):
    """
    Upload a PDF with duplicate prevention.

    Flow:
    1. Receive uploaded PDF
    2. Extract text and find Question Number
    3. Check for duplicates in uploaded_pdfs collection
    4. If duplicate: return error response
    5. If new: store in GridFS and metadata in uploaded_pdfs
    6. Return success with token

    This endpoint is separate from /index/pdf - it stores PDFs
    separately without indexing into the retrieval pipeline.
    """
    logger.info("UPLOAD|START|filename=%s", file.filename)

    # Validate PDF
    if not (file.filename and file.filename.lower().endswith(".pdf")):
        return {"success": False, "error": "Only PDF files are supported."}

    tmp_path = _save_upload_to_temp(file)

    try:
        # Read PDF content
        with open(tmp_path, "rb") as f:
            pdf_bytes = f.read()

        logger.info("UPLOAD|FILE_READ|filename=%s|size=%d", file.filename, len(pdf_bytes))

        # Extract text to find question number
        if _pdfplumber is None:
            return {"success": False, "error": "pdfplumber not installed"}

        try:
            with io.BytesIO(pdf_bytes) as pdf_io:
                with _pdfplumber.open(pdf_io) as pdf:
                    text_parts = []
                    for page in pdf.pages:
                        text = page.extract_text()
                        if text:
                            text_parts.append(text)
                    full_text = "\n\n".join(text_parts)
        except Exception as e:
            logger.error("UPLOAD|EXTRACT_ERROR|%s", e)
            return {"success": False, "error": f"Failed to extract text: {e}"}

        if not full_text or not full_text.strip():
            return {"success": False, "error": "No text found in PDF (may be scanned/image-based)"}

        # Extract question number
        q_no, matches = extract_question_number(full_text)

        if not q_no:
            logger.warning("UPLOAD|QUESTION_NOT_FOUND|filename=%s", file.filename)
            return {
                "success": False,
                "error": "Could not extract Question Number from PDF. Please ensure the PDF contains a question number in the supported format."
            }

        logger.info("UPLOAD|QUESTION_EXTRACTED|q_no=%s", q_no)

        # Check for duplicate
        existing = check_duplicate(q_no)
        if existing:
            logger.info("UPLOAD|DUPLICATE|q_no=%s", q_no)
            return {
                "success": False,
                "duplicate": True,
                "message": f"Question number {q_no} already exists",
                "q_no": q_no
            }

        # Store in GridFS
        result = store_pdf(
            q_no=q_no,
            filename=file.filename,
            pdf_content=pdf_bytes,
            content_type="application/pdf"
        )

        if not result.get("success"):
            logger.error("UPLOAD|STORE_ERROR|%s", result.get("error"))
            return {
                "success": False,
                "error": result.get("error", "Failed to store PDF")
            }

        return {
            "success": True,
            "q_no": q_no,
            "view_url": f"/uploaded-pdf/view/{result.get('temp_token')}"
        }

    finally:
        try:
            os.remove(tmp_path)
        except Exception:
            pass


# =========================================================
# TEMPORARY HOME PAGE
# =========================================================

@app.get("/", response_class=HTMLResponse, tags=["Meta"])
async def root():
    """
    Temporary landing page while React frontend
    is not yet built/deployed.
    """
    return """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Parliament Q&A API</title>
        <style>
            body {
                font-family: Arial, sans-serif;
                max-width: 900px;
                margin: 40px auto;
                padding: 20px;
                line-height: 1.6;
            }

            h1 {
                color: #1f2937;
            }

            ul {
                padding-left: 20px;
            }

            a {
                text-decoration: none;
            }

            code {
                background: #f4f4f4;
                padding: 2px 6px;
                border-radius: 4px;
            }
        </style>
    </head>
    <body>

        <h1>🏛️ Parliament Q&A API</h1>

        <p>
            Backend is running successfully.
        </p>

        <h3>Available Endpoints</h3>

        <ul>
            <li><a href="/docs">Swagger UI</a></li>
            <li><a href="/health">Health Check</a></li>
            <li><a href="/models">Available Models</a></li>
        </ul>

        <p>
            Use <code>POST /ask</code> for normal responses.
        </p>

        <p>
            Use <code>POST /ask/stream</code> for streaming responses.
        </p>

    </body>
    </html>
    """

# =========================================================
# SERVE FRONTEND
# =========================================================

if FRONTEND_DIR.exists():

    logger.info("Frontend build found: %s", FRONTEND_DIR)

    app.mount(
        "/assets",
        StaticFiles(directory=str(FRONTEND_DIR / "assets")),
        name="assets",
    )

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_frontend(full_path: str):

        requested = FRONTEND_DIR / full_path

        if requested.exists() and requested.is_file():
            return FileResponse(str(requested))

        return FileResponse(str(FRONTEND_DIR / "index.html"))

else:

    logger.warning(
        "Frontend build not found. "
        "Using temporary FastAPI landing page."
    )
