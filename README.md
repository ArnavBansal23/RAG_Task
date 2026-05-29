# RAG PDF Backend

Small Flask backend for a PDF-based RAG internship task.

## Features

- Upload PDF files.
- Extract PDF text.
- Delete uploaded PDF files after processing.
- Split text into chunks.
- Store chunks in a local ChromaDB vector database.
- Retrieve relevant chunks for a user question.
- Maintain chat sessions in SQLite.
- Use the last 3 previous messages as conversation context.
- Apply basic input and output guardrails.
- Optionally use Gemini if `GEMINI_API_KEY` is present.
- Fall back to a local extractive answer if Gemini is not configured.
- Allow per-request LLM temperature control.
- Add response timing to every API response.
- Write backend logs to the terminal and `logs/app.log`.

## Behavior Notes

- Uploaded PDFs are temporary. They are processed, stored as chunks in ChromaDB, and then deleted.
- The app keeps only the latest uploaded PDF in ChromaDB.
- Every response includes `response_time_ms` in the JSON body and `X-Response-Time-ms` in the response headers.
- Every response includes a `request_id` in the JSON body and `X-Request-ID` in the response headers.
- Logs include request start/end, response time, upload processing details, chat retrieval details, and error stack traces.

## Setup

```bash
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

## Frontend Setup

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open:

```bash
http://127.0.0.1:5173
```

## Optional Gemini Setup

Add this to `.env`:

```bash
GEMINI_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-2.5-flash-lite
```

## Endpoints

### Health

```bash
GET /
```

### Upload PDF

```bash
POST /upload
form-data:
  file: your.pdf
```

### Create Session

```bash
POST /session
```

Returns a `session_id` and a default greeting string for the UI.

### Chat

```bash
POST /chat
Content-Type: application/json

{
  "session_id": "optional-session-id",
  "message": "What is this PDF about?",
  "temperature": 0.4
}
```

If `session_id` is not provided, the backend creates one automatically.
If `temperature` is omitted, the backend uses `GEMINI_TEMPERATURE` or `0.4`.
