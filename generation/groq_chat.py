from groq import Groq
from dotenv import load_dotenv
import os
import logging
from generation.chat import Chat
from util import time_function

load_dotenv()
logger = logging.getLogger(__name__)


class ChatGroq(Chat):

    client = Groq(api_key=os.getenv("GROQ_API_KEY"))

    def get_final_generated_message(self, query, context, model: str = "llama-3.1-8b-instant", conversation_history=None, analysis: dict = None):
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
        """Send full conversation history to LLM for context-aware responses (like ChatGPT)."""
        logger.debug(f"Groq API called with {len(conversation_history)} history messages")

        messages = [{"role": "system", "content": system_prompt}]

        # Add the last 10 conversation turns for context (keeps tokens manageable)
        recent_history = conversation_history[-10:]
        for msg in recent_history:
            messages.append({"role": msg["role"], "content": msg["content"]})

        # Add the current user message with RAG context
        messages.append({"role": "user", "content": user_message})

        completion = self.client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0.2  # Lower temperature for grounded factual generation
        )
        logger.debug(f"Groq API Response received")
        return completion.choices[0].message.content

    @time_function
    def call_api(self, query, model: str = "llama-3.1-8b-instant", system_prompt: str = "", user_message=""):
        """Simple single-turn API call (used for multi-query generation)."""
        logger.debug(f"Groq API being called query:{query}, model:{model}")

        if system_prompt == "":
            system_prompt = "You are a helpful AI assistant."

        completion = self.client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": f"{system_prompt}"},
                {"role": "user", "content": f"{user_message}"}
            ]
        )
        logger.debug(f"Groq API Response {completion}")
        return completion.choices[0].message.content
