from typing import List

import logging
from embeddings.Embeddings import Embeddings
from ingestion.chunking.Chunk import ChunkBase

logger = logging.getLogger(__name__)


class LocalEmbeddings(Embeddings):

    def __init__(
        self,
        embeddings_model: str = "sentence-transformers/all-MiniLM-L6-v2",
    ):
        logger.debug(f"Local HF Embeddings initialized. Model name = {embeddings_model}")
        self.embeddings_model = embeddings_model
        self.model = None


    def _load_model(self):
        if self.model is None:
            from sentence_transformers import SentenceTransformer
            self.model = SentenceTransformer(self.embeddings_model)

    def get_embeddings_for_chunks(self, chunks: List[ChunkBase]):
        self._load_model()
        texts = [obj.text for obj in chunks]

        embeddings = self.model.encode(texts, batch_size=32)

        for obj, embedding in zip(chunks, embeddings):
            obj.embeddings = embedding

        return chunks


    def get_embedding(self, input_str):
        self._load_model()
        return self.model.encode(input_str).tolist()


    def get_embeddings_for_list(self, list_of_str: List[str]):
        self._load_model()
        embeddings = self.model.encode(list_of_str, batch_size=32)

        final_obj = []

        for text, embedding in zip(list_of_str, embeddings):
            obj = {
                "text": text,
                "embedding": embedding.tolist()
            }
            final_obj.append(obj)

        return final_obj
