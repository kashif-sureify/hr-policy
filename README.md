# HR Policy Agentic RAG Copilot

An employee-facing assistant that answers HR policy questions from a private company knowledge base first, and only falls back to the public web when the private evidence is weak. Every answer shows where it came from, with citations and a step-by-step trace of the agent's decisions.

**Stack:** FastAPI · LangGraph · Google Gemini (LLM + embeddings) · Pinecone (vector store) · Tavily (web search) · PostgreSQL (audit log + LangGraph checkpoints)

## How it works

![Project architecture: users, web UI, FastAPI backend, LangGraph agentic RAG workflow, knowledge base, external tools, data layer and deployment](docs/architecture.png)

The numbered boxes on the right are the LangGraph workflow: route the question (1), retrieve from Pinecone (2), grade the evidence (3), then either answer from the knowledge base (4) or search the web (5), grade that (6), answer from it (7) or rewrite the query and retry (8), and finish with the answer, citations and trace (9).

> **The diagram is the original design, and a few parts differ from what is built:**
> - The data layer is **PostgreSQL**, not SQLite.
> - Embeddings use **Gemini** (`gemini-embedding-001`), not all-MiniLM-L6-v2.
> - The default Pinecone index is `hr-policy`, not `peopleprime-hr-kb`.
> - The API currently has `/chat`, `/ingest` and `/health` (all under `/api`). `/upload`, `/feedback`, `/admin` and `/logs` are not implemented yet, and uploads go through `/ingest`.
> - Nginx, the separate ingestion worker and the DigitalOcean setup are not part of this repository. Docker Compose runs the app and Postgres only.

- **Router** sends HR questions to the knowledge base and small talk straight to a reply.
- **Graders** (an LLM with structured output) mark evidence `good` or `weak`. A failed call counts as `weak`, so the system never trusts evidence it could not check.
- **Retries:** up to `MAX_RETRIES` (default 3) query rewrites before giving up.
- **Web answers** always open with a notice that the information is external and should be confirmed with HR.
- Every question is written to a Postgres audit table, and LangGraph checkpoints are stored in the same database.

## Project layout

```
app/
  main.py                 FastAPI app, startup, web page
  api/routes.py           /api/health, /api/chat, /api/ingest
  rag/workflow.py         LangGraph nodes, edges and the ask() entry point
  rag/state.py            Agent state and structured-output schemas
  rag/vectorestore.py     Embeddings, Pinecone index, retriever
  prompts/system_prompts.py   All LLM prompts
  services/ingestion.py   Load (PDF, DOCX, TXT, MD) and chunk documents
  services/audit.py       Audit log in Postgres
  core/config.py          Settings read from .env
  core/database.py        Postgres connection and LangGraph checkpointer
templates/, static/       Chat UI
db/                       Postgres image and init script
data/sample_kb/           Sample HR documents
uploads/                  Documents uploaded through the UI (git-ignored)
ingest_sample_kb.py       Loads data/sample_kb into Pinecone
```

## Requirements

- Python 3.11
- Docker and Docker Compose
- API keys: [Google AI Studio](https://aistudio.google.com/) (Gemini), [Pinecone](https://www.pinecone.io/), [Tavily](https://tavily.com/)

## Setup

**1. Install dependencies**

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**2. Configure environment**

```bash
cp .env.example .env
```

Fill in `.env`. Never commit it.

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Gemini API key and chat model name |
| `EMBEDDING_MODEL` | `gemini-embedding-001` (3072 dimensions) |
| `PINECONE_API_KEY` | Pinecone key |
| `PINECONE_INDEX_NAME` | Index name (default `hr-policy`), created automatically on first use |
| `PINECONE_NAMESPACE` | Optional namespace inside the index |
| `TAVILY_API_KEY` | Web search key |
| `ADMIN_API_KEY` | Secret required to upload documents. Set a long random value. |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT` | Postgres container settings (port defaults to 5435) |
| `DATABASE_URL` | Connection string used when running the app on your machine, e.g. `postgresql://postgres:<password>@localhost:5435/hr-policy` |
| `APP_PORT` | Host port for the Docker app (default 8080) |

**3. Start Postgres**

```bash
docker compose up -d postgres
```

**4. Load the sample knowledge base**

```bash
python ingest_sample_kb.py
```

**5. Run the app**

```bash
python run.py
```

Open http://127.0.0.1:8000.

### Run everything in Docker instead

```bash
docker compose up -d --build
```

Open http://127.0.0.1:8080. The compose file starts Postgres and the app, waits for the database to be healthy, and points the app at the `postgres` service automatically. Uploaded files are saved to `./uploads` on your machine.

## API

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | Liveness check |
| POST | `/api/chat` | Ask a question |
| POST | `/api/ingest` | Upload a document (admin only) |

**Chat**

```bash
curl -X POST http://127.0.0.1:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"question": "How many days of annual leave do full-time employees get?"}'
```

The question must be 2 to 500 characters. The response contains `answer`, `source_used` (`private_kb`, `web`, `direct` or `insufficient_evidence`), `citations`, `trace` and `rewritten_query`.

**Ingest**

```bash
curl -X POST http://127.0.0.1:8000/api/ingest \
  -H "X-Admin-Key: $ADMIN_API_KEY" \
  -F "file=@policy.pdf"
```

Accepts `.pdf`, `.txt`, `.md` and `.docx` up to 10 MB. You can also upload from the web page with the **Add HR Document** button.

## Inspecting the database

```bash
docker exec -it hr-policy-postgres psql -U postgres -d hr-policy
```

```sql
SELECT id, created_at, question, source_used FROM query_audit ORDER BY id DESC LIMIT 10;
```

## Notes

- **Re-uploading a file adds its chunks again.** Chunk IDs are random, so search results can repeat the same passage. Avoid uploading the same document twice.
- **Changing the embedding model or dimension** requires a new Pinecone index. The app refuses to reuse an index with a different dimension rather than deleting it.
- **Checkpoints accumulate.** Each question is saved as its own LangGraph thread and is not cleaned up automatically.
- **Questions are sent to Tavily** when the knowledge base is not enough, so avoid putting personal details in them.
