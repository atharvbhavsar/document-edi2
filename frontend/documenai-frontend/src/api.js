// API calls go through Vite proxy to http://127.0.0.1:8000
const USAGE_KEY = 'mysecretkey123';
const DELETE_KEY = 'mysecretdeletekey123';

export async function askQuestion(question, selectedDocIds = [], replyContext = null) {
  const payload = { question };
  if (selectedDocIds && selectedDocIds.length > 0) {
    payload.selected_doc_ids = selectedDocIds;
  }
  if (replyContext) {
    payload.reply_context = replyContext;
  }

  const res = await fetch(`/question?key=${USAGE_KEY}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('Query failed');
  const data = await res.json();
  return data;
}

export async function compareDocuments(question, selectedDocIds = []) {
  const payload = { question, selected_doc_ids: selectedDocIds };
  const res = await fetch(`/compare-documents?key=${USAGE_KEY}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('Comparison failed');
  return await res.json();
}

export async function uploadFile(file) {
  const formData = new FormData();
  formData.append('file', file);
  const res = await fetch(`/upload-file?key=${USAGE_KEY}`, {
    method: 'POST',
    body: formData,
  });
  if (!res.ok) throw new Error('Upload failed');
  return await res.json();
}

export async function getDocuments() {
  const res = await fetch(`/documents?key=${USAGE_KEY}`);
  if (!res.ok) throw new Error('Failed to load documents');
  return await res.json();
}

export async function deleteDocument(docId) {
  const res = await fetch(`/documents/${docId}?key=${DELETE_KEY}`, {
    method: 'DELETE',
  });
  return res.ok;
}

export async function getVoiceToken() {
  const res = await fetch('/voice/token');
  if (!res.ok) throw new Error('Failed to get voice token');
  return await res.json();
}

export async function getMemory() {
  const res = await fetch(`/memory?key=${USAGE_KEY}`);
  if (!res.ok) throw new Error('Failed to load memory');
  return await res.json();
}

export async function clearMemory() {
  const res = await fetch(`/memory?key=${DELETE_KEY}`, {
    method: 'DELETE',
  });
  return res.ok;
}

export async function transcribeAudio(blob) {
  const formData = new FormData();
  const file = blob instanceof File
    ? blob
    : new File([blob], 'speech.webm', { type: blob.type || 'audio/webm' });
  formData.append('file', file);

  const res = await fetch(`/speech-to-text?key=${USAGE_KEY}`, {
    method: 'POST',
    body: formData,
  });

  if (!res.ok) {
    let detail = 'Failed to transcribe audio';
    try {
      const errorPayload = await res.json();
      detail = errorPayload.detail || detail;
    } catch {
      // Keep default message.
    }
    throw new Error(detail);
  }

  return await res.json();
}

