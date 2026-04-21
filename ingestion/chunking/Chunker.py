from typing import List

from embeddings.Embeddings import Embeddings
from ingestion.chunking.Chunk import ParentChunk, ChildChunk
from langchain_text_splitters import RecursiveCharacterTextSplitter, MarkdownHeaderTextSplitter
import math
import uuid
import logging

logger = logging.getLogger(__name__)


class Chunker:

    def __init__(self, embedding_generator: Embeddings):
        self.embedding_generator = embedding_generator

        self.child_parent_ratio = 4

        self.markdown_splitter = MarkdownHeaderTextSplitter(
            headers_to_split_on=[
                ("#", "Header 1"),
                ("##", "Header 2"),
                ("###", "Header 3"),
                ("####", "Header 4"),
            ]
        )

        # ── Upgraded splitter: larger chunks + overlap for better context ──
        # 800 chars ≈ ~200 tokens — ideal for embedding models
        # 100 char overlap prevents context loss at boundaries
        self.child_text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=800,
            chunk_overlap=100,
            separators=[
                "\n---\n",    # Page separators
                "\n\n",       # Double newline (paragraphs)
                "\n",         # Single newline
                ". ",         # Sentence boundaries
                " ",          # Word boundaries
                ""            # Character-level fallback
            ],
            strip_whitespace=False     # Preserve table formatting
        )


    def create_chunks_from_splits_children(self, doc_id: uuid.UUID, user_id: uuid.UUID, splits_with_metadata: List[dict]):
        prev_chunk = None
        chunks_data = []

        for split_info in splits_with_metadata:
            split_text = split_info['text'].strip()
            
            if split_text == "" or len(split_text) < 10:  # Skip very tiny fragments
                continue

            new_chunk_id = uuid.uuid4()

            if prev_chunk is not None:
                prev_chunk.next_id = new_chunk_id

            new_chunk = ChildChunk(
                chunk_id=new_chunk_id,
                text=split_text,
                prev_id=None if prev_chunk is None else prev_chunk.chunk_id,
                next_id=None,
                embeddings=[],
                metadata=split_info['metadata'],
                parent_id=None,
                user_id=user_id,
                document_id=doc_id,
                page_number=split_info.get('page_number', 1),
                chunk_type=split_info.get('chunk_type', 'paragraph'),
                section_title=split_info.get('section_title', None)
            )
            chunks_data.append(new_chunk)
            prev_chunk = new_chunk

        logger.info(f"Created {len(chunks_data)} child chunks from splits")
        return chunks_data

    def create_parent_chunks_using_child_chunks(self, doc_id: uuid.UUID, user_id: uuid.UUID, children_chunks_list: List[ChildChunk]):

        prev_par_chunk = None
        parent_chunks = []

        chunk_size = self.child_parent_ratio
        for i in range(0, len(children_chunks_list), chunk_size):
            child_chunks = children_chunks_list[i:i + chunk_size]

            parent_chunk_ID = uuid.uuid4()
            text = ""
            for chunk in child_chunks:
                chunk.parent_id = parent_chunk_ID
                text += "\n" + chunk.text  # Add newline separator between chunks

            new_parent_chunk = ParentChunk(
                chunk_id=parent_chunk_ID,
                text=text.strip(),
                embeddings=[],
                metadata={},
                prev_id=None if prev_par_chunk is None else prev_par_chunk.chunk_id,
                next_id=None,
                number_of_children=len(child_chunks),
                user_id=user_id,
                document_id=doc_id,
                page_number=child_chunks[0].page_number if child_chunks else 1,
                section_title=child_chunks[0].section_title if child_chunks else None
            )

            children_chunks_list[i:i + chunk_size] = child_chunks

            parent_chunks.append(new_parent_chunk)

            if prev_par_chunk is not None:
                prev_par_chunk.next_id = parent_chunk_ID

            prev_par_chunk = new_parent_chunk

        logger.info(f"Created {len(parent_chunks)} parent chunks from {len(children_chunks_list)} children")

        assert math.ceil(len(children_chunks_list) / self.child_parent_ratio) == len(parent_chunks)

        return children_chunks_list, parent_chunks


    def split_text(self, text: str) -> List[dict]:
        # Pass 1: Semantic structure split
        md_docs = self.markdown_splitter.split_text(text)
        
        final_splits = []
        for doc in md_docs:
            section_title = doc.metadata.get('Header 4') or doc.metadata.get('Header 3') or doc.metadata.get('Header 2') or doc.metadata.get('Header 1')
            
            # Identify basic type 
            # If doc.page_content has markdown tables:
            chunk_type = 'table' if '|---' in doc.page_content else 'paragraph'
            
            # Pass 2: Character limits
            if len(doc.page_content) > 800:
                char_splits = self.child_text_splitter.split_text(doc.page_content)
                for s in char_splits:
                    final_splits.append({
                        "text": s,
                        "metadata": doc.metadata,
                        "section_title": section_title,
                        "chunk_type": chunk_type,
                        "page_number": 1 # Note: LlamaParse needs to inject this if multi-page
                    })
            else:
                final_splits.append({
                    "text": doc.page_content,
                    "metadata": doc.metadata,
                    "section_title": section_title,
                    "chunk_type": chunk_type,
                    "page_number": 1
                })
        
        logger.info(f"Split text into {len(final_splits)} structured chunks")
        return final_splits
