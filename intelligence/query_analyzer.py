import logging
import json
import re

logger = logging.getLogger(__name__)

class QueryAnalyzer:
    """Fast, regex-based query intent analyzer (NO LLM CALLS)."""
    
    def __init__(self):
        # Patterns for numeric queries
        self.numeric_patterns = [
            r'\b(highest|lowest|max|maximum|minimum|min|greatest|least)\b',
            r'\b(total|sum|how many|count|number of|quantity)\b',
            r'\b(revenue|profit|loss|earnings|income|sales|amount|price|cost|fee|rate|percentage|%)\b',
            r'\b(top \d+|bottom \d+|rank|ranking)\b',
            r'\b(average|mean|median|std|standard deviation)\b',
            r'\b(compare|difference|vs\.?|between)\b.*\b(and|or)\b',
            r'\$\d+|^\d+',  # explicit numbers
        ]
        
        # Patterns for comparison queries
        self.comparison_patterns = [
            r'\b(compare|difference|vs\.?|contrast|versus|between)\b',
            r'\b(similar|same|different)\b',
            r'\b(both|either|either of)\b',
        ]
        
        # Patterns for summary queries
        self.summary_patterns = [
            r'\b(summarize|summary|overview|brief|what is|tell me about|explain|describe)\b',
            r'\b(gist|key points|main idea)\b',
        ]

    def analyze_query(self, query: str, conversation_history: list = None) -> dict:
        """
        Fast regex-based query analysis (microseconds, not milliseconds).
        """
        query_lower = query.lower()
        
        # Detect numeric query
        requires_numeric = any(re.search(pattern, query_lower) for pattern in self.numeric_patterns)
        
        # Detect comparison
        is_comparison = any(re.search(pattern, query_lower) for pattern in self.comparison_patterns)
        
        # Detect summary
        is_summary = any(re.search(pattern, query_lower) for pattern in self.summary_patterns)
        
        # Determine query type
        if is_comparison:
            query_type = "comparison"
        elif is_summary:
            query_type = "summary"
        else:
            query_type = "factual"
        
        # Check if multi-doc comparison is needed
        requires_multi_doc = is_comparison
        
        logger.debug(f"Query analysis: numeric={requires_numeric}, comparison={is_comparison}, summary={is_summary}")
        
        return {
            "query_type": query_type,
            "entities_to_search": [query],
            "requires_multi_doc": requires_multi_doc,
            "requires_numeric": requires_numeric
        }
