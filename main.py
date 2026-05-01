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
from generation.vision_analyzer import analyze_image as analyze_image_smart, is_vision_available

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
    """
    if not body.question.strip():
        raise HTTPException(400, "Question cannot be empty.")

    try:
        query_vec = embedder.embed(body.question)

        # ── SMART ROUTER ──────────────────────────────────────────────────────
        # Classify the query intent FIRST, then use the cheapest/fastest path.
        #
        # TIER 1: Exact figure label match  → DB lookup (zero AI cost, instant)
        # TIER 2: Visual/diagram search     → CLIP (local, no API cost)
        # TIER 3: Explanation of a diagram  → CLIP + Gemini Vision (1 image only)
        # TIER 4: General text question     → Text RAG only (no images fetched)

        q_lower = body.question.lower()
        import re

        # ── Detect page number ────────────────────────────────────────────────
        page_match = re.search(r'(?:page|p\.?|pg\.?)\s*(\d+)', q_lower)
        requested_page = int(page_match.group(1)) if page_match else None

        # ── Detect figure/image label ("fig 7", "figure 3", "fig. 2") ─────────
        from ingestion.image_captioner import detect_figure_label
        requested_figure = detect_figure_label(q_lower)
        if requested_figure:
            logger.info(f"  [INTENT] User is asking for figure: {requested_figure}")

        # ── Intent flags ───────────────────────────────────────────────────────
        VISUAL_KEYWORDS = [
            "image", "diagram", "figure", "flowchart", "picture",
            "schematic", "draw", "chart", "graph", "illustration",
            "screenshot", "photo", "visual", "architecture", "flow",
            "show me", "display", "fig", "show", "give me"
        ]
        EXPLAIN_KEYWORDS = [
            "explain", "describe", "detail", "walk me through", "what does",
            "how does", "breakdown", "analyse", "analyze", "elaborate"
        ]

        wants_visuals  = any(w in q_lower for w in VISUAL_KEYWORDS) or bool(requested_figure)
        wants_explain  = any(w in q_lower for w in EXPLAIN_KEYWORDS)
        wants_tables   = "table" in q_lower or "comparison" in q_lower

        # ──────────────────────────────────────────────────────────────────────
        # TIER 1 — EXACT FIGURE LABEL MATCH
        # If user said "fig 7" → skip all AI, hit DB directly
        # ──────────────────────────────────────────────────────────────────────
        results = []
        image_chunks = []
        text_chunks  = []

        if requested_figure:
            logger.info(f"  [TIER-1] Exact figure match for: {requested_figure}")
            exact_images = store.get_image_by_figure_label(
                figure_label=requested_figure,
                user_id=body.user_id,
                doc_ids=body.doc_ids,
            )
            if exact_images:
                logger.info(f"  [TIER-1] Found {len(exact_images)} exact match(es). Using directly.")
                image_chunks = exact_images[:1]  # only 1 image
                results = list(image_chunks)

                # Also fetch text from same page for context
                if image_chunks:
                    pg = image_chunks[0].get("page_number")
                    if pg:
                        pg_text = store.search(
                            query_embedding=query_vec,
                            user_id=body.user_id,
                            doc_ids=body.doc_ids,
                            chunk_types=["text"],
                            n_results=5,
                        )
                        for t in pg_text:
                            if t["page_number"] == pg:
                                results.append(t)
                                text_chunks.append(t)
            else:
                logger.info(f"  [TIER-1] No exact match found, falling back to CLIP...")

        # ──────────────────────────────────────────────────────────────────────
        # TIER 2 — CLIP SEMANTIC VISUAL SEARCH
        # User asked about diagram/image but no specific figure label
        # ──────────────────────────────────────────────────────────────────────
        if not results and wants_visuals:
            logger.info("  [TIER-2] CLIP semantic image search...")

            # Text search for context
            text_results = store.search(
                query_embedding=query_vec,
                user_id=body.user_id,
                doc_ids=body.doc_ids,
                chunk_types=["text", "table"],
                n_results=8,
            )
            results.extend(text_results)
            text_chunks.extend(text_results)

            # CLIP image search
            clip_vec = image_embedder.embed_text(body.question)
            clip_images = store.search_images(
                query_clip_embedding=clip_vec,
                user_id=body.user_id,
                doc_ids=body.doc_ids,
                n_results=6,
            )

            # Page priority: if page was specified, keep only that page's images
            if requested_page and clip_images:
                page_imgs = [i for i in clip_images if i["page_number"] == requested_page]
                if page_imgs:
                    clip_images = page_imgs

            # Keep only the TOP 1 image (highest CLIP score)
            if clip_images:
                best_image = clip_images[0]
                image_chunks = [best_image]
                results.append(best_image)
                logger.info(f"  [TIER-2] Best image: page={best_image['page_number']} score={best_image['score']:.3f} label={best_image.get('figure_label') or '-'}")

                # Fallback: also fetch text from that page
                img_page = best_image.get("page_number")
                if img_page and not any(t["page_number"] == img_page for t in text_chunks):
                    page_text = store.search(
                        query_embedding=query_vec,
                        user_id=body.user_id,
                        doc_ids=body.doc_ids,
                        chunk_types=["text"],
                        n_results=5,
                    )
                    for t in page_text:
                        if t["page_number"] == img_page:
                            results.append(t)
                            text_chunks.append(t)
            else:
                # Final fallback: scan image DB by matched text pages
                logger.info("  [TIER-2] CLIP returned nothing. Scanning image DB by page...")
                text_pages = list({t["page_number"] for t in text_chunks})
                if text_pages:
                    fallback_imgs = store.get_image_chunks_by_pages(
                        pages=text_pages[:3],
                        user_id=body.user_id,
                        doc_ids=body.doc_ids,
                    )
                    if fallback_imgs:
                        image_chunks = [fallback_imgs[0]]
                        results.append(fallback_imgs[0])

        # ──────────────────────────────────────────────────────────────────────
        # TIER 4 — TEXT-ONLY RAG
        # User asked a general question, no visual keywords
        # ──────────────────────────────────────────────────────────────────────
        if not results:
            logger.info("  [TIER-4] Text-only RAG...")
            chunk_types = ["text", "table"] if not wants_tables else ["table", "text"]
            text_results = store.search(
                query_embedding=query_vec,
                user_id=body.user_id,
                doc_ids=body.doc_ids,
                chunk_types=chunk_types,
                n_results=14,
            )
            results.extend(text_results)
            text_chunks.extend(text_results)

        # Sort all results
        results = sorted(results, key=lambda x: x["score"], reverse=True)[:14]

        # Debug logging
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

        # Re-sync text_chunks and image_chunks after enrichment
        text_chunks  = [c for c in results if c["chunk_type"] in ("text", "table")]
        image_chunks = [c for c in results if c["chunk_type"] in ("page_image", "embedded_image")]

        # ──────────────────────────────────────────────────────────────────────
        # TIER 3 — VISUAL INTELLIGENCE (Gemini Vision)
        # Only when user explicitly asks to EXPLAIN. Sends ONLY 1 image.
        # If gemini_caption was pre-computed at ingestion → use it instantly.
        # ──────────────────────────────────────────────────────────────────────
        if wants_explain and image_chunks:
            target   = image_chunks[0]  # already the most relevant 1
            img_path = target.get("image_path")
            pg       = target.get("page_number", "?")

            # ── FAST PATH: reuse pre-computed Gemini ingestion caption ──────
            existing_gemini = target.get("gemini_caption") or ""
            if existing_gemini and len(existing_gemini) > 50:
                logger.info(f"  [TIER-3] Using pre-computed Gemini caption for page {pg} (instant)")
                target["text"] = (
                    f"[GEMINI VISION ANALYSIS — Page {pg}]\n"
                    f"{existing_gemini}\n\n"
                    f"[Original caption]: {target.get('caption', '')}"
                )
            # ── SLOW PATH: call Gemini Vision API on demand ─────────────────
            elif img_path:
                abs_img_path = os.path.join(
                    PAGE_IMAGE_DIR if target["chunk_type"] == "page_image" else EMBED_IMAGE_DIR,
                    img_path
                )
                if os.path.exists(abs_img_path):
                    logger.info(f"  [TIER-3] Running Gemini Vision on 1 image: {img_path}")
                    surrounding_text = "\n".join(c["text"][:200] for c in text_chunks[:3])
                    vision_result = analyze_image_smart(
                        image_path=abs_img_path,
                        user_question=body.question,
                        context_text=surrounding_text,
                    )
                    if vision_result:
                        target["text"] = (
                            f"[GEMINI VISION ANALYSIS — Page {pg}]\n"
                            f"{vision_result}\n\n"
                            f"[Original caption]: {target.get('text', '')}"
                        )
                        logger.info(f"  [TIER-3] Vision analysis complete ({len(vision_result)} chars)")
        elif wants_visuals and image_chunks and not wants_explain:
            logger.info("  [SKIP-VISION] Showing image only (no explain keyword) — skipping vision model for speed.")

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
                "doc_id":        chunk["doc_id"],
                "doc_name":      chunk["doc_name"],
                "page_number":   chunk["page_number"],
                "chunk_type":    chunk["chunk_type"],
                "score":         chunk["score"],
                "preview":       chunk["text"][:200] + "...",
                "image_url":     None,
                "caption":       chunk.get("caption"),
                "figure_label":  chunk.get("figure_label"),
                "bbox":          chunk.get("bbox"),           # position on page [x0,y0,x1,y1]
                "llava_caption": chunk.get("llava_caption"),  # pre-computed vision analysis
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
                    "url":          s["image_url"],
                    "caption":      s["caption"] or f"Page {s['page_number']}",
                    "page_number":  s["page_number"],
                    "doc_name":     s["doc_name"],
                    "figure_label": s.get("figure_label") or None,
                    "chunk_type":   s.get("chunk_type", "embedded_image"),
                    "score":        s.get("score", 0.0),
                    "bbox":         s.get("bbox") or None,         # [x0, y0, x1, y1] for PDF viewer
                    "llava_caption": s.get("llava_caption") or None,  # pre-computed vision analysis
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

        # ── Smart Suggestions — generate 3 follow-up questions ────────────────
        suggestions = []
        try:
            suggestions = llm.generate_suggestions(
                question=body.question,
                answer=answer,
                context_chunks=results[:6],
            )
        except Exception:
            pass  # suggestions are non-critical — never crash the request

        logger.info(f"  [RESPONSE] type={response_type} images={len(images)} sources={len(sources)} suggestions={len(suggestions)}")

        return {
            "answer":        answer,
            "sources":       sources[:10],
            "images":        images[:6],
            "confidence":    round(min(top_score, 1.0), 3),
            "response_type": response_type,
            "suggestions":   suggestions,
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
