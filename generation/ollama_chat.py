import json
import logging
import requests
from generation.chat import Chat
from util import time_function

logger = logging.getLogger(__name__)


class ChatOllama(Chat):
    def __init__(self, host: str = "http://localhost:11434"):
        self.host = host

    def get_final_generated_message(self, query, context, model: str = "qwen2.5", conversation_history=None, analysis: dict = None):
        """Generate a response with full conversation history (multi-turn memory)."""
        content = super().get_user_rag_prompt(query, context, analysis)
        return self.call_api_with_history(
            model=model,
            system_prompt=super().get_system_prompt(),
            user_message=content,
            conversation_history=conversation_history or []
        )

    def get_multiple_queries(self, query, number_of_queries: int = 3):
        queries = self.call_api(query, user_message=super().get_multiple_queries_prompt(query))
        return queries.split('\n')

    def call_api_with_history(self, model: str, system_prompt: str, user_message: str, conversation_history: list):
        logger.debug(f"Ollama API called with {len(conversation_history)} history messages")

        messages = [{"role": "system", "content": system_prompt}]

        recent_history = conversation_history[-10:]
        for msg in recent_history:
            messages.append({"role": msg["role"], "content": msg["content"]})

        messages.append({"role": "user", "content": user_message})

        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": 0.2
            }
        }

        try:
            response = requests.post(f"{self.host}/api/chat", json=payload)
            response.raise_for_status()
            logger.debug(f"Ollama API Response received")
            return response.json()["message"]["content"]
        except Exception as e:
            logger.error(f"Ollama API Error: {e}")
            return "Ollama is not running or the model is missing. Please ensure Ollama is running locally."

    @time_function
    def call_api(self, query, model: str = "qwen2.5", system_prompt: str = "", user_message=""):
        logger.debug(f"Ollama API being called query:{query}, model:{model}")

        if system_prompt == "":
            system_prompt = "You are a helpful AI assistant."

        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message}
            ],
            "stream": False,
            "options": {
                "temperature": 0.2
            }
        }

        try:
            response = requests.post(f"{self.host}/api/chat", json=payload)
            response.raise_for_status()
            logger.debug(f"Ollama API Response received")
            return response.json()["message"]["content"]
        except Exception as e:
            logger.error(f"Ollama API Error: {e}")
            return "Error calling Ollama."
