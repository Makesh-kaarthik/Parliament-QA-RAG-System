# 🏛️ Parliament Q&A Agent

> AI-powered Q&A over **Lok Sabha Budget Session 2026** records.
> Built with FastAPI · BM25 · Groq (LLaMA 3.3 70B) · Streaming SSE

---

## 📁 Project Structure

```
parliament_agent/
├── main.py                        # FastAPI app — all routes
├── config.py                      # Centralised settings
├── requirements.txt
├── generate_transcript.py         # Dev util: dump all source to .md
├── .env.example                   # Copy → .env and fill in your key
│
├── ai/
│   ├── groq_client.py             # Async Groq calls + streaming
│   └── prompt_builder.py          # RAG prompt constructor
│
├── retrieval/
│   ├── pdf_search.py              # BM25 search engine (loaded at startup)
│   └── query_optimizer.py         # Keyword extractor / noise stripper
│
├── scripts/
│   ├── export_json_dataset.py     # Excel → parliament_records.json
│   └── build_pdf_index.py         # Download PDFs → pdf_index.json
│
└── data/                          # (git-ignored — generated files)
    ├── parliament_records.json    # Created by export_json_dataset.py
    └── pdf_index.json             # Created by build_pdf_index.py
```

---

## 🚀 Quick Start

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure environment
```bash
cp .env.example .env
# Edit .env and set your GROQ_API_KEY
```

### 3. Prepare data (one-time setup)
```bash
# Step A: Convert your Excel dataset → JSON
python scripts/export_json_dataset.py

# Step B: Download & index all PDFs (resumable)
python scripts/build_pdf_index.py
```

### 4. Start the server 🎉
```bash
uvicorn main:app --reload --port 8000
```

Visit **http://localhost:8000/docs** for the interactive Swagger UI.

---

## 🔌 API Endpoints

| Method | Route | Description |
|--------|-------|-------------|
| `GET`  | `/health` | Health check + index status |
| `GET`  | `/models` | List available Groq models |
| `POST` | `/ask` | Full Q&A response |
| `POST` | `/ask/stream` | Streaming SSE response |

### POST /ask — Example
```json
// Request
{
  "question": "What is the budget allocated for railways?",
  "model": "llama-3.3-70b-versatile"
}

// Response
{
  "question": "What is the budget allocated for railways?",
  "optimized_query": "budget allocated railways",
  "answer": "According to Q.No 123, Ministry of Railways...",
  "sources": [...],
  "model": "llama-3.3-70b-versatile"
}
```

### POST /ask/stream — SSE Event Sequence
```
data: {"event": "sources", "optimized_query": "...", "sources": [...]}
data: {"event": "token", "content": "According"}
data: {"event": "token", "content": " to"}
...
data: {"event": "done"}
```

---

## ⚙️ Configuration (`config.py` / `.env`)

| Variable | Default | Description |
|----------|---------|-------------|
| `GROQ_API_KEY` | — | **Required.** Get from console.groq.com |
| `GROQ_MODEL` | `llama-3.3-70b-versatile` | Active model |
| `HOST` | `0.0.0.0` | Server bind address |
| `PORT` | `8000` | Server port |
| `ALLOWED_ORIGINS` | `localhost:5173,3000` | CORS origins (comma-sep) |

---

## 🏗️ Architecture

```
User Question
     │
     ▼
Query Optimizer  ──── strips filler words, extracts keywords
     │
     ▼
BM25 Search  ──────── scores all indexed PDFs, returns top-5
     │
     ▼
Prompt Builder ─────── packages context + question for LLM
     │
     ▼
Groq (LLaMA 3.3 70B) ─ generates grounded answer
     │
     ▼
FastAPI Response ────── answer + source metadata
```
