import logging
import json
from generation.groq_chat import ChatGroq

logger = logging.getLogger(__name__)

class QueryAnalyzer:
    """Understands user intent before retrieval."""
    
    def __init__(self):
        self.llm = ChatGroq()

    def analyze_query(self, query: str, conversation_history: list = None) -> dict:
        """
        Analyzes the given query to determine factual status, needed entities, 
        and whether it's a multi-doc comparison.
        """
        system_prompt = (
            "You are a Query Analyzer for an enterprise document intelligence system. "
            "Analyze the given user query and determine its intent.\n"
            "Return ONLY a valid JSON object with the following structure:\n"
            "{\n"
            "  \"query_type\": \"factual | comparison | summary | multi_doc\",\n"
            "  \"entities_to_search\": [\"entity1\", \"entity2\"],\n"
            "  \"requires_multi_doc\": true/false\n"
            "}\n"
            "No markdown. Just the JSON."
        )
        
        user_msg = f"User Query: {query}"
        
        try:
            response = self.llm.call_api(query=query, system_prompt=system_prompt, user_message=user_msg)
            
            if "```json" in response:
                response = response.split("```json")[1].split("```")[0]
            elif "```" in response:
                response = response.split("```")[1].split("```")[0]
                
            return json.loads(response.strip())
        except Exception as e:
            logger.error(f"Failed to analyze query: {e}. Falling back.")
            return {
                "query_type": "factual",
                "entities_to_search": [query],
                "requires_multi_doc": False
            }
