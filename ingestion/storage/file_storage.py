import os
import logging
import requests
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

class FileStorage:
    """Handles raw file upload to InsForge Storage block"""
    def __init__(self):
        self.base_url = os.getenv("SUPABASE_URL", "").rstrip("/")
        self.api_key = os.getenv("SUPABASE_KEY", "")
        self.headers = {
            "Authorization": f"Bearer {self.api_key}"
        }
        self.bucket = "documents"

    def upload_file(self, file_path: str, object_key: str, content_type: str = "application/pdf"):
        url = f"{self.base_url}/api/storage/buckets/{self.bucket}/objects/{object_key}"
        try:
            with open(file_path, "rb") as f:
                headers = self.headers.copy()
                headers["Content-Type"] = content_type
                resp = requests.post(url, headers=headers, data=f)
                
                # Check for errors properly
                if not resp.ok:
                    logger.error(f"Storage upload failed: {resp.text}")
                    resp.raise_for_status()
            
            # Return internal representation or object key
            return object_key
        except Exception as e:
            logger.error(f"Failed to upload file {file_path} to storage: {e}")
            raise e
            
    def get_download_url(self, object_key: str):
        """Constructs an accessible URL for the file using the InsForge REST structure"""
        return f"{self.base_url}/api/storage/buckets/{self.bucket}/objects/{object_key}"

