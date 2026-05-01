"""
chunker.py  (v2 — Multi-Type Chunking)
---------------------------------------
Creates 3 types of chunks from parsed pages:
  1. TEXT chunks  — semantic paragraph segments
  2. TABLE chunks — full markdown tables (never split)
  3. IMAGE chunks — page images + embedded diagrams with captions
"""

import logging
import uuid
from typing import List, Dict

logger = logging.getLogger(__name__)

# Token/char thresholds
MAX_CHUNK_CHARS = 1200
MIN_CHUNK_CHARS = 80
OVERLAP_CHARS = 120


def _split_text(text: str) -> List[str]:
    """Split text into semantic chunks respecting paragraph boundaries."""
    if not text.strip():
        return []

    paragraphs = [p.strip() for p in text.split("\n\n") if len(p.strip()) > MIN_CHUNK_CHARS]
    if not paragraphs:
        return [text.strip()] if text.strip() else []

    chunks = []
    current = ""

    for para in paragraphs:
        if len(current) + len(para) <= MAX_CHUNK_CHARS:
            current = (current + "\n\n" + para).strip()
        else:
            if current:
                chunks.append(current)
            # If a single paragraph is huge, split on sentences
            if len(para) > MAX_CHUNK_CHARS:
                sentences = para.replace(". ", ".|").split("|")
                buf = ""
                for s in sentences:
                    if len(buf) + len(s) <= MAX_CHUNK_CHARS:
                        buf += " " + s
                    else:
                        if buf.strip():
                            chunks.append(buf.strip())
                        buf = s
                if buf.strip():
                    current = buf.strip()
                else:
                    current = ""
            else:
                current = para

    if current:
        chunks.append(current)

    return chunks


def chunk_pages(pages: List[Dict],
                doc_id: str,
                user_id: str = "default_user") -> List[Dict]:
    """
    Convert parsed pages into multi-type chunks for ChromaDB.

    Returns list of chunk dicts:
    {
        id, doc_id, user_id, page_number,
        chunk_type: "text" | "table" | "page_image" | "embedded_image",
        text: str,
        image_path: str | None,
        caption: str | None,
        section_title: str,
    }
    """
    all_chunks = []
    table_count = 0
    image_count = 0
    text_count = 0

    for page in pages:
        page_num = page["page_number"]

        # ── 1. TEXT CHUNKS ───────────────────────────────────────────────────
        text = page.get("text", "").strip()
        if text:
            text_segments = _split_text(text)
            for seg in text_segments:
                if len(seg) < MIN_CHUNK_CHARS:
                    continue
                all_chunks.append({
                    "id": str(uuid.uuid4()),
                    "doc_id": doc_id,
                    "user_id": user_id,
                    "page_number": page_num,
                    "chunk_type": "text",
                    "text": seg,
                    "image_path": None,
                    "caption": None,
                    "section_title": _extract_title(seg),
                })
                text_count += 1

        # ── 2. TABLE CHUNKS ──────────────────────────────────────────────────
        for table_md in page.get("tables", []):
            if not table_md.strip():
                continue
            # Add context: where the table came from
            table_text = f"[TABLE on Page {page_num}]\n{table_md}"
            all_chunks.append({
                "id": str(uuid.uuid4()),
                "doc_id": doc_id,
                "user_id": user_id,
                "page_number": page_num,
                "chunk_type": "table",
                "text": table_text,
                "image_path": None,
                "caption": f"Table extracted from page {page_num}",
                "section_title": f"Table (Page {page_num})",
            })
            table_count += 1

        # ── 3. PAGE IMAGE CHUNK ──────────────────────────────────────────────
        page_img = page.get("page_image_path")
        if page_img:
            # Use the FULL page text as the searchable description
            # This is critical — the LLM can't see images, so this text
            # is what it uses to explain diagrams/flowcharts on this page
            page_content_parts = [f"[PAGE IMAGE — Page {page_num}]"]
            if text:
                page_content_parts.append(text[:1500])
            # Also include table content from this page
            for tbl in page.get("tables", []):
                page_content_parts.append(f"[Table on this page]:\n{tbl[:400]}")
            # Include embedded image captions from this page
            for emb in page.get("embedded_images", []):
                cap = emb.get("caption", "")
                if cap:
                    page_content_parts.append(f"[Figure on this page]: {cap[:200]}")

            image_desc = "\n".join(page_content_parts) if page_content_parts else f"Visual content on page {page_num}"

            all_chunks.append({
                "id": str(uuid.uuid4()),
                "doc_id": doc_id,
                "user_id": user_id,
                "page_number": page_num,
                "chunk_type": "page_image",
                "text": image_desc,
                "image_path": page_img,
                "caption": f"Full page {page_num} — contains text, figures, and layout",
                "section_title": f"Page {page_num}",
            })
            image_count += 1

        # ── 4. EMBEDDED IMAGE CHUNKS ─────────────────────────────────────────
        for emb_img in page.get("embedded_images", []):
            caption        = emb_img.get("caption", "") or f"Figure on page {page_num}"
            ocr_content    = emb_img.get("ocr_text", "") or ""
            figure_label   = emb_img.get("figure_label") or ""
            gemini_caption = emb_img.get("gemini_caption") or ""
            bbox           = emb_img.get("bbox")  # [x0, y0, x1, y1]

            # Build rich searchable text:
            # Priority: Gemini deep analysis > BLIP caption > OCR text
            img_text_parts = [f"[FIGURE on Page {page_num}]"]
            if figure_label:
                img_text_parts.append(f"Label: {figure_label.replace('_', ' ')}")

            # Gemini Vision is the most valuable — put it first
            if gemini_caption:
                img_text_parts.append(f"[GEMINI VISION ANALYSIS]:\n{gemini_caption[:1000]}")
            img_text_parts.append(f"Caption: {caption}")

            if ocr_content and len(ocr_content) > 10:
                img_text_parts.append(f"Text inside image: {ocr_content[:500]}")
            if bbox:
                img_text_parts.append(
                    f"Position on page: x0={bbox[0]} y0={bbox[1]} x1={bbox[2]} y1={bbox[3]}"
                )
            img_text_parts.append(
                f"Image dimensions: {emb_img.get('width','?')}x{emb_img.get('height','?')}px"
            )
            img_text = "\n".join(img_text_parts)

            all_chunks.append({
                "id": str(uuid.uuid4()),
                "doc_id": doc_id,
                "user_id": user_id,
                "page_number": page_num,
                "chunk_type": "embedded_image",
                "text": img_text,
                "image_path": emb_img["image_path"],
                "caption": caption,
                "figure_label": figure_label,
                "gemini_caption": gemini_caption,
                "llava_caption": None,
                "bbox": bbox,
                "section_title": f"Figure (Page {page_num})",
            })
            image_count += 1

    logger.info(
        f"Created {len(all_chunks)} chunks for doc {doc_id} "
        f"({table_count} tables, {text_count} text, {image_count} images)"
    )
    return all_chunks


def _extract_title(text: str) -> str:
    """Try to detect a section title from the first line of a text chunk."""
    lines = text.strip().split("\n")
    first = lines[0].strip()
    # Heuristic: short first line = likely a heading
    if 3 <= len(first) <= 80 and not first.endswith("."):
        return first
    return ""
