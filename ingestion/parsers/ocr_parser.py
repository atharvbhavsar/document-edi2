import pytesseract
import cv2
import numpy as np
from typing import List
import logging
from ingestion.parsers.text_block import TextBlock
from ingestion.preprocessing.image_processor import ImageProcessor

import logging
from ingestion.parsers.text_block import TextBlock
from ingestion.preprocessing.image_processor import ImageProcessor

# Explicitly set Tesseract path for Windows environments
pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

logger = logging.getLogger(__name__)

class OCRParser:
    """Tesseract-based OCR with coordinate extraction."""
    
    def extract_text_with_coords(self, images: List[np.ndarray]) -> List[TextBlock]:
        logger.info(f"Running OCR on {len(images)} images")
        
        all_blocks = []
        for i, img in enumerate(images):
            page_number = i + 1
            
            data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
            
            n_boxes = len(data['text'])
            for j in range(n_boxes):
                if int(data['conf'][j]) > 0 and data['text'][j].strip() != '':
                    x, y, w, h = data['left'][j], data['top'][j], data['width'][j], data['height'][j]
                    text = data['text'][j]
                    conf = float(data['conf'][j])
                    
                    block = TextBlock(
                        text=text,
                        bbox=[x, y, x + w, y + h],
                        confidence=conf,
                        page_number=page_number
                    )
                    all_blocks.append(block)
                    
        return all_blocks

    def extract_tables(self, images: List[np.ndarray]):
        # Implementation to locate and extract tables
        # Skipping complex morphology operations for now
        return []

    def get_text_from_pdf(self, file_path: str) -> str:
        """Interface compliance: Extract clean text directly using the OCR pipeline."""
        images = ImageProcessor.preprocess_pipeline(file_path)
        blocks = self.extract_text_with_coords(images)
        
        # We would ideally reconstruct paragraphs based on Y-coordinates
        # A simple join works as a fallback
        return " ".join([b.text for b in blocks])
