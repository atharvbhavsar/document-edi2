from llama_parse import LlamaParse, ResultType
from dotenv import load_dotenv

import os
import logging
import hashlib

from ingestion.parsers.base_parser_pdf import BaseParserPDF

load_dotenv()
logger = logging.getLogger(__name__)


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class PdfParser(BaseParserPDF):

    def __init__(self, result_type: str = 'md', parsing_instructs: str = ""):
        self.result_type = result_type
        self.parsing_instructs = parsing_instructs

    async def get_text_from_pdf(self, file_path: str):
        return await self.parse_file(file_path)

    async def parse_file(self, file_path: str):
        logger.debug(f"Starting LlamaParse job for: {file_path}")
        parser = LlamaParse(
            api_key=os.getenv("LLAMA_CLOUD_API_KEY"),
            parsing_instruction=self.parsing_instructs,
            premium_mode=True,
            num_workers=4,
            verbose=True,
            show_progress=True,
            invalidate_cache=True,  # Force re-parse to avoid stale OCR results
            do_not_cache=True,  # Don't cache image files - they may need different OCR each time
            continuous_mode=True,
            skip_diagonal_text=False,
            do_not_unroll_columns=False,
            # CRITICAL: Enable OCR for image-based/scanned documents
            use_ocr=True,
            # Enhance table detection
            table_detection=True,
            table_structure_native=True,
        )

        if self.result_type.lower() == 'txt':
            parser.result_type = ResultType.TXT
        elif self.result_type.lower() == 'md':
            parser.result_type = ResultType.MD

        file_ext = file_path.split('.')[-1].lower()
        # Use hash of full path + timestamp to avoid cache issues with images
        cache_key = hashlib.md5(f"{file_path}_{os.path.getsize(file_path)}".encode()).hexdigest()[:12]
        new_file_name = f"parsed_{cache_key}_{os.path.basename(file_path).split('.')[0]}.{self.result_type.lower()}"
        parsed_file_path = os.path.join(PROJECT_ROOT, 'data', 'markdowns', new_file_name)

        if not os.path.exists(parsed_file_path):
            logger.info(f"Parsing {file_ext.upper()} document: {file_path}")
            try:
                documents = await parser.aload_data(file_path)

                all_text_parts = []
                for i, doc in enumerate(documents):
                    text = doc.text
                    # Clean up any corrupted metadata markers like [Page NaN]
                    text = text.replace('[Page NaN]', '[Page 1]')
                    text = text.replace('Page NaN', 'Page 1')
                    # Remove any non-UTF8 characters that could cause issues
                    text = text.encode('utf-8', errors='ignore').decode('utf-8', errors='ignore')
                    all_text_parts.append(text)

                full_text = "\n\n".join(all_text_parts)

                # Validate we got actual content
                if len(full_text.strip()) < 20:
                    logger.warning(f"Very little text extracted from {file_path} - image may be unclear or OCR may have failed")
                    full_text = f"[Content extracted from image - may require clearer image for better OCR results]\n\n{full_text}"

                logger.info(f"Extraction complete: {len(full_text)} characters.")

                os.makedirs(os.path.dirname(parsed_file_path), exist_ok=True)
                with open(parsed_file_path, "w", encoding="utf-8") as file:
                    file.write(full_text)
            except Exception as e:
                logger.error(f"LlamaParse failed: {e}")
                # Fallback: try to return the cached file if it exists
                import glob
                cached_files = glob.glob(os.path.join(PROJECT_ROOT, 'data', 'markdowns', f'*_{os.path.basename(file_path).split(".")[0]}.*'))
                if cached_files:
                    with open(cached_files[0], "r", encoding="utf-8") as f:
                        return f.read()
                raise

            return full_text
        else:
            logger.info(f"Using cached version: {parsed_file_path}")
            with open(parsed_file_path, "r", encoding="utf-8") as file:
                return file.read()