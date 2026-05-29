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
  UserCircle2,
  Upload,
  UserRound,
  X,
} from 'lucide-react';
import './styles.css';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000';

function App() {
  const [sessionId, setSessionId] = React.useState('');
  const [selectedFile, setSelectedFile] = React.useState(null);
  const [uploadState, setUploadState] = React.useState({
    status: 'idle',
    message: 'Upload a PDF to begin.',
    filename: '',
    chunks: 0,
  });
  const [messages, setMessages] = React.useState([createGreetingMessage()]);
  const [input, setInput] = React.useState('');
  
  const [isUploading, setIsUploading] = React.useState(false);
  const [isSending, setIsSending] = React.useState(false);
  const [apiError, setApiError] = React.useState('');
  const [isSourcePanelOpen, setIsSourcePanelOpen] = React.useState(false);
  const messagesContainerRef = React.useRef(null);
  const shouldAutoScrollRef = React.useRef(true);

  React.useEffect(() => {
    createSession();
  }, []);

  React.useEffect(() => {
    const container = messagesContainerRef.current;

    if (!container) {
      return;
    }

    const isNearBottom = container.scrollHeight - container.scrollTop - container.clientHeight <= 100;

    if (shouldAutoScrollRef.current || isNearBottom) {
      container.scrollTo({
        top: container.scrollHeight,
        behavior: 'auto',
      });
      shouldAutoScrollRef.current = true;
    }
  }, [messages, isSending]);

  function handleMessagesScroll(event) {
    const container = event.currentTarget;
    shouldAutoScrollRef.current = container.scrollHeight - container.scrollTop - container.clientHeight <= 100;
  }

  async function createSession() {
    setApiError('');

    try {
      const response = await fetch(`${API_BASE_URL}/session`, {
        method: 'POST',
      });
      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.error || 'Unable to create session');
      }

      setSessionId(data.session_id);

      if (data.greeting) {
        setMessages([createGreetingMessage(data.greeting)]);
      }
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

  async function uploadPdf(event) {
    event.preventDefault();

    if (!selectedFile) {
      setUploadState({
        status: 'error',
        message: 'Choose a PDF before uploading.',
        filename: '',
        chunks: 0,
      });
      return;
    }

    const formData = new FormData();
    formData.append('file', selectedFile);

    setIsUploading(true);
    setApiError('');
    setUploadState({
      status: 'loading',
      message: 'Processing PDF and building ChromaDB index...',
      filename: selectedFile.name,
      chunks: 0,
    });

    try {
      const response = await fetch(`${API_BASE_URL}/upload`, {
        method: 'POST',
        body: formData,
      });
      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.error || 'Upload failed');
      }

      setUploadState({
        status: 'success',
        message: data.message,
        filename: data.filename,
        chunks: data.total_chunks,
      });
      setMessages([createGreetingMessage()]);
      setIsSourcePanelOpen(false);
    } catch (error) {
      setUploadState({
        status: 'error',
        message: error.message,
        filename: selectedFile.name,
        chunks: 0,
      });
    } finally {
      setIsUploading(false);
    }
  }

  async function sendMessage(event) {
    event.preventDefault();

    const question = input.trim();

    if (!question || isSending) {
      return;
    }

    const userMessage = {
      id: crypto.randomUUID(),
      role: 'user',
      content: question,
    };

    setMessages((current) => [...current, userMessage]);
    setInput('');
    setIsSending(true);
    setApiError('');

    try {
      const response = await fetch(`${API_BASE_URL}/chat`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          session_id: sessionId,
          message: question,
        }),
      });
      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.details || data.error || 'Chat request failed');
      }

      if (!sessionId) {
        setSessionId(data.session_id);
      }

      setMessages((current) => [
        ...current,
        {
          id: crypto.randomUUID(),
          role: 'assistant',
          content: data.answer,
          sources: data.sources || [],
        },
      ]);
    } catch (error) {
      setMessages((current) => [
        ...current,
        {
          id: crypto.randomUUID(),
          role: 'assistant',
          content: error.message,
          isError: true,
        },
      ]);
    } finally {
      setIsSending(false);
    }
  }

  const canChat = uploadState.status === 'success';
  const latestAssistantMessage = [...messages].reverse().find(
    (message) => message.role === 'assistant' && !message.isError && !message.isGreeting,
  );
  const sourceFilename = uploadState.filename || selectedFile?.name || 'Uploaded document.pdf';

  return (
    <main className="app-shell">
      <Sidebar
        apiError={apiError}
        isUploading={isUploading}
        onNewChat={startNewChat}
        onUpload={uploadPdf}
        selectedFile={selectedFile}
        sessionId={sessionId}
        setSelectedFile={setSelectedFile}
        uploadState={uploadState}
      />

      <section className="chat-panel">
        <div className="chat-header">
          <div className="session-copy">
            <span className="eyebrow">
              <Sparkles size={14} />
              Active Session
            </span>
            <h2>{canChat ? sourceFilename : 'Document Intelligence Workspace'}</h2>
          </div>
          <div className="header-actions">
            <div className={canChat ? 'ready-pill' : 'idle-pill'}>
              {canChat ? <CheckCircle2 size={16} /> : <Clock3 size={16} />}
              <span>{canChat ? 'Indexed' : 'Waiting'}</span>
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

        <div className="messages" ref={messagesContainerRef} onScroll={handleMessagesScroll}>
          {messages.length === 0 ? (
            <div className="empty-state">
              <BrainCircuit size={38} />
              <h3>No questions yet</h3>
              <p>Upload a PDF, then ask for summaries, definitions, page-specific facts, or follow-up analysis.</p>
            </div>
          ) : (
            messages.map((message) => (
              <MessageBubble
                key={message.id}
                filename={sourceFilename}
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
              onChange={(event) => setInput(event.target.value)}
              disabled={!canChat || isSending}
              placeholder={canChat ? 'Ask a question about the uploaded PDF...' : 'Upload a PDF first'}
            />
            <button disabled={!canChat || isSending || !input.trim()} type="submit" aria-label="Send message">
              {isSending ? <Loader2 className="spin" size={19} /> : <Send size={19} />}
            </button>
          </form>
          <p className="disclaimer">Responses are grounded in retrieved document context and may need verification for critical use.</p>
        </div>
      </section>

      <SourcePanel
        filename={sourceFilename}
        isOpen={isSourcePanelOpen}
        latestMessage={latestAssistantMessage}
        onClose={() => setIsSourcePanelOpen(false)}
        uploadState={uploadState}
      />
    </main>
  );
}

function Sidebar({
  apiError,
  isUploading,
  onNewChat,
  onUpload,
  selectedFile,
  sessionId,
  setSelectedFile,
  uploadState,
}) {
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
            type="file"
            accept="application/pdf"
            onChange={(event) => setSelectedFile(event.target.files?.[0] || null)}
          />
          <FileText size={24} />
          <span>{selectedFile ? selectedFile.name : 'Choose a PDF file'}</span>
        </label>

        <button className="primary-button" disabled={isUploading} type="submit">
          {isUploading ? <Loader2 className="spin" size={18} /> : <Upload size={18} />}
          <span>{isUploading ? 'Processing' : 'Upload PDF'}</span>
        </button>
      </form>

      

      <StatusCard uploadState={uploadState} />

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

function StatusCard({ uploadState }) {
  const icon = {
    idle: <Clock3 size={18} />,
    loading: <Loader2 className="spin" size={18} />,
    success: <CheckCircle2 size={18} />,
    error: <AlertCircle size={18} />,
  }[uploadState.status];

  return (
    <div className={`status-card ${uploadState.status}`}>
      <div className="status-title">
        {icon}
        <span>{uploadState.message}</span>
      </div>
      {uploadState.filename ? <p>{uploadState.filename}</p> : null}
      <div className="stats-grid">
        <div>
          <strong>{uploadState.chunks || '-'}</strong>
          <span>Chunks</span>
        </div>
      </div>
    </div>
  );
}

function MessageBubble({ filename, message, onOpenSources }) {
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
      <div className={isUser ? 'bubble' : `assistant-response ${message.isError ? 'bubble-error' : ''}`}>
        {!isUser ? (
          <div className="model-label">
            <Globe2 size={15} />
            <span>MODEL NAME CORE V4</span>
          </div>
        ) : null}

        <FormattedText text={message.content} />

        {!isUser && !message.isError ? (
          <div className="answer-meta">
            {message.sources?.slice(0, 3).map((source, index) => (
              <button type="button" key={`${source.page}-${index}`} onClick={onOpenSources}>
                <FileText size={14} />
                {filename}
              </button>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
}

function createGreetingMessage(text) {
  return {
    id: crypto.randomUUID(),
    role: 'assistant',
    content:
      text ||
      'Hello. I’m ready when you are. Upload a PDF, then ask for a summary, a focused fact, or a follow-up grounded in the document.',
    isGreeting: true,
  };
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
    if (match.index > lastIndex) {
      parts.push(text.slice(lastIndex, match.index));
    }

    const token = match[0];
    if (token.startsWith('**')) {
      parts.push(<strong key={`${token}-${match.index}`}>{token.slice(2, -2)}</strong>);
    } else if (token.startsWith('[')) {
      const linkMatch = token.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
      parts.push(
        <a key={`${token}-${match.index}`} href={linkMatch?.[2] || '#'} target="_blank" rel="noreferrer">
          <em>{linkMatch?.[1] || token}</em>
        </a>,
      );
    } else {
      parts.push(<span className="math-token" key={`${token}-${match.index}`}>{token}</span>);
    }

    lastIndex = pattern.lastIndex;
  }

  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex));
  }

  return parts;
}

function SourcePanel({ filename, isOpen, latestMessage, onClose, uploadState }) {
  const sources = latestMessage?.sources?.length ? latestMessage.sources : [{ page: '-', score: null }];

  return (
    <aside className={`source-panel ${isOpen ? 'open' : ''}`} aria-label="Source analysis">
      <div className="source-header">
        <div>
          <span>SOURCE ANALYSIS</span>
          <h2>Retrieved Context</h2>
        </div>
        <button className="icon-button" type="button" onClick={onClose} aria-label="Close source analysis">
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
                  <strong>{filename}</strong>
                </div>
                <span className={`relevance-badge ${relevance >= 80 ? 'high' : relevance >= 60 ? 'medium' : 'low'}`}>
                  Relevance: {relevance}%
                </span>
              </div>
              <p>
                {makeExcerpt(latestMessage?.content, source.page)}
              </p>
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
          <span />
          <span />
          <span />
          <span />
          <span />
        </div>
        
      </div>
    </aside>
  );
}

function getRelevance(source, index) {
  if (typeof source.score === 'number') {
    return Math.max(48, Math.min(96, Math.round(96 - source.score * 12)));
  }

  return Math.max(62, 94 - index * 8);
}

function makeExcerpt(content, page) {
  const cleanContent = String(content || 'Retrieved context will appear here after the first grounded response.')
    .replace(/\s+/g, ' ')
    .trim();
  const excerpt = cleanContent.length > 148 ? `${cleanContent.slice(0, 148)}...` : cleanContent;

  return excerpt;
}

createRoot(document.getElementById('root')).render(<App />);
