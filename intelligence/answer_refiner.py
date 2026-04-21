import logging
import json
from generation.groq_chat import ChatGroq

logger = logging.getLogger(__name__)

class AnswerRefiner:
    """Post-processes LLM output to validate citations and confidence."""
    
    def __init__(self):
        self.llm = ChatGroq()

    def refine_answer(self, raw_answer: str, context_chunks: list) -> dict:
        """
        Takes the raw LLM output, validates it against context, 
        and extracts a separate confidence score.
        """
        system_prompt = (
             "You are an Answer Refiner. Given an AI's response and its underlying context chunks, "
             "assign a confidence score (0.0 to 1.0) on how grounded the result is in the context. "
             "Does it make claims unsupported by the context? If yes, adjust the refined_answer to state what the context ACTUALLY says.\n"
             "CRITICAL: If the original answer contains any Markdown tables (`|---|`), bulleted lists, structured constraints, or code snippets, YOU MUST PRESERVE THEM EXACTLY IN YOUR REFINED ANSWER. DO NOT summarize tabular data into conversational paragraphs.\n"
             "FORMATTING: NEVER use literal HTML `<br>` tags. For new lines, use standard Markdown line breaks (double newlines). Ensure tables are correctly aligned and formatted according to GitHub Flavored Markdown (GFM).\n"
             "CITATIONS REQUIREMENT: Every factual claim MUST have an inline citation. "
             "FORMAT: Use `[Page X](#page-X-DOCID)` where X is the page number and DOCID is the exact Source ID string from the provided context. "
             "Example: if Source ID is '123-abc' and page is 5, use `[Page 5](#page-5-123-abc)`. This is essential for the previewer to open the correct file.\n"
             "Return ONLY a JSON:\n"
             "{\n"
             "  \"refined_answer\": \"The cleaned string preserving all original markdown formatting, tables, and embedding inline [Page X](#page-X-DOCID) citations, with NO literal <br> tags.\",\n"
             "  \"confidence\": 0.95,\n"
             "  \"valid_citations\": [\"Source ID 1\", \"Source ID 2\"]\n"
             "}\n"
             "No markdown wrapping for the JSON output. Just pure JSON starting with {."
        )
        
        context_preview = "\n".join([
            f"Source ID: {str(getattr(c, 'document_id', 'unknown'))} | Document: {getattr(c, 'document_name', 'unknown')} | Page: {getattr(c, 'page_number', '?')}\nContent: {c.text}\n---" 
            for c in context_chunks
        ])
        
        user_msg = f"Original Answer:\n{raw_answer}\n\nContext Provided:\n{context_preview}"
        
        try:
            response = self.llm.call_api(query="", system_prompt=system_prompt, user_message=user_msg)
            
            # 1. Extract JSON from potential markdown wrappers
            if "```json" in response:
                response = response.split("```json")[1].split("```")[0]
            elif "```" in response:
                response = response.split("```")[1].split("```")[0]
            
            clean_response = response.strip()
            
            # 2. Fix common LLM JSON escaping issues
            # Replace single backslashes not followed by valid escape chars
            import re
            # This is a basic attempt to fix unescaped control chars, but we EXCLUDE \n and \r
            # so we don't destroy Markdown tables!
            clean_response = re.sub(r'[\x00-\x09\x0B-\x0C\x0E-\x1F\x7F]', '', clean_response)
                
            return json.loads(clean_response, strict=False)
        except Exception as e:
            logger.error(f"AnswerRefiner JSON parsing failed! Raw string was: {clean_response}")
            logger.error(f"AnswerRefiner Error details: {e}")
            return {
                "refined_answer": raw_answer,
                "confidence": 0.5,
                "valid_citations": []
            }
