import logging
import os
from typing import List

from PIL import Image
from dotenv import load_dotenv

from ingestion.parsers.base_parser_pdf import BaseParserPDF

load_dotenv()
logger = logging.getLogger(__name__)


class ChandraOCRParser(BaseParserPDF):
    """
    Hugging Face OCR wrapper for "Chandra" style OCR models.

    Notes:
    - Model id is configurable via CHANDRA_OCR_MODEL.
    - For scanned PDFs, each page is converted to an image and OCR is applied page-by-page.
    - If the environment lacks PDF rasterization dependencies, caller should fall back to LlamaParse.
    """

    def __init__(self, model_id: str | None = None):
        self.model_id = model_id or os.getenv("CHANDRA_OCR_MODEL", "")
        if not self.model_id:
            raise ValueError("CHANDRA_OCR_MODEL is not set")

        self._ocr_pipeline = None

    def _get_pipeline(self):
        if self._ocr_pipeline is None:
            from transformers import pipeline

            logger.info(f"Loading Chandra OCR model from Hugging Face: {self.model_id}")
            self._ocr_pipeline = pipeline(
                task="image-to-text",
                model=self.model_id,
            )
        return self._ocr_pipeline

    def _ocr_image(self, image: Image.Image) -> str:
        ocr = self._get_pipeline()
        result = ocr(image)
        if not result:
            return ""

        first = result[0]
        if isinstance(first, dict):
            return (first.get("generated_text") or first.get("text") or "").strip()

        return str(first).strip()

    async def get_text_from_pdf(self, file_path: str):
        try:
            from pdf2image import convert_from_path
        except Exception as exc:
            raise RuntimeError(
                "pdf2image is required for Chandra PDF OCR. Install pdf2image and Poppler."
            ) from exc

        pages: List[Image.Image] = convert_from_path(file_path)
        if not pages:
            return ""

        page_texts: List[str] = []
        for idx, page in enumerate(pages, start=1):
            extracted = self._ocr_image(page)
            page_texts.append(f"[Page {idx}]\n{extracted}")

        return "\n\n---\n\n".join(page_texts)

    async def parse_file(self, file_path: str):
        return await self.get_text_from_pdf(file_path)

    def parse_image(self, file_path: str):
        image = Image.open(file_path).convert("RGB")
        return self._ocr_image(image)
