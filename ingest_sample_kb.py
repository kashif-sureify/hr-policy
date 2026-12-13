from pathlib import Path
from app.rag.vectorestore import add_document
from app.core.config import get_settings
from app.services.ingestion import chunk_document, load_document

settings = get_settings()

folder = Path(settings.sample_kb_dir)
files = [p for p in folder.iterdir() if p.is_file()]

all_docs = []
for path in files:
    all_docs.extend(load_document(path))
chunks = chunk_document(all_docs)
ids = add_document(chunks)

print(f"Indexed {len(files)} files with {len(chunks)} chunks, document IDs: {ids}")