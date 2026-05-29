import json
import os
import shutil
from datetime import datetime, timezone
from functools import lru_cache

from langchain_community.document_loaders import PyPDFLoader
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_chroma import Chroma


CHROMA_DIR = "data/chroma_db"
COLLECTION_NAME = "pdf_chunks"
INDEX_REGISTRY_PATH = "data/indexed_files.json"
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 200
DEFAULT_TOP_K = 10
FETCH_K = 30
MAX_SUMMARY_CONTEXT_CHARS = 45000


# ---------------------------------------------------------------------------
# Embedding model
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def get_embedding_model():
    return HuggingFaceEmbeddings(
        model_name="sentence-transformers/all-MiniLM-L6-v2"
    )


# ---------------------------------------------------------------------------
# File registry helpers  (data/indexed_files.json)
# ---------------------------------------------------------------------------

def _load_registry() -> dict:
    """Return the registry dict, keyed by filename."""
    if not os.path.exists(INDEX_REGISTRY_PATH):
        return {}
    with open(INDEX_REGISTRY_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_registry(registry: dict) -> None:
    os.makedirs(os.path.dirname(INDEX_REGISTRY_PATH), exist_ok=True)
    with open(INDEX_REGISTRY_PATH, "w", encoding="utf-8") as f:
        json.dump(registry, f, indent=2)


def get_indexed_files() -> list[dict]:
    """Return a list of indexed-file records sorted by upload time."""
    registry = _load_registry()
    return sorted(registry.values(), key=lambda r: r["uploaded_at"])


def is_file_indexed(filename: str) -> bool:
    return filename in _load_registry()


def _register_file(filename: str, chunk_count: int) -> None:
    registry = _load_registry()
    registry[filename] = {
        "filename": filename,
        "chunk_count": chunk_count,
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
    }
    _save_registry(registry)


def _unregister_file(filename: str) -> None:
    registry = _load_registry()
    registry.pop(filename, None)
    _save_registry(registry)


# ---------------------------------------------------------------------------
# PDF loading & splitting
# ---------------------------------------------------------------------------

def load_pdf(pdf_path: str):
    loader = PyPDFLoader(pdf_path)
    return loader.load()


def split_documents(documents):
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
    )
    return splitter.split_documents(documents)


# ---------------------------------------------------------------------------
# Vector store – open or create
# ---------------------------------------------------------------------------

def _get_or_create_vector_store() -> Chroma:
    """Open the existing Chroma collection, or create it if absent."""
    return Chroma(
        persist_directory=CHROMA_DIR,
        embedding_function=get_embedding_model(),
        collection_name=COLLECTION_NAME,
    )


@lru_cache(maxsize=1)
def load_vector_store() -> Chroma:
    if not os.path.exists(CHROMA_DIR):
        raise FileNotFoundError("No PDF has been uploaded and processed yet")
    return _get_or_create_vector_store()


# ---------------------------------------------------------------------------
# Add / remove documents
# ---------------------------------------------------------------------------

def add_to_vector_store(chunks: list, filename: str) -> Chroma:
    """
    Append *chunks* to the existing Chroma collection.
    Creates the collection if this is the very first upload.
    """
    if not chunks:
        raise ValueError("No readable text found in the uploaded PDF")

    # Invalidate the lru_cache so load_vector_store() picks up new data
    load_vector_store.cache_clear()

    os.makedirs(CHROMA_DIR, exist_ok=True)
    vectorstore = _get_or_create_vector_store()
    vectorstore.add_documents(chunks)

    _register_file(filename, len(chunks))
    return vectorstore


def remove_from_vector_store(filename: str) -> int:
    """
    Delete all Chroma documents whose 'source' metadata contains *filename*.
    Returns the number of documents deleted.
    """
    load_vector_store.cache_clear()

    vectorstore = _get_or_create_vector_store()
    collection = vectorstore._collection  # access underlying chromadb collection

    # Fetch all IDs + metadata so we can filter by source
    data = collection.get(include=["metadatas"])
    ids_to_delete = [
        doc_id
        for doc_id, meta in zip(data["ids"], data["metadatas"])
        if filename in (meta.get("source") or "")
    ]

    if ids_to_delete:
        collection.delete(ids=ids_to_delete)

    _unregister_file(filename)
    return len(ids_to_delete)


def clear_vector_store() -> None:
    """Wipe the entire Chroma DB and registry (full reset)."""
    load_vector_store.cache_clear()
    if os.path.exists(CHROMA_DIR):
        shutil.rmtree(CHROMA_DIR)
    if os.path.exists(INDEX_REGISTRY_PATH):
        os.remove(INDEX_REGISTRY_PATH)


# ---------------------------------------------------------------------------
# Retrieval
# ---------------------------------------------------------------------------

def retrieve_relevant_chunks(
    query: str,
    top_k: int = DEFAULT_TOP_K,
    file_filter: list[str] | None = None,
) -> list[dict]:
    """
    Retrieve the most relevant chunks for *query*.

    Args:
        file_filter: optional list of filenames to restrict results to.
    """
    vectorstore = load_vector_store()

    # Build a Chroma where-filter when the caller wants per-file scoping
    where = None
    if file_filter:
        if len(file_filter) == 1:
            where = {"source": {"$contains": file_filter[0]}}
        else:
            where = {"$or": [{"source": {"$contains": f}} for f in file_filter]}

    kwargs = dict(k=max(top_k, FETCH_K))
    if where:
        kwargs["filter"] = where

    results = vectorstore.similarity_search_with_score(query, **kwargs)

    chunks: list[dict] = []
    page_counts: dict = {}

    for document, score in results:
        page = document.metadata.get("page", 0) + 1
        source = document.metadata.get("source", "")
        page_key = (source, page)
        page_counts[page_key] = page_counts.get(page_key, 0) + 1

        if page_counts[page_key] > 2 and len(chunks) < top_k - 1:
            continue

        chunks.append({
            "text": document.page_content,
            "page": page,
            "source": source,
            "score": float(score),
        })

        if len(chunks) >= top_k:
            break

    return chunks


def retrieve_document_context(
    max_chars: int = MAX_SUMMARY_CONTEXT_CHARS,
    file_filter: list[str] | None = None,
) -> list[dict]:
    """
    Return a broad slice of the indexed corpus for summarisation tasks.

    Args:
        file_filter: optional list of filenames to restrict context to.
    """
    vectorstore = load_vector_store()
    data = vectorstore.get(include=["documents", "metadatas"])

    documents = data.get("documents", [])
    metadatas = data.get("metadatas", [])
    chunks: list[dict] = []

    for text, metadata in zip(documents, metadatas):
        if not text:
            continue

        source = metadata.get("source", "")

        if file_filter and not any(f in source for f in file_filter):
            continue

        chunks.append({
            "text": text,
            "page": metadata.get("page", 0) + 1,
            "source": source,
            "score": None,
        })

    chunks.sort(key=lambda c: (c["source"], c["page"]))

    selected: list[dict] = []
    total_chars = 0

    for chunk in chunks:
        length = len(chunk["text"])
        if selected and total_chars + length > max_chars:
            break
        selected.append(chunk)
        total_chars += length

    return selected