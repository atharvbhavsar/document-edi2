"""
gemini_llm.py
-------------
FREE LLM using Google Gemini API.
- Free tier: 15 RPM, 1M TPM, 1500 RPD (no credit card needed!)
- Model: gemini-2.0-flash (fast, powerful, great for R&D tasks)
- Get your key at: https://aistudio.google.com/app/apikey
"""

import logging
import os
from typing import List, Dict, Optional

from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

MODEL_NAME = "gemini-1.5-flash"


def _get_client():
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or "your_gemini" in api_key:
        raise EnvironmentError(
            "GEMINI_API_KEY not set. Get a free key at https://aistudio.google.com/app/apikey"
        )
    return genai.Client(api_key=api_key)


class GeminiLLM:
    """Wrapper around Google Gemini for R&D document Q&A."""

    def __init__(self, model_name: str = MODEL_NAME):
        self.model_name = model_name
        logger.info(f"Gemini LLM configured: {model_name}")

    def answer_question(self,
                        question: str,
                        context_chunks: List[Dict],
                        conversation_history: Optional[List[Dict]] = None) -> str:
        """
        Generate an R&D answer grounded in the retrieved context chunks.

        context_chunks: list of {text, doc_name, page_number, chunk_type, score}
        conversation_history: list of {role: 'user'|'model', content: str}
        """
        # Build context block
        context_parts = []
        for i, chunk in enumerate(context_chunks, 1):
            doc_name = chunk.get("doc_name", "Unknown Document")
            page = chunk.get("page_number", "?")
            ctype = chunk.get("chunk_type", "text")
            text = chunk.get("text", "")
            context_parts.append(
                f"[Source {i}] Document: '{doc_name}' | Page: {page} | Type: {ctype}\n{text}"
            )

        context_block = "\n\n---\n\n".join(context_parts)

        # Build history string
        history_str = ""
        if conversation_history:
            history_lines = []
            for msg in conversation_history[-6:]:  # Last 3 exchanges
                role = "User" if msg["role"] == "user" else "Assistant"
                history_lines.append(f"{role}: {msg['content']}")
            history_str = "\n".join(history_lines)

        prompt = f"""You are an expert R&D document analyst. Your job is to answer questions about technical documents precisely and completely.

IMPORTANT RULES:
1. Base your answer ONLY on the provided document excerpts below.
2. If the answer is in a table, reproduce the relevant table rows in your response.
3. Always cite your sources like: [Source 1, Page 5] or [Source 2, Page 12].
4. If the information is NOT found in the documents, say: "I could not find this information in the uploaded documents."
5. For comparison questions, organize your answer with clear headers per document.
6. Be precise and comprehensive. This is for R&D purposes.

{f"CONVERSATION HISTORY (for context):{chr(10)}{history_str}{chr(10)}" if history_str else ""}

DOCUMENT EXCERPTS:
{context_block}

USER QUESTION: {question}

ANSWER:"""

        try:
            client = _get_client()
            response = client.models.generate_content(model=self.model_name, contents=prompt)
            return response.text.strip()
        except Exception as e:
            logger.error(f"Gemini API error: {e}")
            return f"LLM error: {str(e)}"

    def compare_documents(self,
                          question: str,
                          doc_contexts: Dict[str, List[Dict]]) -> str:
        """
        Generate a structured comparison across multiple documents.
        doc_contexts: {doc_name: [chunks...]}
        """
        doc_blocks = []
        for doc_name, chunks in doc_contexts.items():
            excerpts = "\n\n".join(
                f"[Page {c.get('page_number','?')}] {c['text']}" for c in chunks[:5]
            )
            doc_blocks.append(f"=== {doc_name} ===\n{excerpts}")

        all_content = "\n\n".join(doc_blocks)

        prompt = f"""You are an expert R&D document comparison analyst.

Compare the following documents based on the user's question. Structure your response with:
1. **Summary per document** (key relevant points from each)
2. **Key Similarities**
3. **Key Differences**
4. **Conclusions / Recommendations**

Use bullet points. Cite page numbers where possible like [Page 5].
If a topic is not covered in a document, explicitly state "Not covered in [Document Name]".

DOCUMENTS:
{all_content}

COMPARISON QUESTION: {question}

STRUCTURED COMPARISON:"""

        try:
            client = _get_client()
            response = client.models.generate_content(model=self.model_name, contents=prompt)
            return response.text.strip()
        except Exception as e:
            logger.error(f"Gemini compare error: {e}")
            return f"Comparison error: {str(e)}"

    def summarize_document(self, chunks: List[Dict], doc_name: str) -> str:
        """Generate a comprehensive summary of a document."""
        # Use top 15 chunks spread across the document
        excerpts = "\n\n".join(
            f"[Page {c.get('page_number','?')}] {c['text'][:500]}" for c in chunks[:15]
        )

        prompt = f"""Provide a comprehensive summary of the document '{doc_name}'.

Structure the summary as:
1. **Document Overview** (what is this document about?)
2. **Key Topics Covered** (main sections/themes)
3. **Important Data & Findings** (key numbers, results, conclusions)
4. **Tables & Technical Data** (if any important tables exist)

DOCUMENT EXCERPTS:
{excerpts}

SUMMARY:"""

        try:
            client = _get_client()
            response = client.models.generate_content(model=self.model_name, contents=prompt)
            return response.text.strip()
        except Exception as e:
            logger.error(f"Gemini summarize error: {e}")
            return f"Summary error: {str(e)}"
