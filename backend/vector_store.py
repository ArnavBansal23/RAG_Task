import os
import shutil
from functools import lru_cache

from langchain_community.document_loaders import PyPDFLoader
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_chroma import Chroma


CHROMA_DIR = "data/chroma_db"
COLLECTION_NAME = "pdf_chunks"
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 200
DEFAULT_TOP_K = 10
FETCH_K = 30
MAX_SUMMARY_CONTEXT_CHARS = 45000


@lru_cache(maxsize=1)
def get_embedding_model():
    return HuggingFaceEmbeddings(
        model_name="sentence-transformers/all-MiniLM-L6-v2"
    )


def load_pdf(pdf_path):
    loader = PyPDFLoader(pdf_path)
    documents = loader.load()

    return documents


def split_documents(documents):
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP
    )
    chunks = splitter.split_documents(documents)

    return chunks


def create_vector_store(chunks):
    if not chunks:
        raise ValueError("No readable text found in the uploaded PDF")

    load_vector_store.cache_clear()

    if os.path.exists(CHROMA_DIR):
        shutil.rmtree(CHROMA_DIR)

    vectorstore = Chroma.from_documents(
        documents=chunks,
        embedding=get_embedding_model(),
        persist_directory=CHROMA_DIR,
        collection_name=COLLECTION_NAME
    )

    return vectorstore


@lru_cache(maxsize=1)
def load_vector_store():
    if not os.path.exists(CHROMA_DIR):
        raise FileNotFoundError("No PDF has been uploaded and processed yet")

    vectorstore = Chroma(
        persist_directory=CHROMA_DIR,
        embedding_function=get_embedding_model(),
        collection_name=COLLECTION_NAME
    )

    return vectorstore


def retrieve_relevant_chunks(query, top_k=DEFAULT_TOP_K):
    vectorstore = load_vector_store()
    results = vectorstore.similarity_search_with_score(
        query,
        k=max(top_k, FETCH_K)
    )

    chunks = []
    page_counts = {}

    for document, score in results:
        page = document.metadata.get("page", 0) + 1
        page_counts[page] = page_counts.get(page, 0) + 1

        if page_counts[page] > 2 and len(chunks) < top_k - 1:
            continue

        chunks.append({
            "text": document.page_content,
            "page": page,
            "source": document.metadata.get("source"),
            "score": float(score)
        })

        if len(chunks) >= top_k:
            break

    return chunks


def retrieve_document_context(max_chars=MAX_SUMMARY_CONTEXT_CHARS):
    vectorstore = load_vector_store()
    data = vectorstore.get(include=["documents", "metadatas"])

    documents = data.get("documents", [])
    metadatas = data.get("metadatas", [])
    chunks = []

    for text, metadata in zip(documents, metadatas):
        if not text:
            continue

        chunks.append({
            "text": text,
            "page": metadata.get("page", 0) + 1,
            "source": metadata.get("source"),
            "score": None
        })

    chunks.sort(key=lambda chunk: chunk["page"])

    selected_chunks = []
    total_chars = 0

    for chunk in chunks:
        chunk_length = len(chunk["text"])

        if selected_chunks and total_chars + chunk_length > max_chars:
            break

        selected_chunks.append(chunk)
        total_chars += chunk_length

    return selected_chunks
