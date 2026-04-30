// ── EDI2 Frontend App Logic ──
const API = 'http://localhost:8000';
const USER_ID = 'default_user';

let allDocs = [];
let selectedDocIds = []; // empty = all docs
let compareSelectedIds = [];
let summarizeSelectedId = null;

// ── Init ──────────────────────────────────────────────────────────────────────
window.addEventListener('DOMContentLoaded', () => {
  loadDocuments();
  setupUploadZone();
  autoResizeTextarea();
  setInterval(loadDocuments, 30000); // poll every 30s
});

// ── Tab Switching ─────────────────────────────────────────────────────────────
function switchTab(name, btn) {
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.tab-content').forEach(t => { t.classList.add('hidden'); t.classList.remove('active'); });
  btn.classList.add('active');
  const el = document.getElementById(`tab-${name}`);
  el.classList.remove('hidden');
  el.classList.add('active');
}

// ── Upload Zone ───────────────────────────────────────────────────────────────
function setupUploadZone() {
  const zone = document.getElementById('upload-zone');
  const input = document.getElementById('file-input');

  zone.addEventListener('click', () => input.click());
  input.addEventListener('change', () => uploadFiles(input.files));

  zone.addEventListener('dragover', e => { e.preventDefault(); zone.classList.add('drag-over'); });
  zone.addEventListener('dragleave', () => zone.classList.remove('drag-over'));
  zone.addEventListener('drop', e => {
    e.preventDefault();
    zone.classList.remove('drag-over');
    uploadFiles(e.dataTransfer.files);
  });
}

async function uploadFiles(files) {
  if (!files || files.length === 0) return;
  const progress = document.getElementById('upload-progress');
  progress.classList.remove('hidden');

  for (const file of files) {
    const item = document.createElement('div');
    item.className = 'progress-item';
    item.innerHTML = `<span class="spinner">⏳</span> <span>${file.name}</span>`;
    progress.appendChild(item);

    try {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('user_id', USER_ID);

      const res = await fetch(`${API}/upload`, { method: 'POST', body: fd });
      if (!res.ok) throw new Error(await res.text());
      const data = await res.json();

      item.className = 'progress-item done';
      item.innerHTML = `✅ ${file.name} — ${data.pages} pages, ${data.chunks} chunks`;
      showToast(`✅ ${file.name} processed!`, 'success');
    } catch (e) {
      item.className = 'progress-item error';
      item.innerHTML = `❌ ${file.name} — ${e.message}`;
      showToast(`❌ Failed: ${file.name}`, 'error');
    }
  }

  await loadDocuments();
  setTimeout(() => {
    progress.innerHTML = '';
    progress.classList.add('hidden');
  }, 4000);
}

// ── Load Documents ────────────────────────────────────────────────────────────
async function loadDocuments() {
  try {
    const res = await fetch(`${API}/documents?user_id=${USER_ID}`);
    const data = await res.json();
    allDocs = data.documents || [];
    renderDocList();
    renderFilterChips();
    renderCompareDocList();
    renderSummarizeDocList();
    updateStats();
  } catch (e) {
    console.error('Failed to load documents:', e);
  }
}

function updateStats() {
  document.getElementById('stat-docs').textContent = `${allDocs.length} docs`;
}

function renderDocList() {
  const list = document.getElementById('doc-list');
  if (allDocs.length === 0) {
    list.innerHTML = '<div class="empty-state">No documents yet.<br/>Upload your first PDF above.</div>';
    return;
  }
  list.innerHTML = allDocs.map(d => `
    <div class="doc-item" id="doc-${d.document_id}" onclick="selectDocFilter('${d.document_id}')">
      <div class="doc-name" title="${d.name}">📄 ${d.name}</div>
      <div class="doc-meta">${d.file_type?.toUpperCase()} · ${d.page_count || '?'} pages</div>
      <span class="doc-badge">${d.file_type?.toUpperCase()}</span>
      <button class="doc-delete" onclick="deleteDoc(event,'${d.document_id}')">✕</button>
    </div>
  `).join('');
}

function renderFilterChips() {
  const chips = document.getElementById('filter-chips');
  chips.innerHTML = `<span class="chip chip-all ${selectedDocIds.length===0?'active':''}" onclick="toggleAllDocs(this)">All Documents</span>`;
  allDocs.forEach(d => {
    const active = selectedDocIds.includes(d.document_id) ? 'active' : '';
    chips.innerHTML += `<span class="chip ${active}" onclick="toggleDocChip(this,'${d.document_id}')">${d.name.substring(0,20)}${d.name.length>20?'…':''}</span>`;
  });
}

function renderCompareDocList() {
  const list = document.getElementById('compare-doc-list');
  if (allDocs.length === 0) {
    list.innerHTML = '<div class="empty-state">Upload documents first.</div>';
    return;
  }
  list.innerHTML = allDocs.map(d => {
    const sel = compareSelectedIds.includes(d.document_id) ? 'selected' : '';
    return `<div class="compare-doc-item ${sel}" onclick="toggleCompareDoc('${d.document_id}',this)">
      <span class="check">✓</span> 📄 ${d.name}
    </div>`;
  }).join('');
}

function renderSummarizeDocList() {
  const list = document.getElementById('summarize-doc-list');
  if (allDocs.length === 0) {
    list.innerHTML = '<div class="empty-state">Upload documents first.</div>';
    return;
  }
  list.innerHTML = allDocs.map(d => {
    const sel = summarizeSelectedId === d.document_id ? 'selected' : '';
    return `<div class="compare-doc-item ${sel}" onclick="selectSummarizeDoc('${d.document_id}',this)">
      <span class="check">✓</span> 📄 ${d.name}
    </div>`;
  }).join('');
}

// ── Document Selection ────────────────────────────────────────────────────────
function toggleAllDocs(el) {
  selectedDocIds = [];
  document.querySelectorAll('.filter-chips .chip').forEach(c => c.classList.remove('active'));
  el.classList.add('active');
}

function toggleDocChip(el, docId) {
  const idx = selectedDocIds.indexOf(docId);
  if (idx > -1) {
    selectedDocIds.splice(idx, 1);
    el.classList.remove('active');
  } else {
    selectedDocIds.push(docId);
    el.classList.add('active');
  }
  // Update "All Docs" chip
  const allChip = document.querySelector('.chip-all');
  if (selectedDocIds.length === 0) allChip.classList.add('active');
  else allChip.classList.remove('active');
}

function selectDocFilter(docId) {
  // Single-click on sidebar doc = filter to that doc
  selectedDocIds = [docId];
  renderFilterChips();
}

function toggleCompareDoc(docId, el) {
  const idx = compareSelectedIds.indexOf(docId);
  if (idx > -1) { compareSelectedIds.splice(idx, 1); el.classList.remove('selected'); }
  else { compareSelectedIds.push(docId); el.classList.add('selected'); }
}

function selectSummarizeDoc(docId, el) {
  summarizeSelectedId = docId;
  document.querySelectorAll('#summarize-doc-list .compare-doc-item').forEach(i => i.classList.remove('selected'));
  el.classList.add('selected');
}

async function deleteDoc(e, docId) {
  e.stopPropagation();
  if (!confirm('Delete this document and all its chunks?')) return;
  try {
    await fetch(`${API}/documents/${docId}?user_id=${USER_ID}`, { method: 'DELETE' });
    showToast('Document deleted.', 'success');
    selectedDocIds = selectedDocIds.filter(d => d !== docId);
    compareSelectedIds = compareSelectedIds.filter(d => d !== docId);
    if (summarizeSelectedId === docId) summarizeSelectedId = null;
    await loadDocuments();
  } catch (e) {
    showToast('Delete failed.', 'error');
  }
}

// ── Chat ──────────────────────────────────────────────────────────────────────
function handleKey(e) {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendQuestion(); }
}

function autoResizeTextarea() {
  const ta = document.getElementById('question-input');
  ta.addEventListener('input', () => {
    ta.style.height = 'auto';
    ta.style.height = Math.min(ta.scrollHeight, 200) + 'px';
  });
}

async function sendQuestion() {
  const input = document.getElementById('question-input');
  const q = input.value.trim();
  if (!q) return;

  appendMessage('user', q);
  input.value = '';
  input.style.height = 'auto';

  const thinkingId = appendThinking();
  const btn = document.getElementById('send-btn');
  btn.disabled = true;

  const activeType = document.querySelector('.type-chip.active')?.dataset?.type || null;

  try {
    const body = {
      question: q,
      user_id: USER_ID,
      doc_ids: selectedDocIds.length > 0 ? selectedDocIds : null,
      filter_type: activeType,
    };
    const res = await fetch(`${API}/ask`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    removeThinking(thinkingId);
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    appendAssistantMessage(data.answer, data.sources, data.confidence, data.images || [], data.response_type || 'text');
  } catch (e) {
    removeThinking(thinkingId);
    appendMessage('assistant', `❌ Error: ${e.message}`);
  } finally {
    btn.disabled = false;
  }
}

function appendMessage(role, text) {
  const msgs = document.getElementById('chat-messages');
  const div = document.createElement('div');
  div.className = `msg ${role}`;
  div.innerHTML = `
    <div class="msg-role">${role === 'user' ? 'You' : 'EDI2 Assistant'}</div>
    <div class="msg-bubble">${role === 'user' ? escHtml(text) : renderMarkdown(text)}</div>
  `;
  msgs.appendChild(div);
  msgs.scrollTop = msgs.scrollHeight;
}

function appendAssistantMessage(answer, sources, confidence, images, responseType) {
  const msgs = document.getElementById('chat-messages');
  const div = document.createElement('div');
  div.className = 'msg assistant';

  const srcHtml = (sources || [])
    .filter(s => !s.image_url)
    .slice(0, 6)
    .map(s => `
      <span class="source-tag" title="${escHtml(s.preview)}">
        ${s.chunk_type === 'table' ? '📊' : '📄'} ${escHtml((s.doc_name||'').substring(0,18))} · p.${s.page_number}
        <span class="src-score">${(s.score*100).toFixed(0)}%</span>
      </span>`).join('');

  // ── CONTROLLED: Only render images when response_type === 'image' ──
  let imgHtml = '';
  if (responseType === 'image' && images && images.length > 0) {
    imgHtml = images.map(img => `
      <div class="img-card" onclick="openImageModal('${API}${img.url}','${escHtml(img.caption)}')">
        <img src="${API}${img.url}" alt="${escHtml(img.caption)}" loading="lazy"
             onerror="this.parentElement.style.display='none'"/>
        <div class="img-caption">📸 ${img.figure_label ? escHtml(img.figure_label.replace(/_/g,' ')) + ' · ' : ''}${escHtml(img.caption).substring(0,40)} · p.${img.page_number}</div>
      </div>`).join('');
  }

  const confPct = Math.round((confidence || 0) * 100);
  const confColor = confPct > 70 ? 'var(--green)' : confPct > 40 ? 'var(--yellow)' : 'var(--red)';

  div.innerHTML = `
    <div class="msg-role">EDI2 Assistant</div>
    <div class="msg-bubble">${renderMarkdown(answer)}</div>
    ${imgHtml ? `<div class="img-gallery">${imgHtml}</div>` : ''}
    ${srcHtml ? `<div class="sources-row">${srcHtml}</div>` : ''}
    <div class="confidence-bar">
      <span class="conf-label">Confidence</span>
      <div class="conf-track"><div class="conf-fill" style="width:${confPct}%;background:${confColor}"></div></div>
      <span class="conf-label" style="color:${confColor}">${confPct}%</span>
    </div>`;
  msgs.appendChild(div);
  msgs.scrollTop = msgs.scrollHeight;
}

let thinkingCounter = 0;
function appendThinking() {
  const id = `thinking-${++thinkingCounter}`;
  const msgs = document.getElementById('chat-messages');
  const div = document.createElement('div');
  div.id = id;
  div.className = 'msg assistant';
  div.innerHTML = `
    <div class="msg-role">EDI2 Assistant</div>
    <div class="thinking">
      <div class="dot-pulse"><span></span><span></span><span></span></div>
      Searching knowledge library and generating answer…
    </div>
  `;
  msgs.appendChild(div);
  msgs.scrollTop = msgs.scrollHeight;
  return id;
}
function removeThinking(id) {
  document.getElementById(id)?.remove();
}

async function clearHistory() {
  await fetch(`${API}/history?user_id=${USER_ID}`, { method: 'DELETE' });
  document.getElementById('chat-messages').innerHTML = `
    <div class="welcome-msg">
      <div class="welcome-icon">🔬</div>
      <h2>Chat cleared</h2>
      <p>Ask a new research question to get started.</p>
    </div>`;
  showToast('Chat history cleared.', 'success');
}

// ── Compare ───────────────────────────────────────────────────────────────────
async function runCompare() {
  if (compareSelectedIds.length < 2) { showToast('Select at least 2 documents.', 'error'); return; }
  const q = document.getElementById('compare-question').value.trim();
  if (!q) { showToast('Enter a comparison question.', 'error'); return; }

  const btn = document.querySelector('#tab-compare .btn-primary');
  btn.disabled = true; btn.textContent = '⏳ Comparing…';
  const result = document.getElementById('compare-result');
  result.classList.add('hidden');

  try {
    const res = await fetch(`${API}/compare`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question: q, doc_ids: compareSelectedIds, user_id: USER_ID }),
    });
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    result.innerHTML = renderMarkdown(data.answer);
    result.classList.remove('hidden');
  } catch (e) {
    showToast(`Compare failed: ${e.message}`, 'error');
  } finally {
    btn.disabled = false; btn.textContent = '⚖️ Compare Documents';
  }
}

// ── Summarize ─────────────────────────────────────────────────────────────────
async function runSummarize() {
  if (!summarizeSelectedId) { showToast('Select a document first.', 'error'); return; }
  const btn = document.querySelector('#tab-summarize .btn-primary');
  btn.disabled = true; btn.textContent = '⏳ Summarizing…';
  const result = document.getElementById('summarize-result');
  result.classList.add('hidden');

  try {
    const res = await fetch(`${API}/summarize`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ doc_id: summarizeSelectedId, user_id: USER_ID }),
    });
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    result.innerHTML = `<strong style="color:var(--accent)">${data.doc_name}</strong><br/><br/>` + renderMarkdown(data.summary);
    result.classList.remove('hidden');
  } catch (e) {
    showToast(`Summary failed: ${e.message}`, 'error');
  } finally {
    btn.disabled = false; btn.textContent = '📄 Generate Summary';
  }
}

// ── Markdown Renderer (lightweight) ──────────────────────────────────────────
function renderMarkdown(md) {
  if (!md) return '';
  let html = escHtml(md);
  // Tables
  html = html.replace(/\|(.+)\|\n\|[-| :]+\|\n((?:\|.+\|\n?)+)/g, (_, header, rows) => {
    const ths = header.split('|').filter(c => c.trim()).map(c => `<th>${c.trim()}</th>`).join('');
    const trs = rows.trim().split('\n').map(r =>
      '<tr>' + r.split('|').filter(c => c.trim()).map(c => `<td>${c.trim()}</td>`).join('') + '</tr>'
    ).join('');
    return `<table><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table>`;
  });
  // Headings
  html = html.replace(/^### (.+)$/gm, '<h3>$1</h3>');
  html = html.replace(/^## (.+)$/gm, '<h2>$1</h2>');
  html = html.replace(/^# (.+)$/gm, '<h1>$1</h1>');
  // Bold / italic
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  html = html.replace(/\*(.+?)\*/g, '<em>$1</em>');
  // Code block
  html = html.replace(/```([\s\S]+?)```/g, '<pre><code>$1</code></pre>');
  // Inline code
  html = html.replace(/`(.+?)`/g, '<code>$1</code>');
  // Lists
  html = html.replace(/^[-*] (.+)$/gm, '<li>$1</li>');
  html = html.replace(/(<li>.*<\/li>)/s, '<ul>$1</ul>');
  html = html.replace(/^\d+\. (.+)$/gm, '<li>$1</li>');
  // Line breaks
  html = html.replace(/\n\n/g, '</p><p>');
  html = html.replace(/\n/g, '<br/>');
  return `<p>${html}</p>`;
}

function escHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

// ── Toast ─────────────────────────────────────────────────────────────────────
function showToast(msg, type = '') {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.className = `toast ${type}`;
  setTimeout(() => t.classList.add('hidden'), 3500);
}

// ── Type Filter Chips ─────────────────────────────────────────────────────────
function toggleTypeChip(el) {
  const wasActive = el.classList.contains('active');
  document.querySelectorAll('.type-chip').forEach(c => c.classList.remove('active'));
  if (!wasActive) el.classList.add('active');
}

// ── Image Modal ───────────────────────────────────────────────────────────────
function openImageModal(url, caption) {
  let modal = document.getElementById('img-modal');
  if (!modal) {
    modal = document.createElement('div');
    modal.id = 'img-modal';
    modal.style.cssText = [
      'position:fixed', 'inset:0', 'z-index:9999',
      'background:rgba(0,0,0,0.85)', 'display:flex',
      'flex-direction:column', 'align-items:center', 'justify-content:center',
      'cursor:zoom-out', 'padding:20px'
    ].join(';');
    modal.onclick = () => modal.remove();
    document.body.appendChild(modal);
  }
  modal.innerHTML = `
    <img src="${url}" style="max-width:90vw;max-height:80vh;border-radius:8px;box-shadow:0 0 40px rgba(0,0,0,0.8)"/>
    <p style="color:#e2e8f0;margin-top:12px;font-size:14px;text-align:center">${escHtml(caption)}</p>
    <p style="color:#64748b;margin-top:4px;font-size:11px">Click anywhere to close</p>`;
}
