"""
cohere_llm.py
-------------
Cohere integration for R&D document analysis.
Great for processing long context documents.
Get your free API key at: https://dashboard.cohere.com/api-keys
"""

import logging
import os
from typing import List, Dict, Optional

import cohere

logger = logging.getLogger(__name__)

# Recommended models: "command-r-plus-08-2024" or "command-r-08-2024"
MODEL_NAME = "command-r-plus-08-2024"

def _get_client():
    api_key = os.getenv("COHERE_API_KEY")
    if not api_key or "your_cohere" in api_key:
        raise EnvironmentError(
            "COHERE_API_KEY not set. Get a free key at https://dashboard.cohere.com/api-keys"
        )
    return cohere.Client(api_key=api_key)

class CohereLLM:
    """Wrapper around Cohere for R&D document Q&A."""

    def __init__(self, model_name: str = MODEL_NAME):
        self.model_name = model_name
        logger.info(f"Cohere LLM configured: {model_name}")

    def answer_question(self,
                        question: str,
                        context_chunks: List[Dict],
                        conversation_history: Optional[List[Dict]] = None) -> str:
        """
        Generate an R&D answer grounded in the retrieved context chunks using Cohere's RAG capabilities.
        """
        try:
            client = _get_client()

            # Format documents for Cohere — include chunk type and vision status
            documents = []
            for i, chunk in enumerate(context_chunks):
                doc_name = chunk.get("doc_name", "Unknown Document")
                page = chunk.get("page_number", "?")
                ctype = chunk.get("chunk_type", "text")
                text = chunk.get("text", "")

                # Detect if this chunk has been enriched by Gemini Vision
                has_vision = "[GEMINI VISION ANALYSIS" in text

                if has_vision:
                    type_label = "🔍 VISION ANALYSIS"
                else:
                    type_label = {"text": "Text", "table": "Table", "page_image": "Page Image", "embedded_image": "Figure/Diagram"}.get(ctype, ctype)

                documents.append({
                    "title": f"[{type_label}] {doc_name} (Page {page})",
                    "snippet": text
                })

            # Format history
            chat_history = []
            if conversation_history:
                for msg in conversation_history[-6:]:
                    role = "USER" if msg["role"] == "user" else "CHATBOT"
                    chat_history.append({"role": role, "message": msg["content"]})

            preamble = (
                "You are an expert R&D document analyst with deep understanding of technical diagrams, "
                "system architectures, flowcharts, and academic documents.\n\n"
                "YOUR CAPABILITIES:\n"
                "- You receive text chunks, table data, AND visual analysis of diagrams/figures.\n"
                "- Sources marked [🔍 VISION ANALYSIS] contain DETAILED analysis from Gemini Vision — "
                "these are the MOST IMPORTANT sources for understanding diagrams. They contain step-by-step "
                "breakdowns of what the AI actually SAW in each image: components, arrows, flow, labels.\n"
                "- Sources marked [Figure/Diagram] or [Page Image] contain BLIP AI captions and VQA analysis.\n"
                "- Use ALL of these visual descriptions together to give comprehensive explanations.\n\n"
                "STRICT RULES:\n"
                "1. ALWAYS base your answer on the provided documents. Never guess.\n"
                "2. When a [🔍 VISION ANALYSIS] source is present, use it as your PRIMARY source "
                "   for explaining diagrams — it contains the most detailed visual understanding.\n"
                "3. When asked about a diagram, flowchart, or system architecture:\n"
                "   - Start with: 'The diagram on Page X shows...'\n"
                "   - Walk through it step-by-step using the vision analysis\n"
                "   - Describe every component, box, arrow, and connection visible\n"
                "   - Explain the overall flow and purpose\n"
                "4. NEVER say 'I cannot see the image' or 'no image available'.\n"
                "5. When asked about a full page, explain: (a) main topic, (b) key content, "
                "   (c) any diagrams/tables on that page, (d) brief summary.\n"
                "6. Always cite page numbers (e.g., 'as shown on Page 11').\n"
                "7. Structure answers with headers and bullet points for clarity.\n"
            )

            response = client.chat(
                message=question,
                model=self.model_name,
                documents=documents,
                chat_history=chat_history if chat_history else None,
                preamble=preamble,
                temperature=0.2
            )

            # Cohere automatically adds citations to the text if documents are provided
            return response.text.strip()

        except Exception as e:
            logger.error(f"Cohere API error: {e}")
            return f"LLM error: {str(e)}"

    def compare_documents(self,
                          question: str,
                          doc_contexts: Dict[str, List[Dict]]) -> str:
        """
        Generate a structured comparison across multiple documents.
        """
        try:
            client = _get_client()
            
            documents = []
            for doc_name, chunks in doc_contexts.items():
                excerpts = "\n\n".join(
                    f"[Page {c.get('page_number','?')}] {c['text']}" for c in chunks[:5]
                )
                documents.append({
                    "title": doc_name,
                    "snippet": excerpts
                })

            prompt = f"""Compare the documents based on the user's question. Structure your response with:
1. **Summary per document** (key relevant points from each)
2. **Key Similarities**
3. **Key Differences**
4. **Conclusions / Recommendations**

Use bullet points. Cite document names and page numbers.
COMPARISON QUESTION: {question}"""

            response = client.chat(
                message=prompt,
                model=self.model_name,
                documents=documents,
                temperature=0.2
            )
            return response.text.strip()
        except Exception as e:
            logger.error(f"Cohere compare error: {e}")
            return f"Comparison error: {str(e)}"

    def summarize_document(self, chunks: List[Dict], doc_name: str) -> str:
        """Generate a comprehensive summary of a document."""
        try:
            client = _get_client()
            
            # Use top 15 chunks spread across the document
            documents = []
            for chunk in chunks[:15]:
                documents.append({
                    "title": doc_name,
                    "snippet": f"[Page {chunk.get('page_number','?')}] {chunk['text'][:500]}"
                })

            prompt = f"""Provide a comprehensive summary of the document '{doc_name}'.
Structure the summary as:
1. **Document Overview** (what is this document about?)
2. **Key Topics Covered** (main sections/themes)
3. **Important Data & Findings** (key numbers, results, conclusions)
4. **Tables & Technical Data** (if any important tables exist)"""

            response = client.chat(
                message=prompt,
                model=self.model_name,
                documents=documents,
                temperature=0.2
            )
            return response.text.strip()
        except Exception as e:
            logger.error(f"Cohere summarize error: {e}")
            return f"Summary error: {str(e)}"
