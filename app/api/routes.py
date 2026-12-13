import logging
import secrets
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, HTTPException, Header
from pydantic import BaseModel, Field
from app.core.config import get_settings
from app.rag.workflow import ask
from app.rag.vectorestore import add_document
from app.services.audit import write_audit
from app.services.ingestion import load_document, chunk_document, SUPPORTED_FILE_TYPES

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")

settings = get_settings()

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB


class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=500)


@router.get("/health")
def health_check():
    return {"status": "ok", "service": settings.app_name}


@router.post("/chat")
def chat(request: ChatRequest):
    try:
        response = ask(request.question)
    except Exception as e:
        logger.exception("Chat request failed")
        raise HTTPException(status_code=500, detail="Failed to process the question.") from e

    # An audit failure must not lose an answer that was already generated.
    try:
        write_audit(request.question, response["source_used"], response.get("trace", []))
    except Exception:
        logger.exception("Failed to write audit record")

    return {
        "answer": response["answer"],
        "source_used": response["source_used"],
        "trace": response.get("trace", []),
        "citations": response.get("citations", []),
        "rewritten_query": response.get("current_query", response.get("question", "")),
    }


@router.post("/ingest")
def ingest(file: UploadFile = File(...), x_admin_key: str = Header(default="")):
    # Never allow access when no admin key is configured.
    if not settings.admin_api_key or not secrets.compare_digest(
        x_admin_key.encode(), settings.admin_api_key.encode()
    ):
        raise HTTPException(status_code=403, detail="Forbidden")

    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing file name")
    filename = Path(file.filename).name
    if Path(filename).suffix.lower() not in SUPPORTED_FILE_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type. Allowed: {', '.join(SUPPORTED_FILE_TYPES)}",
        )

    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File too large (max {MAX_UPLOAD_BYTES // (1024 * 1024)} MB)",
        )

    dest = Path(settings.upload_dir) / filename
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        chunks = chunk_document(load_document(dest))
        ids = add_document(chunks)
        return {
            "message": "Document indexed",
            "file": dest.name,
            "chunks": len(chunks),
            "ids_created": len(ids),
        }
    except Exception as e:
        logger.exception("Ingest failed for %s", filename)
        raise HTTPException(status_code=500, detail="Failed to index the document.") from e
