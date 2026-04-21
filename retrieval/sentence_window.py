from ingestion.storage.supabase_storage import SupabaseStorage
from ingestion.storage.storage import Storage
from retrieval.base_retrieval import Retrieval
from constants import CHILD_CHUNKS_INDEX_NAME
import logging

from util import time_function

logger = logging.getLogger(__name__)


class SentenceWindowRetrieval(Retrieval):

    def __init__(self, storage: Storage = None, adjacent_neighbor_window_size: int = 2):
        """
        :param adjacent_neighbor_window_size: Final retrieved result is 2*adjacent_neighbor_window_size + 1
        """
        self.adjacent_neighbor_window_size = adjacent_neighbor_window_size
        self.storage = storage or SupabaseStorage()

    @time_function
    def get_context(self, top_results):
        logger.debug(f"Sentence Window Retrieval get_context called with {len(top_results)} results")
        top_results = top_results[:8] # Retrieve slightly more to account for deduping
        final_results = []
        seen_chunk_ids = set()

        for chunk in top_results:
            context = []
            pages = set()
            
            # Helper to add a chunk if not seen
            def add_chunk(c, to_front=False):
                if c.chunk_id not in seen_chunk_ids:
                    seen_chunk_ids.add(c.chunk_id)
                    if to_front:
                        context.insert(0, c.text)
                    else:
                        context.append(c.text)
                # Note: If it's a shared window, we might not print the text twice, but we 
                # might still credit the page number to this window
                if getattr(c, 'page_number', None):
                    pages.add(c.page_number)
            
            # Go back
            curr = chunk
            for i in range(0, self.adjacent_neighbor_window_size):
                if curr.prev_id is None:
                    break
                prev_chunk = self.storage.get_element_by_chunk_id(CHILD_CHUNKS_INDEX_NAME, curr.prev_id)
                if prev_chunk:
                    add_chunk(prev_chunk, to_front=True)
                    curr = prev_chunk
                else: break

            # Put main chunk
            add_chunk(chunk)
            
            # Go forward
            curr = chunk
            for i in range(0, self.adjacent_neighbor_window_size):
                if curr.next_id is None:
                    break
                next_chunk = self.storage.get_element_by_chunk_id(CHILD_CHUNKS_INDEX_NAME, curr.next_id)
                if next_chunk:
                    add_chunk(next_chunk)
                    curr = next_chunk
                else: break

            if context:
                pages_str = f" [Pages: {','.join(map(str, sorted(pages)))}]" if pages else ""
                final_results.append(''.join(context) + pages_str)

        return final_results
