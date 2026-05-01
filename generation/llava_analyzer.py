"""
llava_analyzer.py — Local Visual Intelligence via LLaVA (Ollama)
-----------------------------------------------------------------
Uses LLaVA (multimodal LLM) running locally through Ollama to understand:
  - Flowcharts, UML diagrams, activity diagrams
  - System architecture diagrams
  - Tables embedded as images
  - Any visual content in documents

Falls back to Gemini Vision API if Ollama/LLaVA is not running.

HOW TO INSTALL (one-time setup):
  1. Install Ollama: https://ollama.com/download
  2. Pull LLaVA: ollama pull llava
  3. Ollama runs automatically in background on port 11434

No GPU needed for small models — runs on CPU (slower but works).
"""

import base64
import logging
import os
from typing import Optional

import requests

logger = logging.getLogger(__name__)

OLLAMA_URL  = os.getenv("OLLAMA_URL", "http://localhost:11434")
LLAVA_MODEL = os.getenv("LLAVA_MODEL", "llava")
TIMEOUT_SEC = 120  # LLaVA on CPU can take 30-90 seconds


def is_llava_available() -> bool:
    """Check if Ollama is running and LLaVA model is available."""
    try:
        r = requests.get(f"{OLLAMA_URL}/api/tags", timeout=3)
        if r.status_code == 200:
            models = [m["name"] for m in r.json().get("models", [])]
            available = any("llava" in m.lower() for m in models)
            if available:
                logger.info(f"  [LLAVA] Ollama running, LLaVA available: {models}")
            return available
        return False
    except Exception:
        return False


def analyze_image_llava(image_path: str, user_question: str = "",
                        context_text: str = "") -> Optional[str]:
    """
    Send 1 image to LLaVA (via Ollama) for deep visual understanding.

    Args:
        image_path:    Absolute path to the image file.
        user_question: What the user is asking about the image.
        context_text:  Surrounding text from the same page (helps LLaVA understand context).

    Returns:
        Detailed explanation string, or None if LLaVA is unavailable.
    """
    if not os.path.exists(image_path):
        logger.warning(f"  [LLAVA] Image not found: {image_path}")
        return None

    try:
        # Encode image to base64
        with open(image_path, "rb") as f:
            img_b64 = base64.b64encode(f.read()).decode("utf-8")

        prompt = _build_prompt(user_question, context_text)

        payload = {
            "model": LLAVA_MODEL,
            "prompt": prompt,
            "images": [img_b64],
            "stream": False,
            "options": {
                "temperature": 0.2,
                "num_predict": 1000,
            }
        }

        logger.info(f"  [LLAVA] Sending {os.path.basename(image_path)} to LLaVA...")
        response = requests.post(
            f"{OLLAMA_URL}/api/generate",
            json=payload,
            timeout=TIMEOUT_SEC,
        )

        if response.status_code == 200:
            result = response.json().get("response", "").strip()
            logger.info(f"  [LLAVA] ✅ Analysis complete ({len(result)} chars): {result[:80]}...")
            return result
        else:
            logger.error(f"  [LLAVA] Error {response.status_code}: {response.text[:200]}")
            return None

    except requests.exceptions.ConnectionError:
        logger.warning("  [LLAVA] Ollama not reachable. Is it running? Try: ollama serve")
        return None
    except requests.exceptions.Timeout:
        logger.warning("  [LLAVA] LLaVA timed out (model may be loading). Try again.")
        return None
    except Exception as e:
        logger.error(f"  [LLAVA] Failed: {e}")
        return None


def _build_prompt(user_question: str = "", context_text: str = "") -> str:
    """Build targeted prompt for diagram/visual understanding."""

    if user_question:
        base = (
            f"You are an expert document analyst. Analyze this image carefully.\n\n"
            f"USER'S QUESTION: {user_question}\n\n"
        )
    else:
        base = "You are an expert document analyst. Analyze this image carefully.\n\n"

    if context_text:
        base += f"SURROUNDING TEXT FROM THE SAME PAGE (for context):\n{context_text[:500]}\n\n"

    base += (
        "INSTRUCTIONS:\n"
        "1. If this is a FLOWCHART or DIAGRAM:\n"
        "   - Identify all boxes, nodes, shapes and their labels\n"
        "   - Trace every arrow: what connects to what, in what direction\n"
        "   - Describe the overall flow step-by-step from start to end\n"
        "   - Explain what the diagram represents as a process or system\n"
        "2. If this is an ARCHITECTURE DIAGRAM:\n"
        "   - List every component/layer\n"
        "   - Describe how data or control flows between them\n"
        "3. If this is a TABLE: extract the headers and key values\n"
        "4. If this is a CHART/GRAPH: describe axes, trends, and key data\n"
        "5. Answer the user's question directly with specific details from the image\n"
        "6. Use bullet points and be specific — mention exact text labels in the image\n"
    )
    return base


def analyze_with_fallback(image_path: str, user_question: str = "",
                          context_text: str = "") -> Optional[str]:
    """
    PRIMARY: Try LLaVA (local, free, private).
    FALLBACK: Use Gemini Vision API if LLaVA fails.
    """
    # Try LLaVA first (local, no quota limits)
    if is_llava_available():
        result = analyze_image_llava(image_path, user_question, context_text)
        if result:
            return result
        logger.warning("  [LLAVA] Failed, falling back to Gemini Vision...")

    # Fallback to Gemini Vision
    from generation.vision_analyzer import analyze_image as gemini_analyze, is_vision_available
    if is_vision_available():
        logger.info("  [VISION] Using Gemini Vision as fallback...")
        return gemini_analyze(image_path, user_question, context_text)

    logger.warning("  [VISION] No vision model available (neither LLaVA nor Gemini).")
    return None
