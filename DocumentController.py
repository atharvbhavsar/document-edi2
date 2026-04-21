import logging
import uuid
import os
import re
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
from intelligence.research_memory import ResearchMemoryStore


logger = logging.getLogger(__name__)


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
        self.memory_store = ResearchMemoryStore()

        self.ocr_engine = os.getenv("OCR_ENGINE", "llamaparse").strip().lower()
        if self.ocr_engine == "chandra":
            try:
                from ingestion.parsers.chandra_ocr_parser import ChandraOCRParser
                self.chandra_parser = ChandraOCRParser()
                logger.info("OCR engine set to Chandra (Hugging Face)")
            except Exception as exc:
                self.chandra_parser = None
                logger.warning(f"Failed to initialize Chandra OCR. Falling back to LlamaParse/TableTransformer: {exc}")
        else:
            self.chandra_parser = None

    def _get_history(self, user_id: UUID):
        return self.memory_store.get_history(str(user_id), limit=12)

    def _append_history(self, user_id: UUID, role: str, content: str):
        self.memory_store.append_history(str(user_id), role, content, limit=24)

    def _prioritize_chunks_for_query(self, query: str, chunks: list):
        q = query.lower()
        
        # AGGRESSIVE numeric detection
        is_numeric_query = bool(re.search(r"\b(highest|lowest|max|minimum|total|sum|count|average|mean|revenue|profit|sales|price|top \d+|bottom \d+)\b", q))
        prefer_tables = is_numeric_query or bool(re.search(r"\b(table|rows?|columns?|dataset|percent|%|number)s?\b", q))
        prefer_figures = bool(re.search(r"\b(figure|fig\.|diagram|chart|plot|image|sketch|caption)\b", q))
        prefer_formula = bool(re.search(r"\b(formula|equation|derive|proof|theorem)\b", q))

        def score(chunk):
            ctype = (getattr(chunk, "chunk_type", "") or "").lower()
            base = getattr(chunk, "score", 0.0) or 0.0
            boost = 0.0
            
            # MASSIVE boost for tables on numeric queries (0.5 instead of 0.25)
            if prefer_tables and ctype == "table":
                boost += 0.5 if is_numeric_query else 0.25
            
            if prefer_figures and ctype == "figure_caption":
                boost += 0.25
            if prefer_formula and ctype == "formula":
                boost += 0.25
            
            return base + boost

        sorted_chunks = sorted(chunks, key=score, reverse=True)
        
        # For numeric queries: prioritize tables, limit context
        if is_numeric_query:
            # Move all table chunks to front
            tables = [c for c in sorted_chunks if (getattr(c, "chunk_type", "") or "").lower() == "table"]
            non_tables = [c for c in sorted_chunks if (getattr(c, "chunk_type", "") or "").lower() != "table"]
            sorted_chunks = tables + non_tables
        
        return sorted_chunks

    def get_research_memory(self, user_id: UUID):
        return {
            "history": self.memory_store.get_history(str(user_id), limit=20),
            "facts": self.memory_store.get_facts(str(user_id), limit=30),
        }

    def clear_research_memory(self, user_id: UUID):
        self.memory_store.clear_user(str(user_id))

    def _store_fact_from_answer(self, user_id: UUID, answer: str, sources: list):
        fact = answer.strip().split("\n")[0]
        source_docs = sorted({s.get("document_name", "Unknown") for s in sources})
        self.memory_store.append_fact(str(user_id), fact=fact[:500], source_docs=source_docs)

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
                if self.ocr_engine == "chandra" and self.chandra_parser is not None:
                    logger.info(f"Using Chandra OCR for PDF: {file_path}")
                    text = await self.chandra_parser.parse_file(file_path)
                else:
                    # Use LlamaParse for PDFs
                    text = await self.pdf_parser.parse_file(file_path)
                page_count = max(1, len(text) // 3000)
            else:
                if self.ocr_engine == "chandra" and self.chandra_parser is not None:
                    logger.info(f"Using Chandra OCR for image: {file_path}")
                    text = self.chandra_parser.parse_image(file_path)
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
        context_chunks = self._prioritize_chunks_for_query(query, context_chunks)

        # 2b. REDUCE CONTEXT FOR NUMERIC QUERIES (only get top 3-4 chunks instead of many)
        if analysis.get("requires_numeric"):
            context_chunks = context_chunks[:4]  # Limit to 4 chunks for numeric queries
        else:
            context_chunks = context_chunks[:8]  # Keep 8 for regular queries

        # Enrich chunks with document names for meaningful sources
        user_docs = self.storage.get_all_documents(user_id)
        doc_map = {str(d['document_id']): d['name'] for d in user_docs}
        for chunk in context_chunks:
            # Dynamically attach document_name if it doesn't exist
            setattr(chunk, 'document_name', doc_map.get(str(chunk.document_id), "Unknown Document"))

        enhanced_context = self.retrieval.get_context(context_chunks)
        logging.debug(f"Final context retrieved: {len(enhanced_context)} chunks")

        conversation_history = self._get_history(user_id)
        if reply_context:
            conversation_history = conversation_history + [{"role": "assistant", "content": reply_context}]

        # 3. Generation
        from generation.groq_chat import ChatGroq
        chat = ChatGroq()
        raw_response = chat.get_final_generated_message(query, enhanced_context, conversation_history=conversation_history, analysis=analysis)

        # 3b. CLEAN RESPONSE FOR NUMERIC QUERIES
        from intelligence.answer_formatter import AnswerFormatter
        formatter = AnswerFormatter()
        final_answer = formatter.clean_response(raw_response, requires_numeric=analysis.get("requires_numeric", False))

        # 4. Refinement / Quality Control
        from intelligence.answer_refiner import AnswerRefiner
        refiner = AnswerRefiner()
        refined_output = refiner.refine_answer(final_answer, context_chunks)

        refined_answer = refined_output.get('refined_answer', final_answer)
        confidence = refined_output.get('confidence', 0.0)

        if confidence < 0.45:
            refined_answer = "I could not find this information in the selected document."
        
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

        self._append_history(user_id, "user", query)
        self._append_history(user_id, "assistant", refined_answer)
        self._store_fact_from_answer(user_id, refined_answer, sources)

        return {
            "answer": refined_answer,
            "confidence": confidence,
            "sources": sources
        }

    def compare_documents(self, query: str, selected_doc_ids: list, user_id: UUID = UUID("a84080ee-b3d3-4269-bb8a-ff3887a90edb")):
        logging.info(f"🔍 COMPARE MODE: query='{query}', selected_doc_ids={selected_doc_ids}, count={len(selected_doc_ids) if selected_doc_ids else 0}")
        
        # Validate input
        if not selected_doc_ids or len(selected_doc_ids) < 2:
            error_msg = f"Please select at least two documents for comparison. Received: {len(selected_doc_ids) if selected_doc_ids else 0} documents"
            logging.warning(f"❌ {error_msg}")
            return {
                "answer": error_msg,
                "confidence": 0.0,
                "sources": [],
            }

        user_docs = self.storage.get_all_documents(user_id)
        doc_map = {str(d['document_id']): d['name'] for d in user_docs}
        logging.info(f"📚 Available docs: {list(doc_map.keys())}")

        snippets = []
        all_sources = []
        doc_results = {}
        
        # Retrieve chunks for EACH document
        for idx, doc_id in enumerate(selected_doc_ids):
            logging.info(f"🔎 Retrieving chunks for doc {idx+1}/{len(selected_doc_ids)}: {doc_id}")
            
            try:
                # Convert to string if UUID
                doc_id_str = str(doc_id) if not isinstance(doc_id, str) else doc_id
                
                # Get chunks specific to this document
                doc_chunks = self.query_translator.translate_query_and_generate_context(
                    user_id, self.storage, query, self.embedding, document_ids=[doc_id]
                )
                
                logging.info(f"✅ Retrieved {len(doc_chunks)} chunks for doc {doc_id_str}")
                
                if len(doc_chunks) == 0:
                    logging.warning(f"⚠️ No chunks found for document {doc_id_str}")
                    doc_chunks = []
                
                doc_chunks = self._prioritize_chunks_for_query(query, doc_chunks)[:6]
                doc_name = doc_map.get(doc_id_str, f"Document {doc_id_str[:8]}")
                
                # Store results per document
                doc_results[doc_name] = {
                    'chunks': doc_chunks,
                    'text': []
                }
                
                for c in doc_chunks:
                    chunk_text = f"**{doc_name}** | Page {getattr(c, 'page_number', '?')} | {getattr(c, 'chunk_type', 'text')}\n{c.text[:1000]}"
                    doc_results[doc_name]['text'].append(chunk_text)
                    snippets.append(chunk_text)
                    all_sources.append({
                        "document_id": doc_id_str,
                        "document_name": doc_name,
                        "page_number": c.page_number,
                        "text": c.text[:200] + "..."
                    })
                    
            except Exception as e:
                logging.error(f"❌ Error retrieving chunks for {doc_id}: {str(e)}", exc_info=True)
                doc_name = doc_map.get(str(doc_id), f"Document {str(doc_id)[:8]}")
                doc_results[doc_name] = {'chunks': [], 'text': [f"[Unable to retrieve content: {str(e)}]"]}
        
        # Check if we have any content at all
        total_chunks = sum(len(v['chunks']) for v in doc_results.values())
        logging.info(f"📊 Total chunks retrieved across {len(doc_results)} documents: {total_chunks}")
        
        if total_chunks == 0:
            error_msg = "Unable to retrieve content from the selected documents. Please ensure documents are properly indexed."
            logging.warning(f"❌ {error_msg}")
            return {
                "answer": error_msg,
                "confidence": 0.0,
                "sources": [],
            }
        
        # Build comparison prompt
        from generation.groq_chat import ChatGroq
        chat = ChatGroq()
        
        # Enhanced comparison prompt
        system_prompt = """You are an expert document comparison analyst.

TASK: Compare the provided documents based on the user's query.

RULES:
1. Use ONLY the provided document excerpts - do not use external knowledge
2. Structure your response with clear sections:
   - Document Summaries (key points from each document)
   - Key Similarities
   - Key Differences  
   - Conclusions
3. Use bullet points for readability
4. Include citations like [Document A, Page X] where applicable
5. If a topic is not covered in a document, explicitly state "Not covered in {document_name}"

CRITICAL: If you cannot find relevant information in the provided excerpts, say so explicitly."""

        user_message = f"""Compare these documents based on the query: "{query}"

{chr(10).join(snippets)}

Provide a structured comparison using the format outlined above."""

        logging.info(f"📤 Sending to LLM for comparison...")
        answer = chat.call_api(query="", system_prompt=system_prompt, user_message=user_message)

        self._append_history(user_id, "user", f"[COMPARE {len(selected_doc_ids)} docs] {query}")
        self._append_history(user_id, "assistant", answer)
        self._store_fact_from_answer(user_id, answer, all_sources)

        logging.info(f"✅ Comparison completed. Sources count: {len(all_sources)}")
        
        return {
            "answer": answer,
            "confidence": 0.75 if total_chunks >= 3 else 0.6,
            "sources": all_sources[:30],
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
