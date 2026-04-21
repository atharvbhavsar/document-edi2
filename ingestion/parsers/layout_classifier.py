import logging
import json
from typing import List
from ingestion.parsers.text_block import TextBlock, StructuredBlock
from generation.groq_chat import ChatGroq

logger = logging.getLogger(__name__)

class LayoutClassifier:
    """Uses Groq LLM to classify text blocks into structural elements."""
    
    def __init__(self):
        self.llm = ChatGroq()
        
    def classify_blocks(self, text_blocks: List[TextBlock]) -> List[StructuredBlock]:
        if not text_blocks:
            return []
            
        logger.info(f"Classifying {len(text_blocks)} OCR blocks using LLM")
        
        structured_blocks = []
        batch_size = 20
        
        for i in range(0, len(text_blocks), batch_size):
            batch = text_blocks[i:i+batch_size]
            prompt = self._build_prompt(batch)
            
            try:
                response = self.llm.get_multiple_queries(prompt, 1)[0]
                
                if "```json" in response:
                    response = response.split("```json")[1].split("```")[0]
                elif "```" in response:
                    response = response.split("```")[1].split("```")[0]
                    
                classifications = json.loads(response.strip())
                
                for idx, cls_data in enumerate(classifications):
                    if idx < len(batch):
                        block = batch[idx]
                        structured_blocks.append(StructuredBlock(
                            type=cls_data.get("type", "paragraph"),
                            text=block.text,
                            page=block.page_number,
                            bbox=block.bbox,
                            confidence=block.confidence
                        ))
            except Exception as e:
                logger.error(f"Failed to classify batch: {e}")
                for block in batch:
                    structured_blocks.append(StructuredBlock(
                        type="paragraph",
                        text=block.text,
                        page=block.page_number,
                        bbox=block.bbox,
                        confidence=block.confidence
                    ))
                    
        return structured_blocks

    def _build_prompt(self, blocks: List[TextBlock]) -> str:
        prompt = (
            "You are a document structure analyzer. For each of the following text blocks, "
            "determine if it is a 'heading', 'paragraph', 'table_row', 'list_item', or 'page_number'.\n"
            "Respond ONLY with a valid JSON array of objects containing a 'type' key. Example: [{\"type\": \"heading\"}, ...]\n\n"
        )
        for i, block in enumerate(blocks):
            prompt += f"[{i}] Text: '{block.text}'\n"
            
        return prompt
