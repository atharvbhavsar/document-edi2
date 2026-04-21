import cv2
import numpy as np
from pdf2image import convert_from_path
from typing import List
import logging

logger = logging.getLogger(__name__)

class ImageProcessor:
    """Prepares documents/images for high-quality OCR extraction."""
    
    @staticmethod
    def pdf_to_images(file_path: str) -> List[np.ndarray]:
        logger.info(f"Converting PDF {file_path} to images...")
        pages = convert_from_path(file_path, dpi=300)
        return [np.array(page) for page in pages]

    @staticmethod
    def deskew(image: np.ndarray) -> np.ndarray:
        if len(image.shape) == 3:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray = image
            
        thresh = cv2.bitwise_not(cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1])
        coords = np.column_stack(np.where(thresh > 0))
        
        if len(coords) == 0:
            return image
            
        angle = cv2.minAreaRect(coords)[-1]
        
        if angle < -45:
            angle = -(90 + angle)
        else:
            angle = -angle
            
        if abs(angle) < 0.5:
             return image
             
        (h, w) = image.shape[:2]
        center = (w // 2, h // 2)
        M = cv2.getRotationMatrix2D(center, angle, 1.0)
        rotated = cv2.warpAffine(image, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        return rotated

    @staticmethod
    def enhance_contrast(image: np.ndarray) -> np.ndarray:
        lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
        l_channel, a, b = cv2.split(lab)
        
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
        cl = clahe.apply(l_channel)
        
        limg = cv2.merge((cl,a,b))
        return cv2.cvtColor(limg, cv2.COLOR_LAB2BGR)

    @staticmethod
    def preprocess_pipeline(file_path: str) -> List[np.ndarray]:
        logger.info(f"Starting image preprocess pipeline for {file_path}")
        
        if file_path.lower().endswith('.pdf'):
            images = ImageProcessor.pdf_to_images(file_path)
        else:
            img = cv2.imread(file_path)
            if img is None:
                raise ValueError(f"Could not read image at {file_path}")
            images = [img]
            
        processed_images = []
        for img in images:
            deskewed = ImageProcessor.deskew(img)
            enhanced = ImageProcessor.enhance_contrast(deskewed)
            processed_images.append(enhanced)
            
        return processed_images
