"""
image_captioner.py — Deep Visual Understanding
-------------------------------------------------
Uses TWO models to understand images:
  1. BLIP Captioning (generates description)
  2. BLIP VQA (answers specific questions about the image)

For flowcharts, diagrams, and architecture images, VQA mode asks:
  - "What type of diagram is this?"
  - "What are the main components?"
  - "What is the process or flow shown?"

This gives the text-only LLM enough context to EXPLAIN diagrams.
Runs 100% locally on CPU. No API key needed.
"""

import logging
import os
import re
from typing import Optional, List

from PIL import Image

logger = logging.getLogger(__name__)

# ── Lazy-loaded singletons ──────────────────────────────────────────────────
_caption_processor = None
_caption_model = None
_vqa_processor = None
_vqa_model = None
_caption_loaded = False
_vqa_loaded = False
_caption_failed = False
_vqa_failed = False

CAPTION_MODEL = "Salesforce/blip-image-captioning-base"
VQA_MODEL = "Salesforce/blip-vqa-base"

# Questions to ask every diagram/image for deep understanding
VQA_QUESTIONS = [
    "What type of diagram or image is this?",
    "What are the main components or elements shown?",
    "What is the process or flow shown in this image?",
    "What text or labels are visible?",
]


def _load_caption_model():
    """Lazy-load BLIP captioning model (~1.8GB download, once)."""
    global _caption_processor, _caption_model, _caption_loaded, _caption_failed
    if _caption_loaded or _caption_failed:
        return
    try:
        import torch
        from transformers import BlipProcessor, BlipForConditionalGeneration

        logger.info(f"Loading BLIP captioning model: {CAPTION_MODEL} ...")
        _caption_processor = BlipProcessor.from_pretrained(CAPTION_MODEL)
        _caption_model = BlipForConditionalGeneration.from_pretrained(CAPTION_MODEL)
        _caption_model.eval()
        _caption_loaded = True
        logger.info("BLIP captioning model loaded successfully.")
    except Exception as e:
        _caption_failed = True
        logger.warning(f"BLIP caption model failed to load: {e}")


def _load_vqa_model():
    """Lazy-load BLIP VQA model (~990MB download, once)."""
    global _vqa_processor, _vqa_model, _vqa_loaded, _vqa_failed
    if _vqa_loaded or _vqa_failed:
        return
    try:
        import torch
        from transformers import BlipProcessor, BlipForQuestionAnswering

        logger.info(f"Loading BLIP VQA model: {VQA_MODEL} ...")
        _vqa_processor = BlipProcessor.from_pretrained(VQA_MODEL)
        _vqa_model = BlipForQuestionAnswering.from_pretrained(VQA_MODEL)
        _vqa_model.eval()
        _vqa_loaded = True
        logger.info("BLIP VQA model loaded successfully.")
    except Exception as e:
        _vqa_failed = True
        logger.warning(f"BLIP VQA model failed to load: {e}")


def _generate_caption(img: Image.Image, prompt: str = "") -> str:
    """Generate a single caption using BLIP."""
    _load_caption_model()
    if not _caption_loaded:
        return ""
    try:
        import torch
        if prompt:
            inputs = _caption_processor(img, text=prompt, return_tensors="pt")
        else:
            inputs = _caption_processor(img, return_tensors="pt")

        with torch.no_grad():
            output = _caption_model.generate(
                **inputs, max_new_tokens=100, num_beams=3, early_stopping=True
            )
        return _caption_processor.decode(output[0], skip_special_tokens=True).strip()
    except Exception as e:
        logger.debug(f"Caption generation error: {e}")
        return ""


def _ask_vqa(img: Image.Image, question: str) -> str:
    """Ask a question about an image using BLIP VQA."""
    _load_vqa_model()
    if not _vqa_loaded:
        return ""
    try:
        import torch
        inputs = _vqa_processor(img, question, return_tensors="pt")
        with torch.no_grad():
            output = _vqa_model.generate(**inputs, max_new_tokens=50)
        return _vqa_processor.decode(output[0], skip_special_tokens=True).strip()
    except Exception as e:
        logger.debug(f"VQA error for '{question}': {e}")
        return ""


def caption_image(image_path: str, context_hint: str = "") -> str:
    """
    Generate a DEEP understanding of an image.

    Combines:
      1. BLIP caption (general description)
      2. BLIP caption with context prompt (guided description)
      3. BLIP VQA answers (specific questions about components, flow, labels)

    Returns a rich text description that a text-only LLM can use.
    """
    try:
        img = Image.open(image_path).convert("RGB")
    except Exception as e:
        logger.debug(f"Cannot open image {image_path}: {e}")
        return ""

    parts = []

    # ── 1. General caption ──
    general = _generate_caption(img)
    if general and len(general) > 5:
        parts.append(f"Description: {general}")

    # ── 2. Context-guided caption ──
    if context_hint and len(context_hint) > 5:
        guided = _generate_caption(img, prompt=context_hint[:60])
        if guided and guided != general and len(guided) > 5:
            parts.append(f"Context: {guided}")

    # ── 3. VQA — ask specific questions ──
    vqa_results = []
    for q in VQA_QUESTIONS:
        answer = _ask_vqa(img, q)
        if answer and len(answer) > 1 and answer.lower() not in ("yes", "no", "unknown"):
            vqa_results.append(f"Q: {q} → {answer}")

    if vqa_results:
        parts.append("Visual analysis:\n" + "\n".join(vqa_results))

    result = "\n".join(parts) if parts else ""
    if result:
        logger.info(f"  [CAPTION] {os.path.basename(image_path)}: {result[:100]}...")
    return result


def caption_image_simple(image_path: str) -> str:
    """Quick single-caption fallback (used for page thumbnails)."""
    try:
        img = Image.open(image_path).convert("RGB")
        return _generate_caption(img)
    except Exception:
        return ""


def detect_figure_label(text: str) -> Optional[str]:
    """
    Detect figure labels like "Fig 1", "Figure 2.3", "Fig. 5-1" from surrounding text.

    Returns normalized label like "fig_1" or "fig_2.3", or None.
    """
    if not text:
        return None

    # Match patterns: Fig 1, Figure 2, Fig. 3-1, Figure 2.3, etc.
    patterns = [
        r'(?:fig(?:ure)?\.?\s*)(\d+(?:[.\-]\d+)?)',
        r'(?:diagram\.?\s*)(\d+(?:[.\-]\d+)?)',
        r'(?:chart\.?\s*)(\d+(?:[.\-]\d+)?)',
        r'(?:table\.?\s*)(\d+(?:[.\-]\d+)?)',
    ]

    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            num = match.group(1)
            prefix = "fig"
            if "table" in text.lower():
                prefix = "table"
            elif "diagram" in text.lower():
                prefix = "diagram"
            elif "chart" in text.lower():
                prefix = "chart"
            label = f"{prefix}_{num}".replace("-", "_")
            return label

    return None
