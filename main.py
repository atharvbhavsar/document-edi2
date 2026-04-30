"""
main.py  (v2 — Multimodal Document Intelligence)
-------------------------------------------------
FastAPI backend for EDI2 R&D Assistant.
100% FREE stack:
  - PyMuPDF + pdfplumber + pytesseract  → Multimodal OCR
  - sentence-transformers               → Local Embeddings
  - ChromaDB                            → Vector Database
  - Cohere command-r-plus               → LLM (free trial key)
"""

import logging
import os
import uuid
from pathlib import Path
from typing import List, Optional

from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, UploadFile, HTTPException, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel
import uvicorn

# Our modules
from ingestion.ocr_parser import parse_pdf, parse_image_file
from ingestion.chunker import chunk_pages
from ingestion.embedder import Embedder
from ingestion.image_embedder import ImageEmbedder
from ingestion.chroma_store import ChromaStore
from generation.cohere_llm import CohereLLM
from generation.vision_analyzer import analyze_image, is_vision_available

# ─── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s"
)
logger = logging.getLogger(__name__)

# ─── Directories ──────────────────────────────────────────────────────────────
UPLOAD_DIR       = os.getenv("UPLOAD_DIR", "./data/uploads")
PAGE_IMAGE_DIR   = os.getenv("PAGE_IMAGE_DIR", "./data/page_images")
EMBED_IMAGE_DIR  = os.getenv("EMBED_IMAGE_DIR", "./data/embedded_images")

for d in [UPLOAD_DIR, PAGE_IMAGE_DIR, EMBED_IMAGE_DIR]:
    Path(d).mkdir(parents=True, exist_ok=True)

# ─── Singletons ───────────────────────────────────────────────────────────────
embedder = Embedder()
image_embedder = ImageEmbedder()   # lazy – loads CLIP only on first upload
store    = ChromaStore()
llm      = CohereLLM()

_conversation_history: dict = {}

# ─── FastAPI ──────────────────────────────────────────────────────────────────
app = FastAPI(
    title="EDI2 — Multimodal Document R&D Assistant",
    version="3.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static file mounts
app.mount("/static",        StaticFiles(directory="frontend"),       name="static")
app.mount("/page-images",   StaticFiles(directory=PAGE_IMAGE_DIR),   name="page_images")
app.mount("/embed-images",  StaticFiles(directory=EMBED_IMAGE_DIR),  name="embed_images")


# ─── Pydantic Models ──────────────────────────────────────────────────────────

class QuestionRequest(BaseModel):
    question: str
    user_id: str = "default_user"
    doc_ids: Optional[List[str]] = None
    filter_type: Optional[str] = None  # "text"|"table"|"image"|None=all

class CompareRequest(BaseModel):
    question: str
    doc_ids: List[str]
    user_id: str = "default_user"

class SummarizeRequest(BaseModel):
    doc_id: str
    user_id: str = "default_user"


# ─── Routes ───────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def serve_frontend():
    p = Path("frontend/index.html")
    if p.exists():
        return FileResponse(str(p))
    return HTMLResponse("<h1>EDI2 Backend Running</h1>")


@app.get("/health")
async def health():
    stats = store.get_stats()
    return {
        "status": "ok",
        "total_documents": stats["total_documents"],
        "total_chunks":    stats["total_chunks"],
        "llm":             "cohere/command-r-plus-08-2024",
        "embeddings":      "all-MiniLM-L6-v2 (local)",
        "vector_db":       "ChromaDB (local)",
    }


@app.post("/upload")
def upload_document(
    file: UploadFile = File(...),
    user_id: str = Form(default="default_user"),
):
    """Upload and process a PDF or image through the full multimodal pipeline."""
    filename = file.filename or "document"
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext not in {"pdf", "png", "jpg", "jpeg", "tiff", "tif"}:
        raise HTTPException(400, f"Unsupported file type: .{ext}")

    doc_id = str(uuid.uuid4())
    save_path = os.path.join(UPLOAD_DIR, f"{doc_id}_{filename}")
    with open(save_path, "wb") as f:
        f.write(file.file.read())
    logger.info(f"File saved: {save_path}")

    try:
        # 1. Multimodal OCR
        logger.info("Step 1: Multimodal extraction...")
        if ext == "pdf":
            pages = parse_pdf(save_path, doc_id=doc_id)
        else:
            pages = parse_image_file(save_path, doc_id=doc_id)

        total_pages = len(pages)
        ocr_pages   = sum(1 for p in pages if p.get("has_ocr"))
        table_pages = sum(1 for p in pages if p.get("has_tables"))
        img_count   = sum(len(p.get("embedded_images", [])) for p in pages)

        # 2. Multi-type chunking
        logger.info("Step 2: Multi-type chunking...")
        chunks = chunk_pages(pages, doc_id=doc_id, user_id=user_id)

        if not chunks:
            raise HTTPException(422, "No content could be extracted from this document.")

        # 3. Embed chunks based on type
        logger.info(f"Step 3: Embedding {len(chunks)} chunks (MiniLM for text, CLIP for images)...")
        text_chunks = [c for c in chunks if c["chunk_type"] not in ["page_image", "embedded_image"]]
        image_chunks = [c for c in chunks if c["chunk_type"] in ["page_image", "embedded_image"]]

        if text_chunks:
            texts = [c["text"] for c in text_chunks]
            embeddings = embedder.embed_batch(texts)
            for chunk, emb in zip(text_chunks, embeddings):
                chunk["embedding"] = emb

        if image_chunks:
            for chunk in image_chunks:
                # Use true multimodal CLIP embedding
                img_filename = chunk["image_path"]
                if chunk["chunk_type"] == "page_image":
                    abs_path = os.path.join(PAGE_IMAGE_DIR, img_filename)
                else:
                    abs_path = os.path.join(EMBED_IMAGE_DIR, img_filename)
                
                chunk["embedding"] = image_embedder.embed_image(abs_path)

        # 4. Store in ChromaDB
        logger.info("Step 4: Storing in vector DB...")
        store.add_chunks(text_chunks)
        store.add_image_chunks(image_chunks)
        store.add_document(
            doc_id=doc_id,
            name=filename,
            user_id=user_id,
            file_type=ext,
            file_size=os.path.getsize(save_path),
            page_count=total_pages,
        )

        type_breakdown = {
            t: sum(1 for c in chunks if c["chunk_type"] == t)
            for t in ["text", "table", "page_image", "embedded_image"]
        }
        logger.info(f"Processed: {filename} | {type_breakdown}")

        return {
            "success": True,
            "doc_id": doc_id,
            "filename": filename,
            "pages": total_pages,
            "chunks": len(chunks),
            "ocr_pages": ocr_pages,
            "table_pages": table_pages,
            "embedded_images": img_count,
            "chunk_breakdown": type_breakdown,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Processing failed for {filename}: {e}", exc_info=True)
        raise HTTPException(500, f"Processing failed: {str(e)}")


@app.get("/documents")
async def get_documents(user_id: str = "default_user"):
    docs = store.get_all_documents(user_id)
    return {"documents": docs}


@app.delete("/documents/{doc_id}")
async def delete_document(doc_id: str, user_id: str = "default_user"):
    store.delete_document(doc_id, user_id)
    return {"success": True}


@app.post("/ask")
async def ask_question(body: QuestionRequest):
    """
    Ask a question. Returns text answer + sources with image URLs where available.
    Hybrid retrieval: text + table + image chunks all searched together.
    """
    if not body.question.strip():
        raise HTTPException(400, "Question cannot be empty.")

    try:
        query_vec = embedder.embed(body.question)

        # ── Intent detection ──────────────────────────────────────────────
        q_lower = body.question.lower()

        # Step 6: Page filter — detect "page 11", "p.11", "pg 11", etc.
        import re
        page_match = re.search(r'(?:page|p\.?|pg\.?)\s*(\d+)', q_lower)
        requested_page = int(page_match.group(1)) if page_match else None

        # Figure label detection — detect "fig 1", "figure 2.3", etc.
        from ingestion.image_captioner import detect_figure_label
        requested_figure = detect_figure_label(q_lower)
        if requested_figure:
            logger.info(f"  [INTENT] User is asking for figure: {requested_figure}")

        # Step 3: Type-aware retrieval keywords
        VISUAL_KEYWORDS = [
            "image", "diagram", "figure", "flowchart", "picture",
            "schematic", "draw", "chart", "graph", "illustration",
            "screenshot", "photo", "visual", "architecture", "flow",
            "show me", "display", "fig"
        ]
        TABLE_KEYWORDS = ["table", "data table", "comparison table", "matrix"]

        wants_visuals = any(w in q_lower for w in VISUAL_KEYWORDS) or bool(requested_figure)
        wants_tables = any(w in q_lower for w in TABLE_KEYWORDS)

        # Determine chunk types to search
        if body.filter_type == "table":
            chunk_types = ["table"]
        elif body.filter_type == "image":
            chunk_types = ["page_image", "embedded_image"]
        elif wants_visuals and wants_tables:
            chunk_types = None  # search everything
        elif wants_visuals:
            chunk_types = ["page_image", "embedded_image", "text"]
        elif wants_tables:
            chunk_types = ["table", "text"]
        else:
            chunk_types = ["text", "table"]  # default: no images unless asked

        # Retrieve top chunks
        results = []
        
        # 1. Search text and tables using MiniLM embedding
        if chunk_types is None or "text" in chunk_types or "table" in chunk_types:
            text_types = [t for t in (chunk_types or ["text", "table"]) if t in ("text", "table")]
            text_results = store.search(
                query_embedding=query_vec,
                user_id=body.user_id,
                doc_ids=body.doc_ids,
                chunk_types=text_types if chunk_types else ["text", "table"],
                n_results=14,
            )
            results.extend(text_results)

        # 2. Search images using true multimodal CLIP embedding
        if chunk_types is None or "page_image" in chunk_types or "embedded_image" in chunk_types:
            logger.info("  [CLIP] Embedding text query to match against image vectors...")
            clip_query_vec = image_embedder.embed_text(body.question)
            image_results = store.search_images(
                query_clip_embedding=clip_query_vec,
                user_id=body.user_id,
                doc_ids=body.doc_ids,
                n_results=8,
            )
            results.extend(image_results)

        # Sort combined results by score
        results = sorted(results, key=lambda x: x["score"], reverse=True)[:14]

        # ── Post-retrieval filtering ──────────────────────────────────────

        # Figure label match — if user asks "fig 1", boost chunks with matching label
        if requested_figure and results:
            exact_matches = [r for r in results if r.get("figure_label") == requested_figure]
            if exact_matches:
                others = [r for r in results if r.get("figure_label") != requested_figure]
                results = exact_matches + others[:4]
                logger.info(f"  [MATCH] Found {len(exact_matches)} exact figure match(es) for {requested_figure}")

        # Page filter — if user asked for a specific page, prioritize those chunks
        if requested_page and results:
            page_results = [r for r in results if r["page_number"] == requested_page]
            if page_results:
                other_results = [r for r in results if r["page_number"] != requested_page]
                results = page_results + other_results[:4]

        # Step 7: Debug logging
        for i, c in enumerate(results[:5]):
            logger.info(
                f"  [Chunk {i}] type={c['chunk_type']} page={c['page_number']} "
                f"score={c['score']:.3f} label={c.get('figure_label') or '-'} "
                f"img={bool(c.get('image_path'))} text={c['text'][:60]}..."
            )

        if not results:
            return {
                "answer": "No relevant content found. Please upload documents first.",
                "sources": [],
                "images": [],
                "confidence": 0.0,
            }

        # Enrich with document names
        all_docs = {d["document_id"]: d["name"] for d in store.get_all_documents(body.user_id)}
        for chunk in results:
            chunk["doc_name"] = all_docs.get(chunk["doc_id"], "Unknown Document")

        # Separate image chunks from text/table chunks
        text_chunks  = [c for c in results if c["chunk_type"] in ("text", "table")]
        image_chunks = [c for c in results if c["chunk_type"] in ("page_image", "embedded_image")]

        # ── CRITICAL: Visual enrichment ───────────────────────────────────
        # When the user asks about a diagram/visual:
        # 1. If CLIP found image chunks → also fetch text from same pages
        # 2. If CLIP found NO image chunks → fetch image chunks from pages
        #    that the text search found (ensures we ALWAYS have visual context)

        if wants_visuals:
            text_pages = {c["page_number"] for c in text_chunks}

            # Case 1: We have image chunks — fetch surrounding text
            if image_chunks:
                image_pages = {c["page_number"] for c in image_chunks}
                missing_text_pages = image_pages - {c["page_number"] for c in text_chunks}
                if missing_text_pages:
                    logger.info(f"  [ENRICH] Fetching text from pages {missing_text_pages}")
                    page_text_results = store.search(
                        query_embedding=query_vec,
                        user_id=body.user_id,
                        doc_ids=body.doc_ids,
                        chunk_types=["text"],
                        n_results=20,
                    )
                    for ptr in page_text_results:
                        if ptr["page_number"] in missing_text_pages:
                            ptr["doc_name"] = all_docs.get(ptr["doc_id"], "Unknown Document")
                            results.append(ptr)
                            text_chunks.append(ptr)

            # Case 2: No image chunks found — fallback to fetching image chunks
            # from the pages returned by text search. This handles CLIP failures.
            if not image_chunks and text_pages:
                logger.info(f"  [FALLBACK] No CLIP images found. Fetching image chunks from text pages {text_pages}...")
                # Search image collection with text embedding as fallback
                fallback_images = store.search_images(
                    query_clip_embedding=image_embedder.embed_text(body.question),
                    user_id=body.user_id,
                    doc_ids=body.doc_ids,
                    n_results=12,
                )
                if not fallback_images:
                    # Last resort: scan all image chunks from matched pages
                    logger.info("  [FALLBACK] CLIP search returned nothing. Scanning image DB directly...")
                    fallback_images = store.get_image_chunks_by_pages(
                        pages=list(text_pages),
                        user_id=body.user_id,
                        doc_ids=body.doc_ids,
                    )
                for fi in fallback_images:
                    fi["doc_name"] = all_docs.get(fi.get("doc_id", ""), "Unknown Document")
                    image_chunks.append(fi)
                    results.append(fi)

        # ── VISION INTELLIGENCE: Send images to Gemini Vision ─────────────
        # When user asks about diagrams/visuals AND we have image chunks,
        # send the actual image to Gemini Vision for TRUE understanding.
        # Then inject the vision analysis as context for the text LLM.
        vision_analyses = []
        if wants_visuals and image_chunks and is_vision_available():
            # Get surrounding text for context
            surrounding_text = "\n".join(
                c["text"][:200] for c in text_chunks[:3]
            )

            # Analyze up to 3 images (to stay within free tier limits)
            analyzed = 0
            for img_chunk in image_chunks[:3]:
                img_path = img_chunk.get("image_path")
                if not img_path:
                    continue

                # Resolve absolute path
                if img_chunk["chunk_type"] == "page_image":
                    abs_img_path = os.path.join(PAGE_IMAGE_DIR, img_path)
                else:
                    abs_img_path = os.path.join(EMBED_IMAGE_DIR, img_path)

                if not os.path.exists(abs_img_path):
                    continue

                logger.info(f"  [VISION] Sending {img_path} to Gemini Vision...")
                vision_result = analyze_image(
                    image_path=abs_img_path,
                    user_question=body.question,
                    context_text=surrounding_text,
                )

                if vision_result:
                    page_num = img_chunk.get("page_number", "?")
                    vision_analyses.append({
                        "page": page_num,
                        "analysis": vision_result,
                        "image_path": img_path,
                    })
                    # Inject vision analysis into the chunk's text so the LLM sees it
                    img_chunk["text"] = (
                        f"[GEMINI VISION ANALYSIS — Page {page_num}]\n"
                        f"{vision_result}\n\n"
                        f"[Original AI Caption]: {img_chunk.get('text', '')}"
                    )
                    analyzed += 1
                    logger.info(f"  [VISION] ✅ Got analysis for page {page_num} ({len(vision_result)} chars)")

            if analyzed > 0:
                logger.info(f"  [VISION] Analyzed {analyzed} images with Gemini Vision")

        # Generate LLM answer — now with vision-enriched context
        history = _conversation_history.get(body.user_id, [])
        answer = llm.answer_question(
            question=body.question,
            context_chunks=results,  # text + vision-enriched image descriptions
            conversation_history=history,
        )

        # Update history
        _conversation_history.setdefault(body.user_id, []).extend([
            {"role": "user",  "content": body.question},
            {"role": "model", "content": answer},
        ])
        _conversation_history[body.user_id] = _conversation_history[body.user_id][-20:]

        # Build sources (with image URLs)
        sources = []
        seen = set()
        for chunk in results:
            key = f"{chunk['doc_id']}_{chunk['page_number']}_{chunk['chunk_type']}"
            if key in seen:
                continue
            seen.add(key)

            source = {
                "doc_id":       chunk["doc_id"],
                "doc_name":     chunk["doc_name"],
                "page_number":  chunk["page_number"],
                "chunk_type":   chunk["chunk_type"],
                "score":        chunk["score"],
                "preview":      chunk["text"][:200] + "...",
                "image_url":    None,
                "caption":      chunk.get("caption"),
                "figure_label": chunk.get("figure_label"),
            }

            # Add image URL for visual chunks
            img_path = chunk.get("image_path")
            if img_path:
                if chunk["chunk_type"] == "page_image":
                    source["image_url"] = f"/page-images/{img_path}"
                elif chunk["chunk_type"] == "embedded_image":
                    source["image_url"] = f"/embed-images/{img_path}"

            sources.append(source)

        # ── CONTROLLED image return ───────────────────────────────────────
        # ONLY include images when user explicitly asked for them
        images = []
        if wants_visuals or body.filter_type == "image":
            raw_images = [
                {
                    "url":         s["image_url"],
                    "caption":     s["caption"] or f"Page {s['page_number']}",
                    "page_number": s["page_number"],
                    "doc_name":    s["doc_name"],
                    "figure_label": s.get("figure_label") or None,
                    "chunk_type":  s.get("chunk_type", "embedded_image"),
                    "score":       s.get("score", 0.0)
                }
                for s in sources if s.get("image_url")
            ]

            # Sort by score to get the absolute most relevant image first
            raw_images.sort(key=lambda x: x["score"], reverse=True)

            seen_pages = set()
            for img in raw_images:
                # Skip full page screenshots if we already have a specific diagram for this page
                if img["page_number"] in seen_pages and img["chunk_type"] == "page_image":
                    continue
                
                images.append(img)
                seen_pages.add(img["page_number"])

            # ONLY return the single most relevant image (or up to 2 if scores are tied)
            images = images[:1]

        # Determine response type
        if images and wants_visuals:
            response_type = "image"
        elif wants_tables or body.filter_type == "table":
            response_type = "table"
        else:
            response_type = "text"

        top_score = results[0]["score"] if results else 0.0

        logger.info(f"  [RESPONSE] type={response_type} images={len(images)} sources={len(sources)}")

        return {
            "answer":        answer,
            "sources":       sources[:10],
            "images":        images[:6],
            "confidence":    round(min(top_score, 1.0), 3),
            "response_type": response_type,
        }

    except Exception as e:
        logger.error(f"Ask failed: {e}", exc_info=True)
        raise HTTPException(500, f"Error: {str(e)}")


@app.post("/analyze-page")
async def analyze_page_visual(body: dict):
    """
    Send a full page image to Gemini Vision for deep visual analysis.
    This is the KEY feature — it can read diagrams, flowcharts, UML, etc.

    Request body:
    {
        "doc_id": "...",
        "page_number": 11,
        "question": "Explain this diagram",
        "user_id": "default_user"
    }
    """
    doc_id = body.get("doc_id")
    page_number = body.get("page_number")
    question = body.get("question", "Explain this page in detail")
    user_id = body.get("user_id", "default_user")

    if not doc_id or page_number is None:
        raise HTTPException(400, "doc_id and page_number are required.")

    if not is_vision_available():
        raise HTTPException(503, "Gemini Vision API is not configured. Set GEMINI_API_KEY in .env")

    # Find the page image
    page_img_path = os.path.join(PAGE_IMAGE_DIR, doc_id, f"page_{int(page_number):04d}.png")
    if not os.path.exists(page_img_path):
        raise HTTPException(404, f"Page image not found: page {page_number}")

    # Get surrounding text for context
    query_vec = embedder.embed(question)
    text_chunks = store.search(
        query_embedding=query_vec,
        user_id=user_id,
        doc_ids=[doc_id],
        chunk_types=["text"],
        n_results=5,
    )
    # Filter to same page
    page_text_chunks = [c for c in text_chunks if c["page_number"] == page_number]
    context_text = "\n".join(c["text"][:300] for c in page_text_chunks[:3])

    # Send to Gemini Vision
    logger.info(f"  [VISION-PAGE] Analyzing page {page_number} of doc {doc_id}...")
    analysis = analyze_image(
        image_path=page_img_path,
        user_question=question,
        context_text=context_text,
    )

    if not analysis:
        raise HTTPException(500, "Vision analysis failed. Please try again.")

    # Also get the image URL for the frontend
    img_url = f"/page-images/{doc_id}/page_{int(page_number):04d}.png"

    # Get document name
    all_docs = {d["document_id"]: d["name"] for d in store.get_all_documents(user_id)}
    doc_name = all_docs.get(doc_id, "Unknown Document")

    return {
        "success": True,
        "analysis": analysis,
        "page_number": page_number,
        "doc_id": doc_id,
        "doc_name": doc_name,
        "image_url": img_url,
        "vision_model": "gemini-2.0-flash",
    }


@app.post("/compare")
async def compare_documents(body: CompareRequest):
    """Compare multiple documents on a question using type-aware retrieval."""
    if len(body.doc_ids) < 2:
        raise HTTPException(400, "Select at least 2 documents.")

    try:
        query_vec = embedder.embed(body.question)
        all_docs  = {d["document_id"]: d["name"] for d in store.get_all_documents(body.user_id)}

        doc_contexts = {}
        all_sources  = []
        all_images   = []

        for doc_id in body.doc_ids:
            results  = store.search(
                query_embedding=query_vec,
                user_id=body.user_id,
                doc_ids=[doc_id],
                n_results=8,
            )
            doc_name = all_docs.get(doc_id, f"Document {doc_id[:8]}")
            doc_contexts[doc_name] = results

            for chunk in results:
                src = {
                    "doc_id":      doc_id,
                    "doc_name":    doc_name,
                    "page_number": chunk["page_number"],
                    "chunk_type":  chunk["chunk_type"],
                    "score":       round(chunk["score"], 3),
                    "preview":     chunk["text"][:200] + "...",
                    "image_url":   None,
                    "caption":     chunk.get("caption"),
                }
                img_path = chunk.get("image_path")
                if img_path:
                    prefix = "page-images" if chunk["chunk_type"] == "page_image" else "embed-images"
                    src["image_url"] = f"/{prefix}/{img_path}"
                    all_images.append({
                        "url":         src["image_url"],
                        "caption":     chunk.get("caption") or f"Page {chunk['page_number']}",
                        "page_number": chunk["page_number"],
                        "doc_name":    doc_name,
                    })
                all_sources.append(src)

        answer = llm.compare_documents(body.question, doc_contexts)

        return {
            "answer":  answer,
            "sources": all_sources[:20],
            "images":  all_images[:6],
        }

    except Exception as e:
        logger.error(f"Compare failed: {e}", exc_info=True)
        raise HTTPException(500, f"Compare error: {str(e)}")


@app.post("/summarize")
async def summarize_document(body: SummarizeRequest):
    """Summarize a document using all chunk types."""
    try:
        query_vec = embedder.embed("document overview summary main topics key findings")
        all_docs  = {d["document_id"]: d["name"] for d in store.get_all_documents(body.user_id)}
        doc_name  = all_docs.get(body.doc_id, "Unknown Document")

        chunks = store.search(
            query_embedding=query_vec,
            user_id=body.user_id,
            doc_ids=[body.doc_id],
            n_results=20,
        )

        if not chunks:
            raise HTTPException(404, f"No content found for document {body.doc_id}")

        summary = llm.summarize_document(chunks, doc_name)
        images  = [
            {
                "url":         (f"/page-images/{c['image_path']}" if c["chunk_type"] == "page_image"
                                else f"/embed-images/{c['image_path']}"),
                "caption":     c.get("caption") or f"Page {c['page_number']}",
                "page_number": c["page_number"],
            }
            for c in chunks if c.get("image_path")
        ][:4]

        return {
            "summary":     summary,
            "doc_name":    doc_name,
            "chunks_used": len(chunks),
            "images":      images,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Summarize failed: {e}", exc_info=True)
        raise HTTPException(500, f"Summary error: {str(e)}")


@app.delete("/history")
async def clear_history(user_id: str = "default_user"):
    _conversation_history.pop(user_id, None)
    return {"success": True}


@app.delete("/all-data")
async def wipe_all(confirm: str = ""):
    if confirm != "yes_wipe_everything":
        raise HTTPException(400, "Pass ?confirm=yes_wipe_everything to confirm.")
    store.delete_all()
    return {"success": True, "message": "All data wiped."}


if __name__ == "__main__":
    logger.info("Starting EDI2 Multimodal Document R&D Assistant...")
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=False)
