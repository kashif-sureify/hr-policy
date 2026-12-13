from pathlib import Path
from typing import Iterable
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from docx import Document as DocxDocument

SUPPORTED_FILE_TYPES = [".pdf", ".txt", ".docx", ".md"]


def load_document(file_path: str) -> list[Document]:
    suffix = Path(file_path).suffix.lower()

    if suffix not in SUPPORTED_FILE_TYPES:
        raise ValueError(f"Unsupported file type: {suffix}")

    if suffix == ".pdf":
        return PyPDFLoader(str(file_path)).load()
    if suffix in (".txt", ".md"):
        return TextLoader(str(file_path), encoding="utf-8").load()

    # .docx: include paragraphs and table rows, in document order
    doc = DocxDocument(str(file_path))
    lines = [para.text for para in doc.paragraphs if para.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                lines.append(" | ".join(cells))
    return [Document(page_content="\n".join(lines), metadata={"source": str(file_path)})]


def chunk_document(
    documents: Iterable[Document], chunk_size: int = 900, chunk_overlap: int = 120
) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
        add_start_index=True,
    )
    return splitter.split_documents(list(documents))
