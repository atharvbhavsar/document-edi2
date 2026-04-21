import logging
import asyncio
from typing import Annotated
from dotenv import load_dotenv
from livekit.agents import JobContext, JobRequest, WorkerOptions, cli, voice_assistant, llm
from livekit.plugins import openai, deepgram, silero, cartesia
from DocumentController import DocumentController

load_dotenv()

logger = logging.getLogger("voice-agent")
logger.setLevel(logging.INFO)

# Initialize the DocuMentor controller
controller = DocumentController()

class AssistantFunctions(llm.FunctionContext):
    """Functions that the voice AI can call to interact with the RAG system."""

    @llm.ai_callable(description="Search the uploaded documents for specific information to answer user questions.")
    async def search_documents(
        self,
        query: Annotated[str, llm.TypeInfo(description="The search query to look up in the documents")]
    ):
        logger.info(f"RAG Search requested by Voice AI: {query}")
        try:
            # Reusing the existing robust RAG pipeline
            res = controller.search_and_retrieve_result(query=query)
            answer = res.get('answer', "No relevant information found in the documents.")
            return f"Information from documents: {answer}"
        except Exception as e:
            logger.error(f"Voice RAG Search failed: {e}")
            return "Error searching documents."

async def entrypoint(ctx: JobContext):
    logger.info(f"Starting Multi-lingual Voice RAG agent for room: {ctx.room.name}")

    await ctx.connect()

    # 1. STT: Deepgram (Optimized for Multi-lingual Auto-detection)
    stt = deepgram.STT(
        model="nova-3",
        language="multi",
        smart_format=True,
    )
    
    # 2. LLM: OpenAI (GPT-4o handles function calling perfectly)
    llm_engine = openai.LLM(model="gpt-4o-mini") 
    
    # 3. TTS: Cartesia (Using Sonic-Multilingual for Hindi/Marathi support)
    tts = cartesia.TTS(model="sonic-multilingual")
    
    # 4. VAD: Silero
    vad = silero.VAD.load()

    # Define the initial instructions for the AI
    initial_ctx = llm.ChatContext().append(
        role="system",
        text=(
            "You are DocuMentor AI, a professional voice assistant. "
            "Your goal is to help users understand their documents through voice. "
            "You have a tool called `search_documents`. Always use it whenever a user asks a question about their files. "
            "IMPORTANT: You are multi-lingual. If the user speaks in Hindi, Marathi, or any other language, "
            "detect it, and respond fluently in that SAME language. "
            "Keep your spoken responses short, friendly, and conversational."
        )
    )

    # Create the assistant instance with Function Context
    assistant = voice_assistant.VoiceAssistant(
        vad=vad,
        stt=stt,
        llm=llm_engine,
        tts=tts,
        chat_ctx=initial_ctx,
        fnc_ctx=AssistantFunctions(),
    )

    # Start the assistant in the room
    assistant.start(ctx.room)
    
    await assistant.say(
        "नमस्ते! मैं DocuMentor AI हूँ। मैं आपकी फ़ाइलों को समझने में आपकी कैसे मदद कर सकता हूँ?", 
        allow_interruptions=True
    )

if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))
