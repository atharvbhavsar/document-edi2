"""
ocr_parser.py  (v2 — Multimodal)
---------------------------------
Extracts 4 types of content from every PDF page:
  1. Text  (PyMuPDF native + Tesseract fallback)
  2. Tables (pdfplumber)
  3. Page-image  (PyMuPDF renders each page to PNG)
  4. Embedded images (diagrams / figures extracted from PDF)

Returns a list of structured page dicts.
"""

import logging
import os
import uuid
from pathlib import Path
from typing import List, Dict, Optional

import fitz           # PyMuPDF
import pdfplumber
from PIL import Image
import io

logger = logging.getLogger(__name__)

# Where rendered page images will be stored
PAGE_IMAGE_DIR = os.getenv("PAGE_IMAGE_DIR", "./data/page_images")
EMBED_IMAGE_DIR = os.getenv("EMBED_IMAGE_DIR", "./data/embedded_images")


def _ensure_dirs(doc_id: str):
    Path(PAGE_IMAGE_DIR).joinpath(doc_id).mkdir(parents=True, exist_ok=True)
    Path(EMBED_IMAGE_DIR).joinpath(doc_id).mkdir(parents=True, exist_ok=True)


def _render_page_to_image(fitz_page, doc_id: str, page_num: int, zoom: float = 2.0) -> str:
    """Render a PDF page to a PNG file. Returns relative path."""
    mat = fitz.Matrix(zoom, zoom)
    pix = fitz_page.get_pixmap(matrix=mat, alpha=False)
    rel_path = f"{doc_id}/page_{page_num:04d}.png"
    out_path = os.path.join(PAGE_IMAGE_DIR, rel_path)
    pix.save(out_path)
    return rel_path


def _extract_embedded_images(fitz_page, fitz_doc, doc_id: str, page_num: int) -> List[Dict]:
    """
    Extract all embedded images with FULL intelligence:
      1. Save image  2. OCR text inside it  3. Nearby text search
      4. BLIP AI caption  5. Figure label detection  6. Rich caption
    """
    from ingestion.image_captioner import caption_image, detect_figure_label

    images = []
    try:
        img_list = fitz_page.get_images(full=True)
        for img_idx, img_info in enumerate(img_list):
            try:
                xref = img_info[0]
                base_image = fitz_doc.extract_image(xref)
                img_bytes = base_image["image"]
                img_ext = base_image.get("ext", "png")

                img = Image.open(io.BytesIO(img_bytes))
                if img.width < 80 or img.height < 80:
                    continue

                rel_path = f"{doc_id}/page_{page_num:04d}_img{img_idx:02d}.{img_ext}"
                out_path = os.path.join(EMBED_IMAGE_DIR, rel_path)
                with open(out_path, "wb") as f:
                    f.write(img_bytes)

                # A: OCR the image itself
                ocr_text = _ocr_image(out_path)

                # B: Get bounding box (position on page) — critical for PDF viewer alignment
                bbox = None
                rect = fitz_page.get_image_rects(xref)
                if rect:
                    r = rect[0]
                    bbox = [round(r.x0, 2), round(r.y0, 2), round(r.x1, 2), round(r.y1, 2)]

                # C: Search nearby text for "Figure X" / caption using bbox
                nearby_text = ""
                if rect:
                    r = rect[0]
                    below = fitz_page.get_text("text", clip=fitz.Rect(r.x0, r.y1, r.x1, r.y1 + 60)).strip()
                    above = fitz_page.get_text("text", clip=fitz.Rect(r.x0, max(0, r.y0 - 40), r.x1, r.y0)).strip()
                    nearby_text = " | ".join(t for t in [below, above] if t)

                # D: BLIP AI caption (fast, local, lightweight)
                blip_caption = caption_image(out_path, context_hint=nearby_text[:60] if nearby_text else "")

                # E: Detect figure label (Fig 1, Figure 2.3)
                figure_label = detect_figure_label(f"{nearby_text} {ocr_text}")

                # F: Gemini Vision — deep visual understanding at ingestion time
                # Runs once per image on upload. Stored in ChromaDB as gemini_caption.
                # If GEMINI_API_KEY is not set, gracefully skips (returns None).
                gemini_caption = None
                try:
                    from generation.vision_analyzer import analyze_image_for_ingestion, is_vision_available
                    if is_vision_available():
                        abs_img_path = os.path.join(EMBED_IMAGE_DIR, rel_path)
                        page_context = nearby_text or blip_caption or ""
                        gemini_caption = analyze_image_for_ingestion(
                            image_path=abs_img_path,
                            context_text=page_context,
                        )
                        if gemini_caption:
                            logger.info(f"  [GEMINI-INGEST] p{page_num} img{img_idx}: {gemini_caption[:80]}...")
                except Exception as ve:
                    logger.debug(f"  [GEMINI-INGEST] Skipped: {ve}")

                # G: Build FINAL rich caption (nearby text + BLIP + Gemini merged)
                parts = []
                if figure_label:
                    parts.append(f"[{figure_label.replace('_', ' ').title()}]")
                if nearby_text:
                    parts.append(nearby_text)
                if gemini_caption:
                    parts.append(f"Gemini analysis: {gemini_caption[:500]}")
                elif blip_caption:
                    parts.append(f"AI description: {blip_caption}")
                if ocr_text and len(ocr_text) > 10:
                    parts.append(f"Text in image: {ocr_text[:300]}")
                full_caption = " | ".join(parts) if parts else f"Figure on page {page_num}"

                logger.info(f"  [IMG] p{page_num} img{img_idx} label={figure_label or 'none'} caption='{full_caption[:80]}...'")

                images.append({
                    "image_path": rel_path,
                    "image_type": "embedded",
                    "caption": full_caption,
                    "ocr_text": ocr_text,
                    "blip_caption": blip_caption,
                    "gemini_caption": gemini_caption,
                    "llava_caption": None,   # removed
                    "figure_label": figure_label,
                    "bbox": bbox,
                    "width": img.width,
                    "height": img.height,
                })
            except Exception:
                continue
    except Exception as e:
        logger.debug(f"Embedded image extraction error on page {page_num}: {e}")
    return images


def _extract_tables_pdfplumber(pdf_path: str, page_num: int) -> List[str]:
    """Extract tables from a page using pdfplumber. Returns list of markdown strings."""
    markdown_tables = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            if page_num >= len(pdf.pages):
                return []
            page = pdf.pages[page_num]
            tables = page.extract_tables()
            for table in tables:
                if not table:
                    continue
                rows = []
                for i, row in enumerate(table):
                    clean = [str(c or "").strip().replace("\n", " ") for c in row]
                    rows.append("| " + " | ".join(clean) + " |")
                    if i == 0:
                        rows.append("|" + "|".join(["---"] * len(clean)) + "|")
                if rows:
                    markdown_tables.append("\n".join(rows))
    except Exception as e:
        logger.debug(f"Table extraction error on page {page_num}: {e}")
    return markdown_tables


def _ocr_image(image_path: str) -> str:
    """Run Tesseract OCR on an image file. Returns extracted text."""
    try:
        import pytesseract
        img = Image.open(image_path)
        text = pytesseract.image_to_string(img, lang="eng")
        return text.strip()
    except Exception as e:
        logger.debug(f"OCR failed on {image_path}: {e}")
        return ""


def parse_pdf(pdf_path: str, doc_id: Optional[str] = None) -> List[Dict]:
    """
    Full multimodal parse of a PDF.

    Returns list of page dicts, each containing:
    {
        page_number: int,
        text: str,               # native text
        tables: [str, ...],      # markdown tables
        page_image_path: str,    # path to rendered page PNG
        embedded_images: [...]   # extracted diagrams
        has_ocr: bool,
        has_tables: bool,
        has_images: bool,
    }
    """
    doc_id = doc_id or str(uuid.uuid4())
    _ensure_dirs(doc_id)

    logger.info(f"Parsing PDF (multimodal): {pdf_path}")
    fitz_doc = fitz.open(pdf_path)
    total_pages = len(fitz_doc)
    logger.info(f"Total pages: {total_pages}")

    pages = []
    for page_num in range(total_pages):
        fitz_page = fitz_doc[page_num]

        # 1. Render page to image
        page_image_path = _render_page_to_image(fitz_page, doc_id, page_num + 1)

        # 2. Extract native text
        text = fitz_page.get_text("text").strip()
        has_ocr = False

        # 3. OCR fallback for scanned pages
        if len(text) < 50:
            full_img_path = os.path.join(PAGE_IMAGE_DIR, page_image_path)
            text = _ocr_image(full_img_path)
            has_ocr = bool(text)

        # 4. Extract tables
        tables = _extract_tables_pdfplumber(pdf_path, page_num)

        # 5. Extract embedded images
        embedded_images = _extract_embedded_images(fitz_page, fitz_doc, doc_id, page_num + 1)

        pages.append({
            "page_number": page_num + 1,
            "text": text,
            "tables": tables,
            "page_image_path": page_image_path,
            "embedded_images": embedded_images,
            "has_ocr": has_ocr,
            "has_tables": bool(tables),
            "has_images": bool(embedded_images),
        })

    fitz_doc.close()
    logger.info(
        f"Parse complete: {total_pages} pages | "
        f"{sum(1 for p in pages if p['has_tables'])} have tables | "
        f"{sum(len(p['embedded_images']) for p in pages)} embedded images"
    )
    return pages


def parse_image_file(image_path: str, doc_id: Optional[str] = None) -> List[Dict]:
    """Parse a single image file (PNG, JPG, TIFF) as a one-page document."""
    doc_id = doc_id or str(uuid.uuid4())
    _ensure_dirs(doc_id)

    # Copy to page images dir
    rel_path = f"{doc_id}/page_0001.png"
    out_path = os.path.join(PAGE_IMAGE_DIR, rel_path)

    img = Image.open(image_path).convert("RGB")
    img.save(out_path)

    text = _ocr_image(out_path)

    return [{
        "page_number": 1,
        "text": text,
        "tables": [],
        "page_image_path": rel_path,
        "embedded_images": [],
        "has_ocr": True,
        "has_tables": False,
        "has_images": False,
    }]
