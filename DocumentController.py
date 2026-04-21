import logging
import uuid
import os
from uuid import UUID

from embeddings.Embeddings import Embeddings
from embeddings.LocalHFEmbeddings import LocalEmbeddings
from ingestion.chunking.Chunk import ChildChunk, ParentChunk, Document
from ingestion.parsers.llamaparse import PdfParser
from ingestion.splitters.text_splitter import TextSplitter
from ingestion.splitters.markdown_splitter import MarkdownTextParser
from ingestion.splitters.recursive_splitter import RecursiveTextSplitter
from ingestion.storage.storage import Storage
from ingestion.storage.supabase_storage import SupabaseStorage
from ingestion.chunking.Chunker import Chunker
from constants import CHILD_CHUNKS_INDEX_NAME, PARENTS_CHUNK_INDEX_NAME, DOCUMENT_INDEX_NAME
from query_translation.multi_query import MultiQueryTranslator
from query_translation.query_translator import QueryTranslator
from retrieval.base_retrieval import Retrieval
from retrieval.sentence_window import SentenceWindowRetrieval
from util import get_dataclass_fields, async_time_function
from ingestion.parsers.table_transformer_parser import TableTransformerParser


class DocumentController:
    """
    Takes in text and splitter, embedding, storage objects
    Creates child and parent chunks, creates embeddings for child chunks, stores everything in storage
    """


    def __init__(self, splitter: TextSplitter = None,
                 embedding: Embeddings = None,
                 storage: Storage = None,
                 retrieval: Retrieval = None,
                 pdf_parser: PdfParser = None):
        logging.info("Init Doc Controller")
        self.splitter = splitter or MarkdownTextParser(chunk_size=2000, overlap_size=200)
        self.embedding = embedding or LocalEmbeddings()
        self.storage = storage or SupabaseStorage()
        self.retrieval = retrieval or SentenceWindowRetrieval(storage=self.storage, adjacent_neighbor_window_size=1)
        self.pdf_parser = pdf_parser or PdfParser(parsing_instructs="""You are an expert document parser performing high-fidelity extraction.

CRITICAL: This document may be an IMAGE (scanned, photo, screenshot). Use OCR capabilities to extract ALL text.

TABLE EXTRACTION (HIGHEST PRIORITY):
- Detect ALL tables using visual layout analysis (lines, borders, consistent spacing, alignment patterns)
- For each table found:
  * Identify column headers (usually bold, larger, or at top of table)
  * Extract EVERY row completely - do not skip any rows
  * Preserve column alignment as it appears visually
  * Use markdown table format with pipes: | Column1 | Column2 | Column3 |
  * Include all cell content exactly as shown
- If a table has merged cells, repeat the value in each merged cell
- Tables from textbooks/papers: extract with precise structure

TEXT EXTRACTION:
- Extract every word, number, symbol
- Maintain reading order (top-to-bottom, left-to-right)
- Preserve headings, bullets, numbered lists
- For multi-column layouts: extract columns in order

IMAGE CONTENT:
- For any images/diagrams: describe what they show
- Extract all text visible in the image including labels, captions, annotations

COMPLETENESS: Process the entire document. Write the FULL content - do not summarize or truncate.
""")
        self.query_translator: QueryTranslator = MultiQueryTranslator()
        self.table_parser = TableTransformerParser()

    @async_time_function
    async def process_file_and_store(self, file_path: str, file_type: str = 'pdf', user_id: UUID = UUID("a84080ee-b3d3-4269-bb8a-ff3887a90edb")):
        logging.debug(f"Starting document parsing, text chunking and store")

        doc_id = uuid.uuid4()
        file_name = os.path.basename(file_path)
        
        # 1. Upload original file to InsForge storage
        try:
            from ingestion.storage.file_storage import FileStorage
            file_storage = FileStorage()
            object_key = f"{user_id}/{doc_id}/{file_name}"
            
            content_type = "application/pdf"
            if file_name.lower().endswith('.png'):
                content_type = "image/png"
            elif file_name.lower().endswith(('.jpg', '.jpeg')):
                content_type = "image/jpeg"
                
            file_storage.upload_file(file_path, object_key, content_type)
            storage_url = file_storage.get_download_url(object_key)
            file_size = os.path.getsize(file_path)
        except Exception as e:
            logging.warning(f"File storage failed, passing: {e}")
            storage_url = None
            file_size = 0

        self.create_indexes_if_not_exist()

        # 2. Extract Text (Multi-format high-fidelity extraction)
        logging.info(f"Parsing document ({file_type}) with high-fidelity engine: {file_path}")
        try:
            if file_type == 'pdf':
                # Use LlamaParse for PDFs
                text = await self.pdf_parser.parse_file(file_path)
                page_count = max(1, len(text) // 3000)
            else:
                # Use Microsoft Table Transformer + OCR for Images
                logging.info(f"Using LayoutLM/Table Transformer for image: {file_path}")
                text = self.table_parser.parse_image(file_path)
                page_count = 1
        except Exception as e:
            logging.error(f"High-fidelity parsing failed for {file_path}: {e}")
            text = f"[Parsing Error: {str(e)}]"
            page_count = 1
            
        # 3. Save Document Details
        self.add_doc_user_to_db(file_name, doc_id, user_id, file_type, file_size, page_count, storage_url)

        # 4. Chunk & Embed
        chunker = Chunker(self.embedding)
        splits = chunker.split_text(text)

        # Filter out chunks with parsing errors or garbage content
        cleaned_splits = []
        for split in splits:
            text = split['text']
            # Skip if text is too short (likely failed parsing)
            if len(text.strip()) < 15:
                continue
            # Skip if text contains OCR error markers
            if any(x in text.lower() for x in ['tesseract', 'ocr error', 'installation of tesseract', 'page nan', '[page nan]']):
                continue
            # Skip placeholder text
            if text.strip() in ['[Parsing Error]', '[Content extracted from image]', 'test']:
                continue
            cleaned_splits.append(split)

        logger.info(f"Filtered {len(splits) - len(cleaned_splits)} bad chunks, keeping {len(cleaned_splits)}")

        children_chunks = chunker.create_chunks_from_splits_children(doc_id, user_id, cleaned_splits)
        children_chunks, parent_chunks = chunker.create_parent_chunks_using_child_chunks(doc_id, user_id, children_chunks)

        children_chunks = self.embedding.get_embeddings_for_chunks(children_chunks)

        self.storage.add_data_to_index(CHILD_CHUNKS_INDEX_NAME, children_chunks)
        self.storage.add_data_to_index(PARENTS_CHUNK_INDEX_NAME, parent_chunks)
        
        return doc_id



    def search_and_retrieve_result(self, query: str, user_id: UUID = UUID("a84080ee-b3d3-4269-bb8a-ff3887a90edb"), selected_doc_ids: list = None, reply_context: str = None):
        logging.debug(f"Starting search and retrieve pipeline. Selected Docs: {selected_doc_ids}")

        # 1. Query Analysis
        from intelligence.query_analyzer import QueryAnalyzer
        analyzer = QueryAnalyzer()
        analysis = analyzer.analyze_query(query)
        logging.info(f"Query Analysis Intent: {analysis}")

        # 2. Retrieval
        context_chunks = self.query_translator.translate_query_and_generate_context(
            user_id, self.storage, query, self.embedding, document_ids=selected_doc_ids)

        # Enrich chunks with document names for meaningful sources
        user_docs = self.storage.get_all_documents(user_id)
        doc_map = {str(d['document_id']): d['name'] for d in user_docs}
        for chunk in context_chunks:
            # Dynamically attach document_name if it doesn't exist
            setattr(chunk, 'document_name', doc_map.get(str(chunk.document_id), "Unknown Document"))

        enhanced_context = self.retrieval.get_context(context_chunks)
        logging.debug(f"Final context retrieved: {len(enhanced_context)} chunks")

        # 3. Generation
        from generation.groq_chat import ChatGroq
        chat = ChatGroq()
        raw_response = chat.get_final_generated_message(query, enhanced_context)

        # 4. Refinement / Quality Control
        from intelligence.answer_refiner import AnswerRefiner
        refiner = AnswerRefiner()
        refined_output = refiner.refine_answer(raw_response, context_chunks)
        
        # Prepare structured sources for the frontend
        sources = []
        seen_sources = set()
        for chunk in context_chunks:
            source_key = f"{chunk.document_id}_{chunk.page_number}"
            if source_key not in seen_sources:
                sources.append({
                    "document_id": str(chunk.document_id),
                    "document_name": getattr(chunk, 'document_name', 'Unknown'),
                    "page_number": chunk.page_number,
                    "text": chunk.text[:200] + "..."
                })
                seen_sources.add(source_key)

        return {
            "answer": refined_output.get('refined_answer', raw_response),
            "confidence": refined_output.get('confidence', 0.0),
            "sources": sources
        }

    def get_all_documents(self, user_id: UUID = UUID("a84080ee-b3d3-4269-bb8a-ff3887a90edb")):
        logging.debug(f"Fetching all documents for user {user_id}")
        return self.storage.get_all_documents(user_id)

    def delete_indexes(self):
        self.storage.delete_index(CHILD_CHUNKS_INDEX_NAME)
        self.storage.delete_index(PARENTS_CHUNK_INDEX_NAME)
        self.storage.delete_index(DOCUMENT_INDEX_NAME)


    def create_indexes_if_not_exist(self):
        child_data_dict = get_dataclass_fields(ChildChunk)
        self.storage.create_new_index_if_not_exists(CHILD_CHUNKS_INDEX_NAME, child_data_dict)

        parent_data_dict = get_dataclass_fields(ParentChunk)
        self.storage.create_new_index_if_not_exists(PARENTS_CHUNK_INDEX_NAME, parent_data_dict)

        document_data_dict = get_dataclass_fields(Document)
        self.storage.create_new_index_if_not_exists(DOCUMENT_INDEX_NAME, document_data_dict)


    def add_doc_user_to_db(self, name, doc_id, user_id, file_type='pdf', file_size=0, page_count=0, storage_url=None):
        self.storage.add_doc_for_user(name, doc_id, user_id, file_type, file_size, page_count, storage_url)

    def delete_document(self, document_id: UUID, user_id: UUID = UUID("a84080ee-b3d3-4269-bb8a-ff3887a90edb")):
        logging.info(f"Deleting document {document_id}")
        self.storage.delete_chunks_for_doc_id(document_id, user_id)
        self.storage.delete_doc_from_db(document_id, user_id)
