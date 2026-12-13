from app.services.ingestion import load_document, chunk_document
from pathlib import Path
from app.core.config import BASE_DIR

handbook_path = BASE_DIR / "data/sample_kb/company_hr_handbook.md"
documents = load_document(handbook_path)
chunked_documents = chunk_document(documents)
for i, doc in enumerate(chunked_documents):
    print(f"Chunk {i+1}:")
    print(doc.page_content)
    print("-" * 50)