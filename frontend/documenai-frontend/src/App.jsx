import { useState, useRef, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Document, Page, pdfjs } from 'react-pdf';
import 'react-pdf/dist/Page/AnnotationLayer.css';
import 'react-pdf/dist/Page/TextLayer.css';
import { 
  LiveKitRoom, 
  RoomAudioRenderer, 
  BarVisualizer,
  useTracks,
} from '@livekit/components-react';
import { Track } from 'livekit-client';
import '@livekit/components-styles';
import { askQuestion, compareDocuments, uploadFile, getDocuments, deleteDocument, getVoiceToken, transcribeAudio, getMemory, clearMemory } from './api';
import './App.css';

pdfjs.GlobalWorkerOptions.workerSrc = `//unpkg.com/pdfjs-dist@${pdfjs.version}/build/pdf.worker.min.mjs`;

function LoadingDots() {
  return (
    <div className="loading-dots">
      <span /><span /><span />
    </div>
  );
}

function SourcesList({ sources, onSourceClick }) {
  if (!sources || sources.length === 0) return null;
  return (
    <div className="sources-section">
      <div className="sources-header">SOURCES</div>
      <div className="sources-container">
        {sources.map((s, i) => (
          <div key={i} className="source-chip" onClick={() => onSourceClick(s.page_number, s.document_id)} title={s.text}>
            <div className="source-chip__name">{s.document_name}</div>
            <div className="source-chip__page">Page {s.page_number}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

function Message({ msg, onCitationClick, onReply }) {
  const isAI = msg.role === 'ai';
  return (
    <div className={`message ${isAI ? 'message--ai' : 'message--user'}`}>
      <div className="message__avatar">{isAI ? '🧠' : '👤'}</div>
      <div className="message__bubble">
        {msg.loading ? <LoadingDots /> : (
          <div className="message__text">
            <ReactMarkdown
              children={(msg.content || '').replace(/<br\s*\/?>/gi, '\n')}
              remarkPlugins={[remarkGfm]}
              components={{
                a: ({node, href, children: linkChildren, ...props}) => {
                  if (href && href.startsWith('#page-')) {
                    const parts = href.split('-');
                    const pageNum = parseInt(parts[1]);
                    const docId = parts.slice(2).join('-');
                    return (
                      <span
                        className="citation-link"
                        onClick={() => onCitationClick && onCitationClick(pageNum, docId)}
                        title={docId ? `Document: ${docId}` : 'View Page'}
                      >
                        [Page {pageNum}]
                      </span>
                    );
                  }
                  return <a href={href} {...props}>{linkChildren}</a>;
                }
              }}
            />
          </div>
        )}
        {isAI && msg.sources && msg.sources.length > 0 && (
          <SourcesList sources={msg.sources} onSourceClick={onCitationClick} />
        )}
        {msg.confidence && (
          <div className="message__confidence">
            <span className="conf-badge">Confidence: {(msg.confidence * 100).toFixed(0)}%</span>
          </div>
        )}
        {!msg.loading && onReply && (
          <button className="msg-reply-btn" onClick={() => onReply(msg)} title="Reply to this message">
            ↩ Reply
          </button>
        )}
      </div>
    </div>
  );
}

function VoiceStage() {
  const tracks = useTracks([Track.Source.Microphone, Track.Source.ScreenShare], { onlySubscribed: true });
  return (
    <div className="voice-stage">
      <div className="voice-stage__status">
        <div className="pulse-dot" />
        <span>DocuMentor AI is listening...</span>
      </div>
      <BarVisualizer barCount={7} options={{ color: '#00D1FF' }} style={{ height: '80px', width: '200px' }} />
      <RoomAudioRenderer />
    </div>
  );
}

export default function App() {
  const navigate = useNavigate();
  const [messages, setMessages] = useState([
    { role: 'ai', content: 'Welcome to **DocuMentor Cognitive AI** 🚀\n\nUpload a PDF or image document using the sidebar, then ask me anything about it. I use hybrid search, OCR, and multi-step reasoning to give you precise, cited answers.' }
  ]);
  const [input, setInput] = useState('');
  const [documents, setDocuments] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [thinking, setThinking] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [uploadProgress, setUploadProgress] = useState('');
  const [previewUrl, setPreviewUrl] = useState(null);
  const [previewFileType, setPreviewFileType] = useState('pdf');
  const [previewPage, setPreviewPage] = useState(1);
  const [numPages, setNumPages] = useState(null);
  const [voiceActive, setVoiceActive] = useState(false);
  const [voiceData, setVoiceData] = useState(null); // { token, url }
  const [dictationActive, setDictationActive] = useState(false);
  const [dictationStatus, setDictationStatus] = useState('');
  const [queryMode, setQueryMode] = useState('ask');
  const [memoryOpen, setMemoryOpen] = useState(false);
  const [memoryData, setMemoryData] = useState({ history: [], facts: [] });
  const [memoryLoading, setMemoryLoading] = useState(false);
  const pageRefs = useRef({});
  const mediaStreamRef = useRef(null);
  const mediaRecorderRef = useRef(null);
  const recordedChunksRef = useRef([]);

  async function handleToggleVoice() {
    if (voiceActive) {
      setVoiceActive(false);
      setVoiceData(null);
      return;
    }

    try {
      const data = await getVoiceToken();
      setVoiceData(data);
      setVoiceActive(true);
    } catch (err) {
      alert(`Voice connection failed: ${err.message}`);
    }
  }

  function handleLogout() {
    if (dictationActive) {
      clearDictationResources();
    }

    setVoiceActive(false);
    setVoiceData(null);
    setMemoryOpen(false);
    setPreviewUrl(null);
    setSelectedDocs([]);
    localStorage.removeItem('auth_token');
    localStorage.removeItem('refresh_token');
    localStorage.removeItem('user');
    sessionStorage.clear();
    navigate('/');
  }

  function clearDictationResources() {
    if (mediaRecorderRef.current) {
      mediaRecorderRef.current.ondataavailable = null;
      mediaRecorderRef.current.onstop = null;
      mediaRecorderRef.current.onerror = null;
      mediaRecorderRef.current = null;
    }

    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((track) => track.stop());
      mediaStreamRef.current = null;
    }

    recordedChunksRef.current = [];
    setDictationActive(false);
  }

  function stopDictation() {
    const recorder = mediaRecorderRef.current;
    if (!recorder) {
      clearDictationResources();
      return;
    }

    setDictationStatus('Uploading audio...');
    recorder.stop();
  }

  async function startDictation() {
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      alert('Microphone recording is not supported in this browser. Try Chrome or Edge.');
      return;
    }

    clearDictationResources();

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      mediaStreamRef.current = stream;

      const preferredMimeTypes = [
        'audio/webm;codecs=opus',
        'audio/webm',
        'audio/ogg;codecs=opus',
        'audio/ogg',
      ];
      const mimeType = preferredMimeTypes.find((type) => MediaRecorder.isTypeSupported(type)) || '';
      const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
      mediaRecorderRef.current = recorder;
      recordedChunksRef.current = [];

      setDictationActive(true);
      setDictationStatus('Listening... click again to stop and transcribe');

      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) {
          recordedChunksRef.current.push(event.data);
        }
      };

      recorder.onerror = () => {
        setDictationStatus('Recording failed');
        clearDictationResources();
      };

      recorder.onstop = async () => {
        const audioBlob = new Blob(recordedChunksRef.current, {
          type: recorder.mimeType || 'audio/webm',
        });

        clearDictationResources();

        if (!audioBlob.size) {
          setDictationStatus('No speech detected');
          return;
        }

        try {
          setDictationStatus('Transcribing...');
          const result = await transcribeAudio(audioBlob);
          const transcript = (result.text || '').trim();

          if (!transcript) {
            setDictationStatus(`No transcript returned${result.language ? ` (${result.language})` : ''}`);
            return;
          }

          setInput((current) => {
            const currentText = current.trim();
            return [currentText, transcript].filter(Boolean).join(currentText ? ' ' : '');
          });
          setDictationStatus(result.language ? `Transcribed ${result.language}` : 'Transcribed');
        } catch (err) {
          setDictationStatus(`Transcription failed: ${err.message}`);
        }
      };

      recorder.start();
    } catch (err) {
      clearDictationResources();
      setDictationStatus(`Microphone access failed: ${err.message}`);
    }
  }

  async function toggleDictation() {
    if (dictationActive) {
      stopDictation();
      return;
    }

    await startDictation();
  }

  function onDocumentLoadSuccess({ numPages }) {
    setNumPages(numPages);
  }

  useEffect(() => {
    loadDocuments();
  }, []);

  const [replyTo, setReplyTo] = useState(null); // { index, content }
  const [chatAttach, setChatAttach] = useState(null); // { file, previewUrl }
  const fileRef = useRef();
  const chatAttachRef = useRef();
  const bottomRef = useRef();
  const textareaRef = useRef();

  const [selectedDocs, setSelectedDocs] = useState([]);

  useEffect(() => {
    if (previewPage && pageRefs.current[previewPage]) {
      pageRefs.current[previewPage].scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }, [previewPage, numPages]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  useEffect(() => {
    return () => {
      clearDictationResources();
    };
  }, []);

  async function loadMemoryPanel() {
    setMemoryLoading(true);
    try {
      const mem = await getMemory();
      setMemoryData(mem || { history: [], facts: [] });
    } catch (err) {
      setMemoryData({ history: [], facts: [] });
      setMessages(prev => [...prev, { role: 'ai', content: `❌ Failed to load memory: ${err.message}` }]);
    } finally {
      setMemoryLoading(false);
    }
  }

  async function handleClearMemory() {
    if (!confirm('Clear all research memory for this user?')) return;
    const ok = await clearMemory();
    if (ok) {
      setMemoryData({ history: [], facts: [] });
      setMessages(prev => [...prev, { role: 'ai', content: '🧹 Research memory cleared.' }]);
    } else {
      setMessages(prev => [...prev, { role: 'ai', content: '❌ Could not clear memory.' }]);
    }
  }

  async function loadDocuments() {
    try {
      const docs = await getDocuments();
      setDocuments(Array.isArray(docs) ? docs : []);
    } catch { setDocuments([]); }
  }

  function handleToggleDoc(docId) {
    setSelectedDocs(prev => 
      prev.includes(docId) 
        ? prev.filter(id => id !== docId) 
        : [...prev, docId]
    );
  }

  async function handleUpload(e) {
    const file = e.target.files[0];
    if (!file) return;
    setUploading(true);
    setUploadProgress(`Uploading ${file.name}...`);
    try {
      const res = await uploadFile(file);
      setUploadProgress('Processing & indexing...');
      await loadDocuments();
      if (res.doc_id) {
         setSelectedDocs(prev => [...prev, res.doc_id]);
      }
      setUploadProgress('');
      setMessages(prev => [...prev, {
        role: 'ai',
        content: `✅ **${file.name}** has been uploaded and indexed! You can now ask questions about it.`
      }]);
    } catch (err) {
      setUploadProgress('');
      setMessages(prev => [...prev, { role: 'ai', content: `❌ Upload failed: ${err.message}` }]);
    } finally {
      setUploading(false);
      fileRef.current.value = '';
    }
  }

  async function handleDelete(docId, name) {
    const docName = name || docId;
    if (!confirm(`Delete "${docName}"?\n\nThis will permanently remove the document and all its indexed data.`)) return;
    setSelectedDocs(prev => prev.filter(id => id !== docId));
    try {
      const ok = await deleteDocument(docId);
      if (ok) {
        await loadDocuments();
        setMessages(prev => [...prev, { role: 'ai', content: `🗑️ **${docName}** has been permanently deleted from the system.` }]);
      } else {
        setMessages(prev => [...prev, { role: 'ai', content: `❌ Delete failed for **${docName}**. Please try again.` }]);
        await loadDocuments(); // Reload anyway to stay in sync
      }
    } catch (err) {
      setMessages(prev => [...prev, { role: 'ai', content: `❌ Delete error: ${err.message}` }]);
      await loadDocuments();
    }
  }

  async function handleSend() {
    const q = input.trim();
    if (!q || thinking) return;
    const currentReply = replyTo;
    const currentAttach = chatAttach;
    setInput('');
    setReplyTo(null);
    setChatAttach(null);
    setMessages(prev => [...prev, { role: 'user', content: q, replyTo: currentReply }, { role: 'ai', loading: true }]);
    setThinking(true);
    try {
      let scopedDocs = [...selectedDocs];
      // If there's an inline attachment, upload it first then scope to it
      if (currentAttach) {
        setMessages(prev => {
          const u = [...prev];
          u[u.length - 1] = { role: 'ai', loading: true, content: `📎 Uploading **${currentAttach.file.name}** and reading...` };
          return u;
        });
        const res = await uploadFile(currentAttach.file);
        await loadDocuments();
        if (res.doc_id) scopedDocs = [res.doc_id];
      }
      let res;
      if (queryMode === 'compare') {
        if (scopedDocs.length < 2) {
          throw new Error('Select at least 2 documents for compare mode.');
        }
        res = await compareDocuments(q, scopedDocs);
      } else {
        res = await askQuestion(q, scopedDocs, currentReply?.content);
      }
      setMessages(prev => {
        const updated = [...prev];
        updated[updated.length - 1] = { 
          role: 'ai', 
          content: res.answer, 
          confidence: res.confidence, 
          sources: res.sources 
        };
        return updated;
      });
    } catch (err) {
      setMessages(prev => {
        const updated = [...prev];
        updated[updated.length - 1] = { role: 'ai', content: `❌ Error: ${err.message}` };
        return updated;
      });
    } finally {
      setThinking(false);
    }
  }

  function handleDownload() {
    if (!previewUrl) return;
    const link = document.createElement('a');
    link.href = previewUrl;
    link.download = previewUrl.split('/').pop();
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  }

  function openPreview(pageNum, docId = null) {
    if (documents.length > 0) {
      const targetDocId = docId || (selectedDocs.length > 0 ? selectedDocs[0] : (documents[0].document_id || documents[0].id));
      const targetDoc = documents.find(d => (d.document_id || d.id) === targetDocId);
      if (targetDoc) {
        const fullTitle = targetDoc.name || targetDoc.filename || '';
        const filename = encodeURIComponent(fullTitle);
        const fileExt = fullTitle.split('.').pop().toLowerCase();
        const isImage = ['png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp', 'tiff'].includes(fileExt);
        setPreviewFileType(isImage ? 'image' : 'pdf');
        setPreviewUrl(`/data/uploads/${filename}`);
        setPreviewPage(pageNum ? parseInt(pageNum, 10) : 1);
      }
    }
  }

  function handleKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  }

  return (
    <div className="layout">
      {/* Sidebar */}
      <aside className={`sidebar ${sidebarOpen ? 'sidebar--open' : 'sidebar--closed'}`}>
        <div className="sidebar__header">
          <div className="logo">
            <span className="logo__icon">⚡</span>
            <span className="logo__text">DocuMentor AI</span>
          </div>
          <button className="sidebar-toggle" onClick={() => setSidebarOpen(false)} title="Close sidebar">✕</button>
        </div>

        <div className="sidebar__upload">
          <input ref={fileRef} type="file" accept=".pdf,.png,.jpg,.jpeg" onChange={handleUpload} style={{ display: 'none' }} id="file-upload" />
          <label htmlFor="file-upload" className={`btn-upload ${uploading ? 'btn-upload--loading' : ''}`}>
            {uploading ? '⏳ Processing...' : '+ Upload Document'}
          </label>
          {uploadProgress && <p className="upload-progress">{uploadProgress}</p>}
        </div>

        <div className="sidebar__section-title">Documents ({documents.length})</div>
        <div className="sidebar__docs">
          {documents.length === 0 ? (
            <p className="sidebar__empty">No documents yet.<br />Upload a PDF to get started.</p>
          ) : documents.map(doc => {
            const docId = doc.document_id || doc.id;
            const isSelected = selectedDocs.includes(docId);
            return (
              <div key={docId} className={`doc-item ${isSelected ? 'doc-item--selected' : ''}`}>
                <input 
                  type="checkbox" 
                  className="doc-item__checkbox"
                  checked={isSelected}
                  onChange={() => handleToggleDoc(docId)}
                  title="Select for chatting"
                />
                <div className="doc-item__icon" onClick={() => handleToggleDoc(docId)} style={{cursor:'pointer'}}>📄</div>
                <div className="doc-item__info" onClick={() => handleToggleDoc(docId)} style={{cursor:'pointer'}}>
                  <span className="doc-item__name">{doc.name || doc.filename}</span>
                  <span className="doc-item__meta">{doc.file_type || 'PDF'} · {doc.page_count || '?'} pages</span>
                </div>
                <button className="doc-item__delete" onClick={(e) => { e.stopPropagation(); handleDelete(docId, doc.name); }} title="Delete">🗑</button>
              </div>
            );
          })}
        </div>

        <div className="sidebar__footer">
          <div className="status-dot" />
          <span>Cognitive AI Engine Active</span>
        </div>
      </aside>

      {/* Main */}
      <main className="main">
        {/* Top Bar */}
        <header className="topbar">
          {!sidebarOpen && (
            <button className="sidebar-toggle-open" onClick={() => setSidebarOpen(true)}>☰</button>
          )}
          <div className="topbar__title" style={{display:'flex', flexDirection:'column'}}>
            <div style={{display:'flex', alignItems:'center', gap:'8px'}}>
              <span>Cognitive Document Intelligence</span>
              <span className="topbar__badge"> AI Master</span>
            </div>
            {selectedDocs.length > 0 && (
              <span style={{fontSize:'11px', color:'var(--primary)', marginTop:'4px'}}>
                Currently chatting with {selectedDocs.length} selected document{selectedDocs.length > 1 ? 's' : ''}
              </span>
            )}
          </div>
          <div className="topbar__pills">
            <button
              className={`pill ${queryMode === 'ask' ? 'pill--mode-active' : 'pill--mode'}`}
              onClick={() => setQueryMode('ask')}
              title="Standard grounded Q&A"
            >
              Ask Mode
            </button>
            <button
              className={`pill ${queryMode === 'compare' ? 'pill--mode-active' : 'pill--mode'}`}
              onClick={() => setQueryMode('compare')}
              title="Cross-document comparison mode"
            >
              Compare Mode
            </button>
            <button
              className="pill pill--memory"
              onClick={async () => {
                const next = !memoryOpen;
                setMemoryOpen(next);
                if (next) await loadMemoryPanel();
              }}
              title="Open research memory"
            >
              Memory
            </button>
            <button 
              className={`pill pill--voice ${voiceActive ? 'pill--voice-active' : ''}`} 
              onClick={handleToggleVoice}
              title={voiceActive ? 'Disconnect voice' : 'Start voice interaction'}
            >
              {voiceActive ? '⏹ Stop Voice' : '🎙 Speak to Doc'}
            </button>
            <span className="pill pill--green">Hybrid Search ✓</span>
            <span className="pill pill--blue">OCR ✓</span>
            <span className="pill pill--purple">LLM Reasoning ✓</span>
            <button
              className="pill pill--mode"
              onClick={handleLogout}
              title="Log out and return to the landing page"
            >
              Logout
            </button>
          </div>
        </header>

        {voiceActive && voiceData && (
          <div className="voice-overlay">
            <LiveKitRoom
              video={false}
              audio={true}
              token={voiceData.token}
              serverUrl={voiceData.url}
              data-lk-theme="default"
              onDisconnected={() => setVoiceActive(false)}
            >
              <VoiceStage />
            </LiveKitRoom>
          </div>
        )}

        <div className="main-content">

          <div className="chat-container">
            {/* Chat Area */}
            <div className="chat-area">
              {messages.map((msg, i) => (
                <Message key={i} msg={msg} onCitationClick={openPreview} onReply={(m) => { setReplyTo(m); textareaRef.current?.focus(); }} />
              ))}
              <div ref={bottomRef} />
            </div>

            {/* Input Bar */}
            <div className="input-bar">
              {replyTo && (
                <div className="reply-banner">
                  <span className="reply-banner__icon">↩</span>
                  <div className="reply-banner__text">
                    <span className="reply-banner__label">Replying to</span>
                    <span className="reply-banner__preview">{replyTo.content.slice(0, 80)}{replyTo.content.length > 80 ? '…' : ''}</span>
                  </div>
                  <button className="reply-banner__close" onClick={() => setReplyTo(null)}>✕</button>
                </div>
              )}
              {/* Attachment thumbnail */}
              {chatAttach && (
                <div className="attach-preview">
                  <div className="attach-preview__chip">
                    <span>{chatAttach.file.type.startsWith('image/') ? '🖼️' : '📄'}</span>
                    <span className="attach-preview__name">{chatAttach.file.name}</span>
                    <button className="attach-preview__remove" onClick={() => setChatAttach(null)}>✕</button>
                  </div>
                  {chatAttach.file.type.startsWith('image/') && (
                    <img src={chatAttach.previewUrl} alt="attachment" className="attach-preview__img" />
                  )}
                </div>
              )}
              {/* Hidden file input for inline attach */}
              <input
                ref={chatAttachRef}
                type="file"
                accept=".pdf,.png,.jpg,.jpeg"
                style={{ display: 'none' }}
                onChange={(e) => {
                  const f = e.target.files[0];
                  if (f) {
                    setChatAttach({ file: f, previewUrl: URL.createObjectURL(f) });
                  }
                  e.target.value = '';
                }}
              />
              <div className="input-bar__inner">
                <label
                  className="input-bar__attach"
                  title="Attach image or PDF"
                  onClick={() => chatAttachRef.current?.click()}
                >
                  📎
                </label>
                <button
                  type="button"
                  className={`input-bar__voice ${dictationActive ? 'input-bar__voice--active' : ''}`}
                  title={dictationActive ? 'Stop recording' : 'Speak to Doc (Multilingual)'}
                  onClick={toggleDictation}
                >
                  {dictationActive ? (
                    <span className="voice-btn-content">
                      <span className="stop-icon">⏹</span>
                      <span className="pulse-text">Stop</span>
                    </span>
                  ) : (
                    <span className="voice-btn-content">
                      <span className="mic-icon">🎙️</span>
                      <span className="mic-text">Speak</span>
                    </span>
                  )}
                </button>
                <textarea
                  ref={textareaRef}
                  className="input-bar__textarea"
                  rows={1}
                  placeholder="Ask anything about your documents or tap the mic to dictate..."
                  value={input}
                  onChange={e => setInput(e.target.value)}
                  onKeyDown={handleKeyDown}
                />
                <button
                  className={`input-bar__send ${(thinking || !input.trim()) ? 'input-bar__send--disabled' : ''}`}
                  onClick={handleSend}
                  disabled={thinking || !input.trim()}
                >
                  {thinking ? '⏳' : chatAttach ? '⬆' : '↑'}
                </button>
              </div>
              <p className="input-bar__hint">Press Enter to send · Shift+Enter for new line · Mic auto-transcribes multiple languages</p>
              {dictationStatus && <p className="input-bar__status">{dictationStatus}</p>}
            </div>
          </div>

          {memoryOpen && (
            <aside className="memory-pane">
              <div className="memory-pane__header">
                <span>Research Memory</span>
                <div className="memory-pane__actions">
                  <button onClick={loadMemoryPanel} className="memory-pane__btn">↻ Refresh</button>
                  <button onClick={handleClearMemory} className="memory-pane__btn memory-pane__btn--danger">Clear</button>
                  <button onClick={() => setMemoryOpen(false)} className="memory-pane__btn">✕</button>
                </div>
              </div>
              <div className="memory-pane__body">
                {memoryLoading ? (
                  <p className="memory-pane__empty">Loading memory...</p>
                ) : (
                  <>
                    <div className="memory-pane__section">
                      <h4>Facts ({memoryData?.facts?.length || 0})</h4>
                      {(memoryData?.facts || []).length === 0 ? (
                        <p className="memory-pane__empty">No facts stored yet.</p>
                      ) : (memoryData.facts || []).slice().reverse().map((f, i) => (
                        <div key={i} className="memory-fact">
                          <div className="memory-fact__text">{f.fact}</div>
                          <div className="memory-fact__meta">{(f.source_docs || []).join(', ') || 'Unknown source'}</div>
                        </div>
                      ))}
                    </div>
                    <div className="memory-pane__section">
                      <h4>History ({memoryData?.history?.length || 0})</h4>
                      {(memoryData?.history || []).length === 0 ? (
                        <p className="memory-pane__empty">No conversation history yet.</p>
                      ) : (memoryData.history || []).slice().reverse().map((h, i) => (
                        <div key={i} className="memory-history">
                          <span className={`memory-role memory-role--${h.role}`}>{h.role}</span>
                          <span>{h.content}</span>
                        </div>
                      ))}
                    </div>
                  </>
                )}
              </div>
            </aside>
          )}

          {/* Preview Pane - Side by Side layout */}
          {previewUrl && (
            <div className="preview-pane">
              <div className="preview-pane__header">
                <div className="preview-pane__title">
                  <span className="icon">{previewFileType === 'image' ? '🖼️' : '📄'}</span>
                  <span>Document Insight {previewFileType === 'image' ? '' : `— Page ${previewPage}`}</span>
                </div>
                <div className="preview-pane__actions">
                  <button className="preview-pane__btn preview-pane__download" onClick={handleDownload} title="Download original file">
                    📥 Download
                  </button>
                  <button className="preview-pane__btn preview-pane__close" onClick={() => setPreviewUrl(null)}>✕ Close</button>
                </div>
              </div>
              <div className="preview-pane__content">
                {previewFileType === 'image' ? (
                  <div className="preview-pane__image-frame">
                    <img src={previewUrl} alt="Document preview" />
                  </div>
                ) : (
                  <Document
                    file={previewUrl}
                    onLoadSuccess={onDocumentLoadSuccess}
                    loading={<div className="pdf-loading"><span>💫</span> Preparing multi-page view...</div>}
                    error={<div className="pdf-error">❌ Connection to source lost.</div>}
                  >
                    {Array.from(new Array(numPages), (el, index) => (
                      <div
                        key={`page_${index + 1}`}
                        ref={el => pageRefs.current[index + 1] = el}
                        className={`pdf-page-wrapper ${previewPage === index + 1 ? 'pdf-page-wrapper--active' : ''}`}
                      >
                        <Page
                          pageNumber={index + 1}
                          width={450}
                          renderTextLayer={true}
                          renderAnnotationLayer={true}
                          className="pdf-page-render"
                        />
                        <div className="pdf-page-number">Page {index + 1}</div>
                      </div>
                    ))}
                  </Document>
                )}
              </div>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
