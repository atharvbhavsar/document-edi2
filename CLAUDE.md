# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

DocuMentor-AI is a document question-answering application using Retrieval Augmented Generation (RAG). It combines a Python backend (FastAPI) with multiple frontend options.

## Architecture

The RAG pipeline has three main phases:

**Ingestion Pipeline** (`ingestion/`):
- Parsing via LlamaParse (`ingestion/parsers/llamaparse.py`)
- Text splitting with multiple strategies: naive, recursive, markdown, AI21 (`ingestion/splitters/`)
- Chunking creates ChildChunk and ParentChunk objects via doubly-linked list (`ingestion/chunking/Chunk.py`, `Chunker.py`)
- Storage abstraction supports Weaviate, Supabase, and file-based (`ingestion/storage/`)

**Query Pipeline** (`query_translation/`, `retrieval/`):
- MultiQueryTranslator expands user queries into multiple variants
- Retrieval strategies: basic, sentence window, auto-merge (`retrieval/`)
- Reciprocal Rank Fusion combines results from multiple queries

**Generation** (`generation/`):
- Supports Groq, OpenAI, Claude, Perplexity chat interfaces
- AnswerRefiner post-processes LLM output (`intelligence/answer_refiner.py`)

## Commands

### Backend
```bash
cd DocuMentor-AI
pip install -r requirements.txt
uvicorn app:app --reload --port 8000   # Run API server
```

### Frontends
```bash
# doc-chat (Vuetify/Vue) - legacy frontend
cd frontend/doc-chat
yarn dev

# documenai-frontend (React/Vite) - active frontend
cd frontend/documenai-frontend
npm install
npm run dev
npm run build
npm run lint
```

### Docker
```bash
cd DocuMentor-AI
docker-compose up --build
```

## Environment Variables

Configure `.env` in `DocuMentor-AI/`:
- `USAGE_KEY` - API authentication key
- `DELETE_INDEX_KEY` - Delete operations key
- `LLAMAPARSE_API_KEY` - LlamaParse API key
- `GROQ_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` - LLM provider keys
- `SUPABASE_*` - Supabase configuration (if using SupabaseStorage)
- `WEAVIATE_*` - Weaviate configuration (if using Weaviate storage)

## API Endpoints

- `POST /upload-file` - Upload PDF/image, returns `doc_id`
- `GET /documents` - List user's documents
- `DELETE /documents/{doc_id}` - Delete a document
- `POST /question` - Ask a question (body: `{question, selected_doc_ids?, reply_to_message_id?, reply_context?}`)

## Key Files

- `DocumentController.py` - Main orchestrator for the full RAG pipeline
- `app.py` - FastAPI application entry point
- `constants.py` - Index names and configuration constants
- `intelligence/query_analyzer.py` - Analyzes query intent before retrieval
