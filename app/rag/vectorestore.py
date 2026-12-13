import time
from langchain_pinecone import PineconeVectorStore
from pinecone import Pinecone, ServerlessSpec
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from app.core.config import get_settings

settings = get_settings()

_embeddings = None
_vectorstore = None

EMBEDDING_DIMENSION = {"gemini-embedding-001": 3072, "gemini-embedding-2": 3072}


def get_embedding_dimension(model_name: str | None = None) -> int:
    name = (model_name or settings.embedding_model or "").strip()

    if not name:
        raise RuntimeError("Embedding model name is not specified.")
    normalized_name = name.lower().removeprefix("models/")

    if normalized_name in EMBEDDING_DIMENSION:
        return EMBEDDING_DIMENSION[normalized_name]
    raise ValueError(f"Unknown embedding model: {name}")


def get_embeddings():
    global _embeddings
    if _embeddings is None:
        if not settings.gemini_api_key:
            raise RuntimeError("Gemini API key is not specified.")
        _embeddings = GoogleGenerativeAIEmbeddings(
            model=settings.embedding_model,
            api_key=settings.gemini_api_key,
            output_dimensionality=get_embedding_dimension(),
        )
    return _embeddings


def ensure_index(recreate_on_mismatch: bool = False):
    if not settings.pinecone_api_key:
        raise RuntimeError("Pinecone API key is not specified.")
    if not settings.pinecone_index_name:
        raise RuntimeError("Pinecone index name is not specified.")

    index_name = settings.pinecone_index_name
    desired_dimension = get_embedding_dimension()
    pc = Pinecone(api_key=settings.pinecone_api_key)

    def index_names() -> list[str]:
        return [x["name"] for x in pc.list_indexes()]

    if index_name in index_names():
        current_dimension = pc.describe_index(index_name).dimension
        if current_dimension != desired_dimension:
            if not recreate_on_mismatch:
                raise RuntimeError(
                    f"Index '{index_name}' has dimension {current_dimension}, "
                    f"expected {desired_dimension}. Pass recreate_on_mismatch=True "
                    "to delete and recreate it (all vectors will be lost)."
                )
            pc.delete_index(index_name)
            while index_name in index_names():
                time.sleep(1)

    if index_name not in index_names():
        pc.create_index(
            name=index_name,
            dimension=desired_dimension,
            metric="cosine",
            spec=ServerlessSpec(cloud="aws", region="us-east-1"),
        )
        while not pc.describe_index(index_name).status["ready"]:
            time.sleep(1)

    return pc.Index(index_name)

def get_vectorstore():
    global _vectorstore
    
    if _vectorstore is None:
        index = ensure_index()
        _vectorstore = PineconeVectorStore(
            index=index,
            embedding=get_embeddings(),
            namespace=settings.pinecone_namespace or None,
        )
    return _vectorstore

def get_retriever():
    vectorstore = get_vectorstore()
    return vectorstore.as_retriever(search_kwargs={"k": settings.top_k})

def add_document(chunks):
    store = get_vectorstore()
    return store.add_documents(chunks)

