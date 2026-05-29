# app.py
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from dotenv import load_dotenv
from logging.handlers import RotatingFileHandler
from pydantic import BaseModel, Field
import asyncio
import logging
import os
import shutil
import tempfile
import time
import uuid

from guardrails import apply_output_guardrails, validate_user_input
from memory import (
    add_message,
    create_session,
    get_recent_messages,
    init_db,
    session_exists,
)
from vector_store import (
    add_to_vector_store,
    clear_vector_store,
    get_indexed_files,
    is_file_indexed,
    load_pdf,
    remove_from_vector_store,
    retrieve_document_context,
    retrieve_relevant_chunks,
    split_documents,
)

load_dotenv()

app = FastAPI(title="RAG Backend", version="2.0.0")

ALLOWED_EXTENSIONS = {"pdf"}
LOG_FOLDER = "logs"
LOG_FILE = os.path.join(LOG_FOLDER, "app.log")
DEFAULT_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.4"))

init_db()


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

def setup_logging():
    os.makedirs(LOG_FOLDER, exist_ok=True)

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    )

    file_handler = RotatingFileHandler(
        LOG_FILE, maxBytes=1_000_000, backupCount=3
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.INFO)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    stream_handler.setLevel(logging.INFO)

    logger = logging.getLogger("rag")
    logger.handlers.clear()
    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    return logger


logger = setup_logging()


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class LLMError(Exception):
    pass


# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("FRONTEND_ORIGIN", "http://127.0.0.1:5173")],
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def request_middleware(request: Request, call_next):
    request_id = str(uuid.uuid4())
    start_time = time.perf_counter()

    request.state.request_id = request_id
    request.state.start_time = start_time

    logger.info(
        "request_started request_id=%s method=%s path=%s remote_addr=%s",
        request_id,
        request.method,
        request.url.path,
        request.client.host if request.client else "unknown",
    )

    response = await call_next(request)

    elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
    response.headers["X-Response-Time-ms"] = str(elapsed_ms)
    response.headers["X-Request-ID"] = request_id

    logger.info(
        "request_finished request_id=%s method=%s path=%s status=%s response_time_ms=%s",
        request_id,
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
    )

    return response


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------

class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    # Optional: scope the query to specific uploaded filenames
    file_filter: list[str] | None = None


class ChatResponse(BaseModel):
    session_id: str
    answer: str
    context_messages_used: list
    sources: list
    temperature_used: float


class SessionResponse(BaseModel):
    session_id: str
    greeting: str


class UploadResponse(BaseModel):
    message: str
    filename: str
    stored_file: bool
    total_chunks: int
    indexed_files: list  # full list of all currently indexed files


class IndexedFileRecord(BaseModel):
    filename: str
    chunk_count: int
    uploaded_at: str


class DocumentsResponse(BaseModel):
    indexed_files: list[IndexedFileRecord]
    total_files: int


class DeleteDocumentResponse(BaseModel):
    message: str
    filename: str
    chunks_removed: int
    indexed_files: list  # updated list after deletion


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def allowed_file(filename: str) -> bool:
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def parse_temperature(raw_value) -> float:
    if raw_value is None:
        return DEFAULT_TEMPERATURE
    try:
        temperature = float(raw_value)
    except (TypeError, ValueError):
        return DEFAULT_TEMPERATURE
    return max(0.0, min(2.0, temperature))


def is_document_summary_question(message: str) -> bool:
    lowered = message.lower()
    summary_phrases = [
        "summarize",
        "summary",
        "what is this paper about",
        "what this paper all about",
        "what is the paper about",
        "overview",
        "main idea",
        "entire paper",
        "whole paper",
        "all the content",
    ]
    return any(phrase in lowered for phrase in summary_phrases)


def build_greeting_message() -> str:
    return (
        "Hello. I'm ready when you are. Upload one or more PDFs, then ask "
        "for a summary, a focused fact, or a follow-up grounded in the documents."
    )


def format_sources(chunks: list, limit: int = 12) -> list:
    sources = []
    seen = set()

    for chunk in chunks:
        key = (chunk.get("source", ""), chunk["page"])
        if key in seen:
            continue

        source = {"page": chunk["page"], "source": chunk.get("source", "")}
        if chunk["score"] is not None:
            source["score"] = chunk["score"]

        sources.append(source)
        seen.add(key)

        if len(sources) >= limit:
            break

    return sources


def build_context(previous_messages: list, retrieved_chunks: list) -> str:
    lines = []

    if previous_messages:
        lines.append("Recent conversation:")
        for msg in previous_messages:
            lines.append(f"{msg['role']}: {msg['content']}")

    lines.append("Relevant PDF content:")
    for chunk in retrieved_chunks:
        lines.append(f"[Page {chunk['page']}]: {chunk['text']}")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# LLM functions  (unchanged from v1)
# ---------------------------------------------------------------------------

def generate_groq_answer(
    question: str,
    context: str,
    answer_mode: str = "focused_answer",
    temperature: float = DEFAULT_TEMPERATURE,
    api_key: str = None,
) -> str:
    from langchain_groq import ChatGroq
    from langchain_core.messages import SystemMessage, HumanMessage

    if answer_mode == "document_summary":
        task_instruction = (
            "The user is asking for a document-level overview. Synthesize "
            "the main topic, purpose, major sections, key methods or ideas, "
            "and conclusions from the provided PDF context. Do not claim to "
            "cover parts of the PDF that are not present in the context."
        )
    else:
        task_instruction = (
            "The user is asking a focused question. Answer by combining the "
            "most relevant facts from the provided PDF context. If the context "
            "only partially answers the question, say what is supported and "
            "what is missing instead of only saying you do not know."
        )

    system_prompt = (
        "You are a careful PDF RAG assistant. Use only the provided PDF "
        "context and recent conversation as evidence. Give a direct, useful "
        "answer in your own words. Include the source filename and page number "
        "for specific claims when the context provides them. If the context "
        "does not support an answer at all, say that the uploaded PDF context "
        "does not contain enough information.\n\n"
        f"{task_instruction}"
    )

    human_prompt = f"Context:\n{context}\n\nQuestion: {question}"

    try:
        llm = ChatGroq(
            api_key=api_key,
            model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
            temperature=temperature,
        )
        response = llm.invoke([
            SystemMessage(content=system_prompt),
            HumanMessage(content=human_prompt),
        ])
        return response.content
    except Exception as e:
        raise LLMError(str(e)) from e


def generate_gemini_answer(
    question: str,
    context: str,
    answer_mode: str = "focused_answer",
    temperature: float = DEFAULT_TEMPERATURE,
    api_key: str = None,
) -> str:
    from google import genai
    from google.genai import types

    if answer_mode == "document_summary":
        task_instruction = (
            "The user is asking for a document-level overview. Synthesize "
            "the main topic, purpose, major sections, key methods or ideas, "
            "and conclusions from the provided PDF context. Do not claim to "
            "cover parts of the PDF that are not present in the context."
        )
    else:
        task_instruction = (
            "The user is asking a focused question. Answer by combining the "
            "most relevant facts from the provided PDF context. If the context "
            "only partially answers the question, say what is supported and "
            "what is missing instead of only saying you do not know."
        )

    prompt = (
        "You are a careful PDF RAG assistant. Use only the provided PDF "
        "context and recent conversation as evidence. Give a direct, useful "
        "answer in your own words. Include the source filename and page number "
        "for specific claims when the context provides them. If the context "
        "does not support an answer at all, say that the uploaded PDF context "
        "does not contain enough information.\n\n"
        f"{task_instruction}\n\n"
        f"Context:\n{context}\n\n"
        f"Question: {question}"
    )

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            contents=prompt,
            config=types.GenerateContentConfig(temperature=temperature),
        )
        return response.text
    except Exception as e:
        raise LLMError(str(e)) from e


def generate_llm_answer(
    question: str,
    context: str,
    answer_mode: str = "focused_answer",
    temperature: float = DEFAULT_TEMPERATURE,
) -> str:
    groq_key = os.getenv("GROQ_API_KEY")
    gemini_key = os.getenv("GEMINI_API_KEY")

    if groq_key:
        return generate_groq_answer(question, context, answer_mode, temperature, groq_key)
    if gemini_key:
        return generate_gemini_answer(question, context, answer_mode, temperature, gemini_key)

    raise LLMError(
        "No LLM API key configured. Set GROQ_API_KEY or GEMINI_API_KEY in your .env file."
    )


def generate_answer(
    question: str,
    previous_messages: list,
    retrieved_chunks: list,
    answer_mode: str = "focused_answer",
    temperature: float = DEFAULT_TEMPERATURE,
) -> str:
    if not retrieved_chunks:
        return "I could not find relevant information in the uploaded PDFs."

    context = build_context(previous_messages, retrieved_chunks)
    llm_answer = generate_llm_answer(question, context, answer_mode, temperature)

    if llm_answer:
        return llm_answer

    return (
        "Based on the uploaded PDFs, the most relevant information I found is:\n\n"
        f"{retrieved_chunks[0]['text']}\n\n"
        f"Source: page {retrieved_chunks[0]['page']}."
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/")
async def home():
    return {"message": "RAG Backend Running"}


# ── Documents ────────────────────────────────────────────────────────────────

@app.get("/documents", response_model=DocumentsResponse)
async def list_documents():
    """Return all currently indexed PDF files."""
    files = get_indexed_files()
    return DocumentsResponse(
        indexed_files=files,
        total_files=len(files),
    )


@app.delete("/documents/{filename}", response_model=DeleteDocumentResponse)
async def delete_document(filename: str, request: Request):
    """Remove a single PDF's chunks from the vector store."""
    request_id = getattr(request.state, "request_id", "unknown")

    if not is_file_indexed(filename):
        raise HTTPException(
            status_code=404,
            detail=f"'{filename}' is not in the index",
        )

    try:
        loop = asyncio.get_event_loop()
        chunks_removed = await loop.run_in_executor(
            None, remove_from_vector_store, filename
        )

        logger.info(
            "document_deleted request_id=%s filename=%s chunks_removed=%s",
            request_id,
            filename,
            chunks_removed,
        )

        return DeleteDocumentResponse(
            message=f"'{filename}' removed from the index",
            filename=filename,
            chunks_removed=chunks_removed,
            indexed_files=get_indexed_files(),
        )

    except Exception as e:
        logger.exception(
            "document_delete_failed request_id=%s filename=%s error=%s",
            request_id,
            filename,
            str(e),
        )
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/documents", status_code=200)
async def clear_all_documents(request: Request):
    """Wipe the entire vector store and registry (full reset)."""
    request_id = getattr(request.state, "request_id", "unknown")
    try:
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, clear_vector_store)
        logger.info("vector_store_cleared request_id=%s", request_id)
        return {"message": "All documents cleared"}
    except Exception as e:
        logger.exception("clear_failed request_id=%s error=%s", request_id, str(e))
        raise HTTPException(status_code=500, detail=str(e))


# ── Upload ────────────────────────────────────────────────────────────────────

@app.post("/upload", response_model=UploadResponse)
async def upload_pdf(request: Request, file: UploadFile = File(...)):
    filepath = None
    request_id = getattr(request.state, "request_id", "unknown")

    try:
        if not file.filename:
            raise HTTPException(status_code=400, detail="No file selected")

        if not allowed_file(file.filename):
            raise HTTPException(status_code=400, detail="Only PDF files are allowed")

        original_filename = file.filename.replace("/", "_").replace("\\", "_")
        suffix = f"_{uuid.uuid4()}_{original_filename}"

        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            filepath = tmp.name

        with open(filepath, "wb") as f:
            shutil.copyfileobj(file.file, f)

        loop = asyncio.get_event_loop()
        documents = await loop.run_in_executor(None, load_pdf, filepath)
        chunks = await loop.run_in_executor(None, split_documents, documents)

        # Append to (or create) the vector store — never wipe
        await loop.run_in_executor(
            None, add_to_vector_store, chunks, original_filename
        )

        logger.info(
            "pdf_processed request_id=%s filename=%s pages=%s chunks=%s",
            request_id,
            original_filename,
            len(documents),
            len(chunks),
        )

        return UploadResponse(
            message="PDF uploaded and indexed successfully",
            filename=original_filename,
            stored_file=False,
            total_chunks=len(chunks),
            indexed_files=get_indexed_files(),
        )

    except HTTPException:
        raise

    except Exception as e:
        logger.exception(
            "pdf_upload_failed request_id=%s error=%s", request_id, str(e)
        )
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        if filepath and os.path.exists(filepath):
            os.remove(filepath)


# ── Session ───────────────────────────────────────────────────────────────────

@app.post("/session", response_model=SessionResponse, status_code=201)
async def start_session(request: Request):
    request_id = getattr(request.state, "request_id", "unknown")
    session_id = create_session()

    logger.info(
        "session_created request_id=%s session_id=%s", request_id, session_id
    )

    return SessionResponse(
        session_id=session_id,
        greeting=build_greeting_message(),
    )


# ── Chat ──────────────────────────────────────────────────────────────────────

@app.post("/chat", response_model=ChatResponse)
async def chat(body: ChatRequest, request: Request):
    request_id = getattr(request.state, "request_id", "unknown")

    try:
        message = body.message
        session_id = body.session_id
        temperature = parse_temperature(body.temperature)
        file_filter = body.file_filter  # may be None → search all docs

        is_valid, error = validate_user_input(message)
        if not is_valid:
            raise HTTPException(status_code=400, detail=error)

        if not session_id:
            session_id = create_session()
            logger.info(
                "session_created_for_chat request_id=%s session_id=%s",
                request_id,
                session_id,
            )
        elif not session_exists(session_id):
            logger.warning(
                "invalid_session request_id=%s session_id=%s",
                request_id,
                session_id,
            )
            raise HTTPException(status_code=400, detail="Invalid session_id")

        previous_messages = get_recent_messages(session_id, limit=3)

        if is_document_summary_question(message):
            retrieved_chunks = retrieve_document_context(file_filter=file_filter)
            answer_mode = "document_summary"
        else:
            retrieved_chunks = retrieve_relevant_chunks(
                message, file_filter=file_filter
            )
            answer_mode = "focused_answer"

        logger.info(
            "chat_retrieval_completed request_id=%s session_id=%s mode=%s "
            "context_messages=%s sources=%s temperature=%s file_filter=%s",
            request_id,
            session_id,
            answer_mode,
            len(previous_messages),
            len(retrieved_chunks),
            temperature,
            file_filter,
        )

        loop = asyncio.get_event_loop()
        answer = await loop.run_in_executor(
            None,
            generate_answer,
            message,
            previous_messages,
            retrieved_chunks,
            answer_mode,
            temperature,
        )
        answer = apply_output_guardrails(answer)

        add_message(session_id, "user", message)
        add_message(session_id, "assistant", answer)

        return ChatResponse(
            session_id=session_id,
            answer=answer,
            context_messages_used=previous_messages,
            sources=format_sources(retrieved_chunks),
            temperature_used=temperature,
        )

    except HTTPException:
        raise

    except LLMError as e:
        logger.exception(
            "chat_llm_failed request_id=%s error=%s", request_id, str(e)
        )
        return JSONResponse(
            status_code=502,
            content={"error": "LLM API failed", "details": str(e)},
        )

    except Exception as e:
        logger.exception(
            "chat_failed request_id=%s error=%s", request_id, str(e)
        )
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)