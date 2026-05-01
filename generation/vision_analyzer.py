"""
vision_analyzer.py — True Visual Intelligence
-----------------------------------------------
Uses Google Gemini Vision to ACTUALLY SEE and understand:
  - Flowcharts, UML diagrams, activity diagrams
  - System architecture diagrams
  - Tables embedded as images
  - Any visual content in documents

This is the KEY upgrade: instead of relying on weak BLIP captions,
we send the actual image to a multimodal LLM that can read arrows,
boxes, labels, and explain the full structure.

FREE tier: 15 requests/minute, no credit card needed.
Get key: https://aistudio.google.com/app/apikey
"""

import base64
import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)

# ─── Lazy-loaded Gemini client ────────────────────────────────────────────────
_model = None
_model_loaded = False
_model_failed = False


def _load_model():
    """Lazy-load Gemini Vision model."""
    global _model, _model_loaded, _model_failed
    if _model_loaded or _model_failed:
        return

    api_key = os.getenv("GEMINI_API_KEY", "")
    if not api_key or api_key.startswith("AIzaSy..."):
        _model_failed = True
        logger.warning("GEMINI_API_KEY not set. Vision analysis disabled.")
        return

    try:
        import google.generativeai as genai
        genai.configure(api_key=api_key)
        _model = genai.GenerativeModel("gemini-flash-latest")
        _model_loaded = True
        logger.info("Gemini Vision model loaded (gemini-flash-latest)")
    except Exception as e:
        _model_failed = True
        logger.error(f"Failed to load Gemini Vision: {e}")


def analyze_image_for_ingestion(image_path: str,
                                context_text: str = "") -> Optional[str]:
    """
    Deep visual analysis for PDF ingestion pipeline.
    Runs ONCE per image at upload time. Result is stored in ChromaDB.

    This function is optimized for understanding:
      - Complex flowcharts and activity diagrams
      - UML diagrams (class, sequence, use case)
      - System architecture diagrams
      - Data flow diagrams
      - Network topology diagrams
      - Tables rendered as images
      - Charts and graphs
      - Handwritten notes and whiteboard photos
      - Technical schematics
    """
    _load_model()
    if not _model_loaded:
        return None

    if not os.path.exists(image_path):
        return None

    try:
        import google.generativeai as genai
        from PIL import Image

        img = Image.open(image_path).convert("RGB")

        ctx = f"\nCONTEXT FROM THE SAME PAGE:\n{context_text[:600]}\n" if context_text else ""

        prompt = (
            "You are an expert technical document analyst. Study this image carefully and provide "
            "a comprehensive, structured analysis.\n"
            f"{ctx}\n"
            "ANALYSIS INSTRUCTIONS:\n\n"
            "1. VISUAL TYPE: What kind of visual is this?\n"
            "   (flowchart / UML class diagram / sequence diagram / system architecture / "
            "ER diagram / data flow / network diagram / bar chart / pie chart / table / "
            "screenshot / photo / handwritten note / mathematical formula / other)\n\n"
            "2. COMPLETE TEXT EXTRACTION: List EVERY piece of text visible in the image.\n"
            "   - All box/node labels\n"
            "   - All arrow labels\n"
            "   - All axis labels and data values\n"
            "   - All headings and annotations\n\n"
            "3. STRUCTURE & FLOW: Describe the structure in detail:\n"
            "   - For flowcharts: trace each path from start to end, decision points, branches\n"
            "   - For UML: describe each class, method, relationship, multiplicity\n"
            "   - For architecture: describe each layer, service, component and how they connect\n"
            "   - For charts: describe trends, peaks, data patterns, key insights\n"
            "   - For tables: describe columns, rows, and the key data\n\n"
            "4. RELATIONSHIPS: Explain how elements connect:\n"
            "   - Arrow directions and what they represent (data flow, control, dependency)\n"
            "   - Parent-child relationships\n"
            "   - Input → Process → Output sequences\n\n"
            "5. PURPOSE: What is the main message or purpose of this visual?\n"
            "   What would a reader learn from this diagram?\n\n"
            "Be thorough and precise. Use the exact text/labels visible in the image."
        )

        response = _model.generate_content(
            [prompt, img],
            generation_config=genai.types.GenerationConfig(
                temperature=0.1,       # low = precise and factual
                max_output_tokens=2000, # more room for complex diagrams
            )
        )

        result = response.text.strip()
        logger.info(f"  [VISION-INGEST] {os.path.basename(image_path)}: {result[:100]}...")
        return result

    except Exception as e:
        logger.warning(f"  [VISION-INGEST] Failed on {os.path.basename(image_path)}: {e}")
        return None


def analyze_image(image_path: str, user_question: str = "",
                  context_text: str = "") -> Optional[str]:
    """
    Send an image to Gemini Vision for deep understanding.

    Args:
        image_path: Absolute path to the image file.
        user_question: What the user is asking about the image.
        context_text: Surrounding text from the same page (helps Gemini understand).

    Returns:
        Detailed explanation string, or None if vision is unavailable.
    """
    _load_model()
    if not _model_loaded:
        return None

    if not os.path.exists(image_path):
        logger.warning(f"Image not found: {image_path}")
        return None

    try:
        import google.generativeai as genai
        from PIL import Image

        # Open and prepare the image
        img = Image.open(image_path).convert("RGB")

        # Build a strong prompt based on what the user asked
        if user_question:
            prompt = _build_prompt(user_question, context_text)
        else:
            prompt = _default_prompt(context_text)

        # Send to Gemini Vision
        response = _model.generate_content(
            [prompt, img],
            generation_config=genai.types.GenerationConfig(
                temperature=0.3,
                max_output_tokens=1500,
            )
        )

        result = response.text.strip()
        logger.info(f"  [VISION] Analyzed {os.path.basename(image_path)}: {result[:80]}...")
        return result

    except Exception as e:
        logger.error(f"Gemini Vision analysis failed for {image_path}: {e}")
        return None


def _build_prompt(user_question: str, context_text: str = "") -> str:
    """Build a targeted prompt based on the user's question."""
    base = (
        "You are an expert document analyst. Analyze this image from a technical document.\n\n"
        f"USER'S QUESTION: {user_question}\n\n"
    )

    if context_text:
        base += f"SURROUNDING TEXT FROM THE SAME PAGE:\n{context_text[:500]}\n\n"

    base += (
        "INSTRUCTIONS:\n"
        "1. If this is a diagram/flowchart/architecture:\n"
        "   - Identify the type (UML, flowchart, architecture, etc.)\n"
        "   - List ALL components/boxes/nodes visible\n"
        "   - Describe the flow: arrows, connections, data movement\n"
        "   - Explain each step in order\n"
        "2. If this is a table: extract and explain the data\n"
        "3. If this is a chart/graph: describe trends, axes, data points\n"
        "4. Answer the user's question directly using what you see\n"
        "5. Be specific — mention exact labels, text in boxes, arrow directions\n"
        "6. Structure your answer with bullet points and clear headings\n"
    )
    return base


def _default_prompt(context_text: str = "") -> str:
    """Default prompt for general image analysis."""
    prompt = (
        "Analyze this image from a technical document in detail.\n\n"
    )
    if context_text:
        prompt += f"CONTEXT FROM THE SAME PAGE:\n{context_text[:500]}\n\n"

    prompt += (
        "Provide:\n"
        "1. What type of visual is this? (diagram, flowchart, table, chart, photo, etc.)\n"
        "2. Describe ALL visible components, labels, and text\n"
        "3. If it shows a process/flow, explain each step in order\n"
        "4. If it shows architecture, explain each layer/component\n"
        "5. Summarize the key message this visual communicates\n"
    )
    return prompt


def is_vision_available() -> bool:
    """Check if Gemini Vision is configured and available."""
    _load_model()
    return _model_loaded
