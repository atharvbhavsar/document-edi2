import logging

logger = logging.getLogger(__name__)

class MultiDocReasoner:
    """Reasons across multiple documents."""
    
    def synthesize_multi_doc_answer(self, query: str, contexts_by_doc: dict) -> list:
        """
        Merge contexts from multiple documents efficiently.
        Returns a flat list of prioritized chunks.
        """
        logger.info("Merging multi-doc contexts")
        merged = []
        for doc_id, contexts in contexts_by_doc.items():
            merged.extend(contexts)
            
        merged.sort(key=lambda c: getattr(c, 'score', 0), reverse=True)
        return merged[:15]
