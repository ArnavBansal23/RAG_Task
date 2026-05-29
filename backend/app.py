from flask import Flask, g, request
from dotenv import load_dotenv
from werkzeug.utils import secure_filename
from logging.handlers import RotatingFileHandler
import logging
import os
import tempfile
import time
import uuid

from guardrails import apply_output_guardrails, validate_user_input
from memory import (
    add_message,
    create_session,
    get_recent_messages,
    init_db,
    session_exists
)
from vector_store import (
    create_vector_store,
    load_pdf,
    retrieve_document_context,
    retrieve_relevant_chunks,
    split_documents
)

load_dotenv()

app = Flask(__name__)

ALLOWED_EXTENSIONS = {"pdf"}
LOG_FOLDER = "logs"
LOG_FILE = os.path.join(LOG_FOLDER, "app.log")
DEFAULT_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.4"))

init_db()


def setup_logging():
    os.makedirs(LOG_FOLDER, exist_ok=True)

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    )

    file_handler = RotatingFileHandler(
        LOG_FILE,
        maxBytes=1_000_000,
        backupCount=3
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.INFO)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    stream_handler.setLevel(logging.INFO)

    app.logger.handlers.clear()
    app.logger.addHandler(file_handler)
    app.logger.addHandler(stream_handler)
    app.logger.setLevel(logging.INFO)
    app.logger.propagate = False


setup_logging()


class LLMError(Exception):
    pass


@app.before_request
def start_timer():
    g.start_time = time.perf_counter()
    g.request_id = str(uuid.uuid4())
    app.logger.info(
        "request_started request_id=%s method=%s path=%s remote_addr=%s",
        g.request_id,
        request.method,
        request.path,
        request.remote_addr
    )


@app.after_request
def add_response_time(response):
    elapsed_ms = round((time.perf_counter() - g.start_time) * 1000, 2)
    response.headers["X-Response-Time-ms"] = str(elapsed_ms)
    response.headers["X-Request-ID"] = g.request_id
    response.headers["Access-Control-Allow-Origin"] = os.getenv(
        "FRONTEND_ORIGIN",
        "http://127.0.0.1:5173"
    )
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    response.headers["Access-Control-Allow-Methods"] = "GET,POST,OPTIONS"

    if response.is_json:
        data = response.get_json(silent=True)

        if isinstance(data, dict) and "response_time_ms" not in data:
            data["response_time_ms"] = elapsed_ms
            data["request_id"] = g.request_id
            response.set_data(app.json.dumps(data))
            response.content_type = "application/json"

    app.logger.info(
        "request_finished request_id=%s method=%s path=%s status=%s response_time_ms=%s",
        g.request_id,
        request.method,
        request.path,
        response.status_code,
        elapsed_ms
    )

    return response


def allowed_file(filename):
    return (
        "." in filename and
        filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


@app.route("/")
def home():
    return {
        "message": "RAG Backend Running"
    }


@app.route("/upload", methods=["POST"])
def upload_pdf():
    filepath = None

    try:
        if "file" not in request.files:
            return {
                "error": "No file provided"
            }, 400

        file = request.files["file"]
        original_filename = secure_filename(file.filename)

        if file.filename == "":
            return {
                "error": "No file selected"
            }, 400

        if not allowed_file(file.filename):
            return {
                "error": "Only PDF files are allowed"
            }, 400

        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=f"_{uuid.uuid4()}_{original_filename}"
        ) as temp_file:
            filepath = temp_file.name

        file.save(filepath)

        documents = load_pdf(filepath)
        chunks = split_documents(documents)
        create_vector_store(chunks)

        app.logger.info(
            "pdf_processed request_id=%s filename=%s pages=%s chunks=%s stored_file=false",
            g.request_id,
            original_filename,
            len(documents),
            len(chunks)
        )

        return {
            "message": "PDF uploaded and processed successfully",
            "filename": original_filename,
            "stored_file": False,
            "total_chunks": len(chunks)
        }, 200

    except Exception as e:
        app.logger.exception(
            "pdf_upload_failed request_id=%s error=%s",
            g.request_id,
            str(e)
        )

        return {
            "error": str(e)
        }, 500

    finally:
        if filepath and os.path.exists(filepath):
            os.remove(filepath)


@app.route("/session", methods=["POST"])
def start_session():
    session_id = create_session()
    app.logger.info(
        "session_created request_id=%s session_id=%s",
        g.request_id,
        session_id
    )

    return {
        "session_id": session_id,
        "greeting": build_greeting_message()
    }, 201


@app.route("/chat", methods=["POST"])
def chat():
    try:
        data = request.get_json(silent=True) or {}
        message = data.get("message", "")
        session_id = data.get("session_id")
        temperature = parse_temperature(data.get("temperature"))

        is_valid, error = validate_user_input(message)
        if not is_valid:
            return {
                "error": error
            }, 400

        if not session_id:
            session_id = create_session()
            app.logger.info(
                "session_created_for_chat request_id=%s session_id=%s",
                g.request_id,
                session_id
            )
        elif not session_exists(session_id):
            app.logger.warning(
                "invalid_session request_id=%s session_id=%s",
                g.request_id,
                session_id
            )
            return {
                "error": "Invalid session_id"
            }, 400

        previous_messages = get_recent_messages(session_id, limit=3)

        if is_document_summary_question(message):
            retrieved_chunks = retrieve_document_context()
            answer_mode = "document_summary"
        else:
            retrieved_chunks = retrieve_relevant_chunks(message)
            answer_mode = "focused_answer"

        app.logger.info(
            "chat_retrieval_completed request_id=%s session_id=%s mode=%s context_messages=%s sources=%s temperature=%s",
            g.request_id,
            session_id,
            answer_mode,
            len(previous_messages),
            len(retrieved_chunks),
            temperature
        )

        answer = generate_answer(
            message,
            previous_messages,
            retrieved_chunks,
            answer_mode,
            temperature
        )
        answer = apply_output_guardrails(answer)

        add_message(session_id, "user", message)
        add_message(session_id, "assistant", answer)

        return {
            "session_id": session_id,
            "answer": answer,
            "context_messages_used": previous_messages,
            "sources": format_sources(retrieved_chunks),
            "temperature_used": temperature
        }, 200

    except LLMError as e:
        app.logger.exception(
            "chat_llm_failed request_id=%s error=%s",
            g.request_id,
            str(e)
        )
        return {
            "error": "LLM API failed",
            "details": str(e)
        }, 502

    except Exception as e:
        app.logger.exception(
            "chat_failed request_id=%s error=%s",
            g.request_id,
            str(e)
        )
        return {
            "error": str(e)
        }, 500


def is_document_summary_question(message):
    lowered_message = message.lower()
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
        "all the content"
    ]

    return any(phrase in lowered_message for phrase in summary_phrases)


def build_greeting_message():
    return (
        "Hello. I'm ready when you are. Upload a PDF, then ask for a summary, "
        "a focused fact, or a follow-up grounded in the document."
    )


def parse_temperature(raw_value):
    if raw_value is None or raw_value == "":
        return DEFAULT_TEMPERATURE

    try:
        temperature = float(raw_value)
    except (TypeError, ValueError):
        return DEFAULT_TEMPERATURE

    return max(0.0, min(2.0, temperature))


def format_sources(chunks, limit=12):
    sources = []
    seen_pages = set()

    for chunk in chunks:
        page = chunk["page"]

        if page in seen_pages:
            continue

        source = {"page": page}

        if chunk["score"] is not None:
            source["score"] = chunk["score"]

        sources.append(source)
        seen_pages.add(page)

        if len(sources) >= limit:
            break

    return sources


def generate_answer(
    question,
    previous_messages,
    retrieved_chunks,
    answer_mode="focused_answer",
    temperature=DEFAULT_TEMPERATURE
):
    if not retrieved_chunks:
        return "I could not find relevant information in the uploaded PDF."

    context = build_context(previous_messages, retrieved_chunks)
    llm_answer = generate_llm_answer(question, context, answer_mode, temperature)

    if llm_answer:
        return llm_answer

    return (
        "Based on the uploaded PDF, the most relevant information I found is:\n\n"
        f"{retrieved_chunks[0]['text']}\n\n"
        f"Source: page {retrieved_chunks[0]['page']}."
    )


def build_context(previous_messages, retrieved_chunks):
    context_lines = []

    if previous_messages:
        context_lines.append("Recent conversation:")
        for message in previous_messages:
            context_lines.append(f"{message['role']}: {message['content']}")

    context_lines.append("Relevant PDF content:")
    for chunk in retrieved_chunks:
        context_lines.append(f"Page {chunk['page']}: {chunk['text']}")

    return "\n".join(context_lines)


def generate_groq_answer(
    question,
    context,
    answer_mode="focused_answer",
    temperature=DEFAULT_TEMPERATURE,
    api_key=None
):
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
        "answer in your own words. Include page numbers for specific claims "
        "when the context provides them. If the context does not support an "
        "answer at all, say that the uploaded PDF context does not contain "
        "enough information.\n\n"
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
    question,
    context,
    answer_mode="focused_answer",
    temperature=DEFAULT_TEMPERATURE,
    api_key=None
):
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
        "answer in your own words. Include page numbers for specific claims "
        "when the context provides them. If the context does not support an "
        "answer at all, say that the uploaded PDF context does not contain "
        "enough information.\n\n"
        f"{task_instruction}\n\n"
        f"Context:\n{context}\n\n"
        f"Question: {question}"
    )

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            contents=prompt,
            config=types.GenerateContentConfig(temperature=temperature)
        )
        return response.text

    except Exception as e:
        raise LLMError(str(e)) from e


def generate_llm_answer(
    question,
    context,
    answer_mode="focused_answer",
    temperature=DEFAULT_TEMPERATURE
):
    groq_key = os.getenv("GROQ_API_KEY")
    gemini_key = os.getenv("GEMINI_API_KEY")

    if groq_key:
        return generate_groq_answer(question, context, answer_mode, temperature, groq_key)

    if gemini_key:
        return generate_gemini_answer(question, context, answer_mode, temperature, gemini_key)

    raise LLMError("No LLM API key configured. Set GROQ_API_KEY or GEMINI_API_KEY in your .env file.")


if __name__ == "__main__":
    app.run(debug=True)