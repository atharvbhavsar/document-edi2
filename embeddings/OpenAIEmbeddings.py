import os
import logging
from typing import List
from openai import OpenAI
from embeddings.Embeddings import Embeddings
from ingestion.chunking.Chunk import ChunkBase

logger = logging.getLogger(__name__)

class OpenAIEmbeddings(Embeddings):
    """
    Cloud-based embeddings using OpenAI's API.
    Solves local OOM / Memory issues and provides high performance.
    """

    def __init__(self, model: str = "text-embedding-3-large", dimensions: int = 1024):
        self.api_key = os.getenv("OPENAI_API_KEY")
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY is not set in environment variables.")
        
        self.client = OpenAI(api_key=self.api_key)
        self.model = model
        self.dimensions = dimensions
        logger.info(f"OpenAI Embeddings initialized with model {model} and {dimensions} dims.")

    def get_embeddings_for_chunks(self, chunks: List[ChunkBase]):
        if not chunks:
            return chunks
            
        texts = [obj.text for obj in chunks]
        
        # OpenAI supports batching (up to 2048 texts per request)
        response = self.client.embeddings.create(
            input=texts,
            model=self.model,
            dimensions=self.dimensions
        )
        
        for obj, emb_data in zip(chunks, response.data):
            obj.embeddings = emb_data.embedding

        return chunks

    def get_embedding(self, input_str):
        response = self.client.embeddings.create(
            input=[input_str],
            model=self.model,
            dimensions=self.dimensions
        )
        return response.data[0].embedding

    def get_embeddings_for_list(self, list_of_str: List[str]):
        if not list_of_str:
            return []
            
        response = self.client.embeddings.create(
            input=list_of_str,
            model=self.model,
            dimensions=self.dimensions
        )
        
        final_obj = []
        for text, emb_data in zip(list_of_str, response.data):
            final_obj.append({
                "text": text,
                "embedding": emb_data.embedding
            })
            
        return final_obj
