from openai import OpenAI
from dotenv import load_dotenv
import os
import logging
from generation.chat import Chat
from util import time_function

load_dotenv()
logger = logging.getLogger(__name__)


class ChatOpenAI(Chat):

    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY", "dummy_key_to_prevent_import_error"))

    def get_final_generated_message(self, query, context, model: str = "gpt-4o", conversation_history=None, analysis: dict = None):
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
        logger.debug(f"OpenAI API called with {len(conversation_history)} history messages")

        messages = [{"role": "system", "content": system_prompt}]

        recent_history = conversation_history[-10:]
        for msg in recent_history:
            messages.append({"role": msg["role"], "content": msg["content"]})

        messages.append({"role": "user", "content": user_message})

        completion = self.client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0.2
        )
        logger.debug(f"OpenAI API Response received")
        return completion.choices[0].message.content

    @time_function
    def call_api(self, query, model: str = "gpt-4o", system_prompt: str = "", user_message=""):
        logger.debug(f"OpenAI API being called query:{query} , user_message:{user_message}, model:{model}")

        if system_prompt == "":
            system_prompt = "You are a helpful AI assistant."


        completion = self.client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": f"{system_prompt}"},
                {"role": "user", "content": f"{user_message}"}
            ]
        )
        logger.debug(f"OpenAI API Response received")
        return completion.choices[0].message.content
