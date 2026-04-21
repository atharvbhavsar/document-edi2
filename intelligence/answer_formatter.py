import re
import logging

logger = logging.getLogger(__name__)


class AnswerFormatter:
    """Formats and extracts clean answers from LLM responses based on query type."""
    
    @staticmethod
    def format_numeric_answer(raw_response: str) -> str:
        """
        Extract clean numeric answer from verbose LLM output.
        Handles various patterns the LLM might return.
        """
        # Try to find "Answer: " pattern first
        answer_match = re.search(r'Answer\s*:\s*([^\n]+)', raw_response, re.IGNORECASE)
        if answer_match:
            answer = answer_match.group(1).strip()
            # Clean up common artifacts
            answer = re.sub(r'[^0-9.,\-$€¥%\s].*$', '', answer)  # Remove explanation after number
            if answer:
                return answer
        
        # Look for currency amounts
        currency_match = re.search(r'[\$€¥][\d.,]+(?:\s*(?:million|billion|trillion|k|thousand|m))?', raw_response, re.IGNORECASE)
        if currency_match:
            return currency_match.group(0).strip()
        
        # Look for percentage
        percent_match = re.search(r'\d+(?:\.\d+)?%', raw_response)
        if percent_match:
            return percent_match.group(0)
        
        # Look for large numbers
        number_match = re.search(r'\d+(?:,\d{3})*(?:\.\d+)?(?:\s*(?:million|billion|trillion|thousand|k))?', raw_response)
        if number_match:
            return number_match.group(0).strip()
        
        # If nothing found, return original (fallback)
        return raw_response.split('\n')[0][:200]
    
    @staticmethod
    def extract_source(raw_response: str) -> str:
        """Extract source information from response."""
        # Look for "Source: " pattern
        source_match = re.search(r'Source\s*:\s*([^\n]+)', raw_response, re.IGNORECASE)
        if source_match:
            return source_match.group(1).strip()
        
        # Look for [Pages: X] pattern
        pages_match = re.search(r'\[Pages?\s*:\s*([^\]]+)\]', raw_response)
        if pages_match:
            return f"Page {pages_match.group(1)}"
        
        return "Source not specified"
    
    @staticmethod
    def clean_response(raw_response: str, requires_numeric: bool = False) -> str:
        """
        Clean up LLM response based on query type.
        """
        if requires_numeric:
            # For numeric queries, extract just the answer
            return AnswerFormatter.format_numeric_answer(raw_response)
        else:
            # For regular queries, keep the response but ensure Sources section exists
            if "Source:" not in raw_response and "source:" not in raw_response.lower():
                # Add sources if missing
                source_info = AnswerFormatter.extract_source(raw_response)
                if source_info != "Source not specified":
                    raw_response += f"\n\nSources: {source_info}"
            return raw_response
