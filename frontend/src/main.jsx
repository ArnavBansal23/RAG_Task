// main.jsx
import React from 'react';
import { createRoot } from 'react-dom/client';
import {
  AlertCircle,
  BrainCircuit,
  ChevronRight,
  CheckCircle2,
  Clock3,
  FileText,
  Globe2,
  HelpCircle,
  History,
  Library,
  Loader2,
  MessageSquare,
  PanelRightOpen,
  Paperclip,
  Plus,
  Search,
  Send,
  Server,
  Settings,
  ShieldCheck,
  Sparkles,
  Trash2,
  UserCircle2,
  Upload,
  UserRound,
  X,
} from 'lucide-react';
import './styles.css';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000';

function App() {
  const [sessionId, setSessionId] = React.useState('');
  const [selectedFiles, setSelectedFiles] = React.useState([]);
  const [indexedFiles, setIndexedFiles] = React.useState([]);
  const [isUploading, setIsUploading] = React.useState(false);
  const [uploadError, setUploadError] = React.useState('');

  const [messages, setMessages] = React.useState([createGreetingMessage()]);
  const [input, setInput] = React.useState('');
  const [isSending, setIsSending] = React.useState(false);
  const [apiError, setApiError] = React.useState('');
  const [isSourcePanelOpen, setIsSourcePanelOpen] = React.useState(false);

  const messagesContainerRef = React.useRef(null);
  const shouldAutoScrollRef = React.useRef(true);
  const fileInputRef = React.useRef(null);

  React.useEffect(() => {
    createSession();
    fetchIndexedFiles();
  }, []);

  React.useEffect(() => {
    const container = messagesContainerRef.current;
    if (!container) return;
    const isNearBottom =
      container.scrollHeight - container.scrollTop - container.clientHeight <= 100;
    if (shouldAutoScrollRef.current || isNearBottom) {
      container.scrollTo({ top: container.scrollHeight, behavior: 'auto' });
      shouldAutoScrollRef.current = true;
    }
  }, [messages, isSending]);

  function handleMessagesScroll(event) {
    const c = event.currentTarget;
    shouldAutoScrollRef.current =
      c.scrollHeight - c.scrollTop - c.clientHeight <= 100;
  }

  async function createSession() {
    setApiError('');
    try {
      const response = await fetch(`${API_BASE_URL}/session`, { method: 'POST' });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Unable to create session');
      setSessionId(data.session_id);
      if (data.greeting) setMessages([createGreetingMessage(data.greeting)]);
    } catch (error) {
      setApiError(error.message);
    }
  }

  function startNewChat() {
    setMessages([createGreetingMessage()]);
    setInput('');
    setIsSourcePanelOpen(false);
    createSession();
  }

  async function fetchIndexedFiles() {
    try {
      const response = await fetch(`${API_BASE_URL}/documents`);
      const data = await response.json();
      if (response.ok) setIndexedFiles(data.indexed_files || []);
    } catch {
      // non-fatal
    }
  }

  async function handleFileInputChange(event) {
    const files = Array.from(event.target.files || []);
    setSelectedFiles(files);
    setUploadError('');
  }

  async function uploadFiles(event) {
    event.preventDefault();
    if (selectedFiles.length === 0) {
      setUploadError('Choose at least one PDF before uploading.');
      return;
    }

    setIsUploading(true);
    setUploadError('');
    let lastIndexedFiles = indexedFiles;

    for (const file of selectedFiles) {
      const formData = new FormData();
      formData.append('file', file);
      try {
        const response = await fetch(`${API_BASE_URL}/upload`, {
          method: 'POST',
          body: formData,
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || data.error || 'Upload failed');
        lastIndexedFiles = data.indexed_files || lastIndexedFiles;
      } catch (error) {
        setUploadError(`Failed to upload "${file.name}": ${error.message}`);
        setIsUploading(false);
        await fetchIndexedFiles();
        return;
      }
    }

    setIndexedFiles(lastIndexedFiles);
    setSelectedFiles([]);
    if (fileInputRef.current) fileInputRef.current.value = '';
    setIsUploading(false);
  }

  async function removeFile(filename) {
    try {
      const response = await fetch(
        `${API_BASE_URL}/documents/${encodeURIComponent(filename)}`,
        { method: 'DELETE' },
      );
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || data.error || 'Delete failed');
      setIndexedFiles(data.indexed_files || []);
    } catch (error) {
      setApiError(error.message);
    }
  }

  async function sendMessage(event) {
    event.preventDefault();
    const question = input.trim();
    if (!question || isSending) return;

    setMessages((prev) => [
      ...prev,
      { id: crypto.randomUUID(), role: 'user', content: question },
    ]);
    setInput('');
    setIsSending(true);
    setApiError('');

    try {
      const response = await fetch(`${API_BASE_URL}/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: sessionId, message: question }),
      });
      const data = await response.json();
      if (!response.ok)
        throw new Error(data.details || data.error || 'Chat request failed');

      if (!sessionId) setSessionId(data.session_id);

      setMessages((prev) => [
        ...prev,
        {
          id: crypto.randomUUID(),
          role: 'assistant',
          content: data.answer,
          sources: data.sources || [],
        },
      ]);
    } catch (error) {
      setMessages((prev) => [
        ...prev,
        { id: crypto.randomUUID(), role: 'assistant', content: error.message, isError: true },
      ]);
    } finally {
      setIsSending(false);
    }
  }

  const canChat = indexedFiles.length > 0;

  const latestAssistantMessage = [...messages]
    .reverse()
    .find((m) => m.role === 'assistant' && !m.isError && !m.isGreeting);

  const headerTitle =
    indexedFiles.length === 0
      ? 'Document Intelligence Workspace'
      : indexedFiles.length === 1
      ? indexedFiles[0].filename
      : `${indexedFiles.length} documents indexed`;

  return (
    <main className="app-shell">
      <Sidebar
        apiError={apiError}
        fileInputRef={fileInputRef}
        indexedFiles={indexedFiles}
        isUploading={isUploading}
        onFileChange={handleFileInputChange}
        onNewChat={startNewChat}
        onRemoveFile={removeFile}
        onUpload={uploadFiles}
        selectedFiles={selectedFiles}
        sessionId={sessionId}
        uploadError={uploadError}
      />

      <section className="chat-panel">
        <div className="chat-header">
          <div className="session-copy">
            <span className="eyebrow">
              <Sparkles size={14} />
              Active Session
            </span>
            <h2>{headerTitle}</h2>
          </div>
          <div className="header-actions">
            <div className={canChat ? 'ready-pill' : 'idle-pill'}>
              {canChat ? <CheckCircle2 size={16} /> : <Clock3 size={16} />}
              <span>{canChat ? `${indexedFiles.length} indexed` : 'Waiting'}</span>
            </div>
            <button className="icon-button" type="button" aria-label="Search">
              <Search size={18} />
            </button>
            <button
              className="icon-button panel-toggle"
              type="button"
              aria-label="Open source analysis"
              onClick={() => setIsSourcePanelOpen(true)}
            >
              <PanelRightOpen size={18} />
            </button>
          </div>
        </div>

        <div
          className="messages"
          ref={messagesContainerRef}
          onScroll={handleMessagesScroll}
        >
          {messages.length === 0 ? (
            <div className="empty-state">
              <BrainCircuit size={38} />
              <h3>No questions yet</h3>
              <p>
                Upload one or more PDFs, then ask for summaries, definitions,
                page-specific facts, or cross-document analysis.
              </p>
            </div>
          ) : (
            messages.map((message) => (
              <MessageBubble
                key={message.id}
                indexedFiles={indexedFiles}
                message={message}
                onOpenSources={() => setIsSourcePanelOpen(true)}
              />
            ))
          )}
          {isSending ? (
            <div className="message assistant">
              <div className="avatar">
                <BrainCircuit size={18} />
              </div>
              <div className="assistant-response loading-bubble">
                <Loader2 className="spin" size={18} />
                <span>Thinking with retrieved context...</span>
              </div>
            </div>
          ) : null}
        </div>

        <div className="composer-wrap">
          <form className="composer" onSubmit={sendMessage}>
            <Paperclip size={19} />
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={!canChat || isSending}
              placeholder={
                canChat
                  ? 'Ask a question about the uploaded PDFs...'
                  : 'Upload at least one PDF first'
              }
            />
            <button
              disabled={!canChat || isSending || !input.trim()}
              type="submit"
              aria-label="Send message"
            >
              {isSending ? <Loader2 className="spin" size={19} /> : <Send size={19} />}
            </button>
          </form>
          <p className="disclaimer">
            Responses are grounded in retrieved document context and may need
            verification for critical use.
          </p>
        </div>
      </section>

      <SourcePanel
        indexedFiles={indexedFiles}
        isOpen={isSourcePanelOpen}
        latestMessage={latestAssistantMessage}
        onClose={() => setIsSourcePanelOpen(false)}
      />
    </main>
  );
}

// ---------------------------------------------------------------------------
// Sidebar
// ---------------------------------------------------------------------------

function Sidebar({
  apiError,
  fileInputRef,
  indexedFiles,
  isUploading,
  onFileChange,
  onNewChat,
  onRemoveFile,
  onUpload,
  selectedFiles,
  sessionId,
  uploadError,
}) {
  const totalChunks = indexedFiles.reduce((sum, f) => sum + (f.chunk_count || 0), 0);

  return (
    <section className="sidebar">
      <div className="brand">
        <div className="brand-mark">
          <BrainCircuit size={23} />
        </div>
        <div>
          <h1>PDF RAG Assistant</h1>
          <p>RAG CO-PROCESSOR</p>
        </div>
      </div>

      <button className="new-chat-button" type="button" onClick={onNewChat}>
        <Plus size={18} />
        <span>New Chat</span>
      </button>

      <nav className="nav-list" aria-label="Primary">
        <a className="nav-item active" href="#chat">
          <MessageSquare size={18} />
          <span>Chat</span>
        </a>
        <a className="nav-item" href="#library">
          <Library size={18} />
          <span>Library</span>
        </a>
        <a className="nav-item" href="#history">
          <History size={18} />
          <span>History</span>
        </a>
        <a className="nav-item" href="#settings">
          <Settings size={18} />
          <span>Settings</span>
        </a>
      </nav>

      <form className="upload-panel" onSubmit={onUpload}>
        <div className="panel-header">
          <Upload size={18} />
          <h2>Knowledge Source</h2>
        </div>

        <label className="file-drop">
          <input
            ref={fileInputRef}
            type="file"
            accept="application/pdf"
            multiple
            onChange={onFileChange}
          />
          <FileText size={24} />
          <span>
            {selectedFiles.length === 0
              ? 'Choose PDF file(s)'
              : selectedFiles.length === 1
              ? selectedFiles[0].name
              : `${selectedFiles.length} files selected`}
          </span>
        </label>

        <button className="primary-button" disabled={isUploading} type="submit">
          {isUploading ? <Loader2 className="spin" size={18} /> : <Upload size={18} />}
          <span>{isUploading ? 'Processing…' : 'Upload PDF(s)'}</span>
        </button>

        {uploadError ? (
          <div className="error-card" style={{ marginTop: '0.5rem' }}>
            <AlertCircle size={16} />
            <span>{uploadError}</span>
          </div>
        ) : null}
      </form>

      <IndexedFileList files={indexedFiles} onRemove={onRemoveFile} />

      <div className="status-card success" style={{ display: indexedFiles.length ? undefined : 'none' }}>
        <div className="status-title">
          <CheckCircle2 size={18} />
          <span>{indexedFiles.length} document(s) indexed</span>
        </div>
        <div className="stats-grid">
          <div>
            <strong>{totalChunks || '-'}</strong>
            <span>Total Chunks</span>
          </div>
        </div>
      </div>

      <div className="meta-card">
        <div className="meta-row">
          <Server size={16} />
          <span>Session</span>
        </div>
        <code>{sessionId || 'Creating session...'}</code>
      </div>

      {apiError ? (
        <div className="error-card">
          <AlertCircle size={18} />
          <span>{apiError}</span>
        </div>
      ) : null}

      <div className="sidebar-bottom">
        <a className="aux-link" href="#help">
          <HelpCircle size={17} />
          <span>Help</span>
        </a>
        <a className="aux-link" href="#sign-out">
          <ChevronRight size={17} />
          <span>Sign Out</span>
        </a>
        <div className="profile-row">
          <div className="profile-avatar">
            <UserCircle2 size={22} />
          </div>
          <div>
            <strong>Arnav Bansal</strong>
            <span>Pro Plan</span>
          </div>
        </div>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------------------
// IndexedFileList
// ---------------------------------------------------------------------------

function IndexedFileList({ files, onRemove }) {
  if (!files.length) return null;

  return (
    <div className="indexed-file-list">
      <p className="indexed-file-list__label">Indexed documents</p>
      {files.map((file) => (
        <div key={file.filename} className="indexed-file-item">
          <FileText size={14} />
          <span className="indexed-file-item__name" title={file.filename}>
            {file.filename}
          </span>
          <span className="indexed-file-item__chunks">{file.chunk_count}ch</span>
          <button
            type="button"
            className="icon-button indexed-file-item__remove"
            aria-label={`Remove ${file.filename}`}
            onClick={() => onRemove(file.filename)}
          >
            <Trash2 size={14} />
          </button>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
// MessageBubble
// ---------------------------------------------------------------------------

function MessageBubble({ indexedFiles, message, onOpenSources }) {
  const isUser = message.role === 'user';

  if (message.isGreeting) {
    return (
      <div className="greeting-card">
        <div className="greeting-icon">
          <Sparkles size={18} />
        </div>
        <div>
          <div className="greeting-label">Session Ready</div>
          <p>{message.content}</p>
        </div>
      </div>
    );
  }

  return (
    <div className={`message ${isUser ? 'user' : 'assistant'}`}>
      <div className="avatar">
        {isUser ? <UserRound size={18} /> : <BrainCircuit size={18} />}
      </div>
      <div
        className={
          isUser ? 'bubble' : `assistant-response ${message.isError ? 'bubble-error' : ''}`
        }
      >
        {!isUser ? (
          <div className="model-label">
            <Globe2 size={15} />
            <span>MODEL NAME CORE V4</span>
          </div>
        ) : null}
        <FormattedText text={message.content} />
        {!isUser && !message.isError ? (
          <div className="answer-meta">
            {dedupeSourceLabels(message.sources).map((label, index) => (
              <button type="button" key={`${label}-${index}`} onClick={onOpenSources}>
                <FileText size={14} />
                {label}
              </button>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
}

// ✅ CHANGED: shows only "Page N" — no file path exposed
function dedupeSourceLabels(sources = []) {
  const seen = new Set();
  const labels = [];
  for (const s of sources.slice(0, 6)) {
    const label = `Page ${s.page}`;
    if (!seen.has(label)) {
      seen.add(label);
      labels.push(label);
    }
    if (labels.length >= 3) break;
  }
  return labels;
}

// ---------------------------------------------------------------------------
// SourcePanel
// ---------------------------------------------------------------------------

// ✅ CHANGED: title shows "Document" instead of the raw temp filepath
function SourcePanel({ indexedFiles, isOpen, latestMessage, onClose }) {
  const sources = latestMessage?.sources?.length
    ? latestMessage.sources
    : [{ page: '-', score: null, source: '' }];

  return (
    <aside className={`source-panel ${isOpen ? 'open' : ''}`} aria-label="Source analysis">
      <div className="source-header">
        <div>
          <span>SOURCE ANALYSIS</span>
          <h2>Retrieved Context</h2>
        </div>
        <button
          className="icon-button"
          type="button"
          onClick={onClose}
          aria-label="Close source analysis"
        >
          <X size={18} />
        </button>
      </div>

      <div className="source-list">
        {sources.slice(0, 4).map((source, index) => {
          const relevance = getRelevance(source, index);

          return (
            <article className="source-card" key={`${source.page}-${index}`}>
              <div className="source-card-top">
                <div className="doc-title">
                  <FileText size={18} />
                  <strong>Document</strong>
                </div>
                <span
                  className={`relevance-badge ${
                    relevance >= 80 ? 'high' : relevance >= 60 ? 'medium' : 'low'
                  }`}
                >
                  Relevance: {relevance}%
                </span>
              </div>
              <p className="source-page-label">Page {source.page}</p>
              <p>{makeExcerpt(latestMessage?.content)}</p>
              <a href="#source-view">VIEW FULL DOC</a>
            </article>
          );
        })}
      </div>

      <div className="retrieval-card">
        <div className="retrieval-title">
          <ShieldCheck size={18} />
          <span>Retrieval Status</span>
        </div>
        <div className="mini-chart" aria-hidden="true">
          <span /><span /><span /><span /><span />
        </div>
      </div>
    </aside>
  );
}

// ---------------------------------------------------------------------------
// Utilities
// ---------------------------------------------------------------------------

function createGreetingMessage(text) {
  return {
    id: crypto.randomUUID(),
    role: 'assistant',
    content:
      text ||
      "Hello. I'm ready when you are. Upload one or more PDFs, then ask for a summary, a focused fact, or a follow-up grounded in the documents.",
    isGreeting: true,
  };
}

function getRelevance(source, index) {
  if (typeof source.score === 'number') {
    return Math.max(48, Math.min(96, Math.round(96 - source.score * 12)));
  }
  return Math.max(62, 94 - index * 8);
}

function makeExcerpt(content) {
  const clean = String(content || 'Retrieved context will appear here after the first grounded response.')
    .replace(/\s+/g, ' ')
    .trim();
  return clean.length > 148 ? `${clean.slice(0, 148)}...` : clean;
}

function FormattedText({ text }) {
  const lines = String(text || '').split('\n');
  return (
    <div className="formatted-text">
      {lines.map((line, index) => (
        <p key={`${line}-${index}`}>{formatInline(line)}</p>
      ))}
    </div>
  );
}

function formatInline(text) {
  const parts = [];
  const pattern = /(\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\)|\$[^$]+\$)/g;
  let lastIndex = 0;
  let match;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) parts.push(text.slice(lastIndex, match.index));
    const token = match[0];
    if (token.startsWith('**')) {
      parts.push(<strong key={`${token}-${match.index}`}>{token.slice(2, -2)}</strong>);
    } else if (token.startsWith('[')) {
      const lm = token.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
      parts.push(
        <a key={`${token}-${match.index}`} href={lm?.[2] || '#'} target="_blank" rel="noreferrer">
          <em>{lm?.[1] || token}</em>
        </a>,
      );
    } else {
      parts.push(
        <span className="math-token" key={`${token}-${match.index}`}>{token}</span>,
      );
    }
    lastIndex = pattern.lastIndex;
  }

  if (lastIndex < text.length) parts.push(text.slice(lastIndex));
  return parts;
}

createRoot(document.getElementById('root')).render(<App />);