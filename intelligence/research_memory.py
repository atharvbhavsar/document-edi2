import json
import logging
import os
from datetime import datetime
from typing import Dict, List


logger = logging.getLogger(__name__)


class ResearchMemoryStore:
    """Simple JSON-backed memory store for per-user chat history and facts."""

    def __init__(self, file_path: str = "data/memory/research_memory.json"):
        self.file_path = file_path
        os.makedirs(os.path.dirname(self.file_path), exist_ok=True)
        if not os.path.exists(self.file_path):
            with open(self.file_path, "w", encoding="utf-8") as f:
                json.dump({"users": {}}, f)

    def _load(self) -> Dict:
        try:
            with open(self.file_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            logger.warning(f"Failed to load memory file, using empty structure: {exc}")
            return {"users": {}}

    def _save(self, payload: Dict):
        with open(self.file_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

    def _ensure_user(self, payload: Dict, user_id: str):
        users = payload.setdefault("users", {})
        users.setdefault(user_id, {"history": [], "facts": []})

    def get_history(self, user_id: str, limit: int = 12) -> List[Dict[str, str]]:
        payload = self._load()
        self._ensure_user(payload, user_id)
        return payload["users"][user_id]["history"][-limit:]

    def append_history(self, user_id: str, role: str, content: str, limit: int = 24):
        payload = self._load()
        self._ensure_user(payload, user_id)
        payload["users"][user_id]["history"].append({"role": role, "content": content})
        payload["users"][user_id]["history"] = payload["users"][user_id]["history"][-limit:]
        self._save(payload)

    def append_fact(self, user_id: str, fact: str, source_docs: List[str] | None = None, limit: int = 200):
        if not fact.strip():
            return

        payload = self._load()
        self._ensure_user(payload, user_id)
        payload["users"][user_id]["facts"].append(
            {
                "fact": fact.strip(),
                "source_docs": source_docs or [],
                "created_at": datetime.utcnow().isoformat() + "Z",
            }
        )
        payload["users"][user_id]["facts"] = payload["users"][user_id]["facts"][-limit:]
        self._save(payload)

    def get_facts(self, user_id: str, limit: int = 20) -> List[Dict]:
        payload = self._load()
        self._ensure_user(payload, user_id)
        return payload["users"][user_id]["facts"][-limit:]

    def clear_user(self, user_id: str):
        payload = self._load()
        self._ensure_user(payload, user_id)
        payload["users"][user_id] = {"history": [], "facts": []}
        self._save(payload)
