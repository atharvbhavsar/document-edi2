import os
import json
import logging
from typing import List, Dict
from uuid import UUID
from dotenv import load_dotenv
import requests

from ingestion.storage.storage import Storage
from ingestion.chunking.Chunk import ChildChunk, ParentChunk
from constants import CHILD_CHUNKS_INDEX_NAME, PARENTS_CHUNK_INDEX_NAME, DOCUMENT_INDEX_NAME
from dataclasses import asdict, is_dataclass

logger = logging.getLogger(__name__)
load_dotenv()


class SupabaseStorage(Storage):
    """InsForge-backed storage using pgvector for vector search."""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(SupabaseStorage, cls).__new__(cls)
            logger.info("Initializing InsForge storage connection")
            cls._instance.base_url = os.getenv("SUPABASE_URL").rstrip("/")
            cls._instance.api_key = os.getenv("SUPABASE_KEY")
            cls._instance.headers = {
                "Authorization": f"Bearer {cls._instance.api_key}",
                "Content-Type": "application/json"
            }
        return cls._instance

    def __init__(self):
        super().__init__()

    def _get_table_name(self, index_name: str) -> str:
        mapping = {
            CHILD_CHUNKS_INDEX_NAME: "child_chunks",
            PARENTS_CHUNK_INDEX_NAME: "parent_chunks",
            DOCUMENT_INDEX_NAME: "documents",
        }
        return mapping.get(index_name, index_name)

    def _api_get(self, table: str, params: dict = None):
        url = f"{self.base_url}/api/database/records/{table}"
        resp = requests.get(url, headers=self.headers, params=params or {})
        resp.raise_for_status()
        return resp.json()

    def _api_post(self, table: str, data):
        url = f"{self.base_url}/api/database/records/{table}"
        headers = {**self.headers, "Prefer": "return=representation"}
        # InsForge requires array format
        if not isinstance(data, list):
            data = [data]
        resp = requests.post(url, headers=headers, json=data)
        resp.raise_for_status()
        return resp.json()

    def _api_patch(self, table: str, params: dict, data: dict):
        url = f"{self.base_url}/api/database/records/{table}"
        headers = {**self.headers, "Prefer": "return=representation"}
        resp = requests.patch(url, headers=headers, params=params, json=data)
        resp.raise_for_status()
        return resp.json()

    def _api_delete(self, table: str, params: dict = None):
        url = f"{self.base_url}/api/database/records/{table}"
        resp = requests.delete(url, headers=self.headers, params=params or {})
        resp.raise_for_status()

    def _api_rpc(self, function_name: str, params: dict):
        url = f"{self.base_url}/api/database/rpc/{function_name}"
        resp = requests.post(url, headers=self.headers, json=params)
        resp.raise_for_status()
        return resp.json()

    def _api_raw_sql(self, query: str, params: list = None):
        url = f"{self.base_url}/api/database/advance/rawsql"
        body = {"query": query}
        if params:
            body["params"] = params
        resp = requests.post(url, headers=self.headers, json=body)
        resp.raise_for_status()
        return resp.json()

    # ─── Interface Methods ───

    def create_new_index(self, index_name: str, index_properties: Dict):
        logger.info(f"Index {index_name} handled by InsForge schema")

    def create_new_index_if_not_exists(self, index_name: str, index_properties: Dict):
        logger.info(f"Index {index_name} exists in InsForge")

    def get_index_size(self, index_name: str = CHILD_CHUNKS_INDEX_NAME):
        table = self._get_table_name(index_name)
        result = self._api_raw_sql(f"SELECT COUNT(*) as count FROM {table}")
        return result.get("rows", [{}])[0].get("count", 0)

    def add_data_to_index(self, index_name: str, data: List):
        table = self._get_table_name(index_name)
        logger.info(f"Adding {len(data)} items to InsForge table: {table}")

        for item in data:
            if is_dataclass(item):
                props = asdict(item)
                row = {}

                row["id"] = str(props["chunk_id"])
                row["text"] = props["text"]
                row["user_id"] = str(props["user_id"])
                row["document_id"] = str(props["document_id"])
                row["prev_id"] = str(props["prev_id"]) if props["prev_id"] else None
                row["next_id"] = str(props["next_id"]) if props["next_id"] else None

                if table == "child_chunks":
                    row["parent_id"] = str(props["parent_id"]) if props.get("parent_id") else None
                    embedding = props.get("embeddings")
                    if embedding is not None:
                        if hasattr(embedding, 'tolist'):
                            embedding = embedding.tolist()
                        # pgvector expects string format for REST API
                        row["embedding"] = str(embedding)
                elif table == "parent_chunks":
                    row["number_of_children"] = props.get("number_of_children", 0)

                try:
                    self._api_post(table, row)
                except Exception as e:
                    logger.error(f"Failed to insert row into {table}: {e}")

    def delete_index(self, index_name: str):
        table = self._get_table_name(index_name)
        logger.warning(f"Deleting all rows from InsForge table: {table}")
        try:
            self._api_raw_sql(f"DELETE FROM {table}")
        except Exception as e:
            logger.error(f"Failed to delete from {table}: {e}")

    def get_element_by_chunk_id(self, index_name: str, element_id: UUID) -> ChildChunk:
        table = self._get_table_name(index_name)
        logger.debug(f"Fetching chunk {element_id} from {table}")

        try:
            data = self._api_get(table, {"id": f"eq.{str(element_id)}"})
            if not data:
                return None
            obj = data[0]
            return self._create_chunk_from_row(index_name, obj)
        except Exception as e:
            logger.error(f"Failed to fetch chunk: {e}")
            return None

    def vector_search(self, user_id: UUID, index_name: str, query_vector, document_id: UUID = None, number_of_results: int = 20):
        logger.debug(f"Vector search on {index_name}")

        if hasattr(query_vector, 'tolist'):
            query_vector = query_vector.tolist()

        params = {
            "query_embedding": str(query_vector),
            "match_count": number_of_results,
            "filter_user_id": str(user_id)
        }

        try:
            if document_id:
                params["filter_document_id"] = str(document_id)
                data = self._api_rpc("match_child_chunks_by_doc", params)
            else:
                data = self._api_rpc("match_child_chunks", params)

            response_chunks = []
            for obj in (data if isinstance(data, list) else []):
                response_chunks.append(self._create_chunk_from_row(index_name, obj))
            return response_chunks
        except Exception as e:
            logger.error(f"Vector search failed: {e}")
            return []

    def hybrid_search(self, user_id: UUID, index_name: str, query_vector, query_str: str,
                      document_ids: list = None, number_of_results: int = 20,
                      query_properties: List[str] = "text"):
        logger.debug(f"Hybrid search on {index_name}")

        if hasattr(query_vector, 'tolist'):
            query_vector = query_vector.tolist()

        # Ask for more results if filtering happens in python
        fetch_count = number_of_results * 5 if (document_ids and len(document_ids) > 1) else number_of_results

        params = {
            "query_embedding": str(query_vector),
            "query_text": query_str,
            "match_count": fetch_count,
            "filter_user_id": str(user_id)
        }
        
        try:
            if document_ids and len(document_ids) == 1:
                params["filter_document_id"] = str(document_ids[0])
            
            data = self._api_rpc("match_child_chunks_hybrid", params)

            response_chunks = []
            for obj in (data if isinstance(data, list) else []):
                chunk = self._create_chunk_from_row(index_name, obj)
                
                # Manual filtering if multiple docs are selected
                if document_ids and len(document_ids) > 1:
                    if str(chunk.document_id) not in [str(d) for d in document_ids]:
                        continue

                chunk.score = obj.get("similarity", 0) # Store similarity
                chunk.page_number = obj.get("page_number", 1)
                chunk.chunk_type = obj.get("chunk_type", 'paragraph')
                chunk.section_title = obj.get("section_title", None)
                response_chunks.append(chunk)

                if len(response_chunks) >= number_of_results:
                    break
                    
            return response_chunks
        except Exception as e:
            logger.error(f"Hybrid search failed: {e}")
            return []

    def get_all_documents(self, user_id: UUID):
        try:
            data = self._api_get("documents", {"user_id": f"eq.{str(user_id)}"})
            return [
                {
                    "document_id": row.get("id"),
                    "name": row.get("name"),
                    "file_type": row.get("file_type", "pdf"),
                    "page_count": row.get("page_count", "?"),
                    "file_size": row.get("file_size", 0),
                }
                for row in (data if isinstance(data, list) else [])
            ]
        except Exception as e:
            logger.error(f"Failed to fetch documents: {e}")
            return []

    def add_doc_for_user(self, name: str, document_id: UUID, user_id: UUID, file_type: str = 'pdf', file_size: int = 0, page_count: int = 0, storage_url: str = None):
        self._api_post("documents", {
            "id": str(document_id),
            "name": name,
            "user_id": str(user_id),
            "file_type": file_type,
            "file_size": file_size,
            "page_count": page_count,
            "storage_url": storage_url
        })

    def delete_doc_from_db(self, document_id: UUID, user_id: UUID):
        self._api_delete("documents", {"id": f"eq.{str(document_id)}"})

    def delete_chunks_for_doc_id(self, document_id: UUID, user_id: UUID):
        self._api_delete("child_chunks", {"document_id": f"eq.{str(document_id)}"})
        self._api_delete("parent_chunks", {"document_id": f"eq.{str(document_id)}"})

    def close_connection(self):
        logger.info("InsForge connection is stateless (HTTP)")

    def _create_chunk_from_row(self, index_name: str, obj: dict):
        if index_name == CHILD_CHUNKS_INDEX_NAME:
            return ChildChunk(
                chunk_id=obj.get("id"),
                parent_id=obj.get("parent_id"),
                next_id=obj.get("next_id"),
                prev_id=obj.get("prev_id"),
                text=obj.get("text", ""),
                embeddings=[],
                metadata={},
                user_id=obj.get("user_id"),
                document_id=obj.get("document_id"),
                score=obj.get("similarity", 0)
            )
        else:
            return ParentChunk(
                chunk_id=obj.get("id"),
                number_of_children=obj.get("number_of_children", 0),
                next_id=obj.get("next_id"),
                prev_id=obj.get("prev_id"),
                text=obj.get("text", ""),
                embeddings=[],
                metadata={},
                user_id=obj.get("user_id"),
                document_id=obj.get("document_id")
            )
