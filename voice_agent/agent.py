import logging
import asyncio
from dotenv import load_dotenv
from livekit.agents import JobContext, JobRequest, WorkerOptions, cli, voice_assistant
from livekit.plugins import openai, deepgram, silero, cartesia
from DocumentController import DocumentController

load_dotenv()

logger = logging.getLogger("voice-agent")
logger.setLevel(logging.INFO)

# Initialize the DocuMentor controller (reusing the same logic as the web chat)
controller = DocumentController()

async def entrypoint(ctx: JobContext):
    logger.info(f"Starting voice agent for room: {ctx.room.name}")

    # Define the core AI capabilities
    # 1. STT: Deepgram (ultra-low latency)
    stt = deepgram.STT()
    
    # 2. LLM: OpenAI/Groq (brain)
    # Note: We wrap the standard LLM call to include RAG context
    llm = openai.LLM(model="gpt-4o-mini") 
    
    # 3. TTS: Cartesia (premium human voice)
    tts = cartesia.TTS()

    # 4. Voice Activity Detection: Silero
    vad = silero.VAD.load()

    # Create the assistant instance
    assistant = voice_assistant.VoiceAssistant(
        vad=vad,
        stt=stt,
        llm=llm,
        tts=tts,
        chat_ctx=openai.ChatContext().append(
            role="system",
            text="You are DocuMentor AI, a professional cognitive document assistant. "
                 "You answer questions based on the documents uploaded to the system. "
                 "Keep your answers concise and conversational, suitable for voice interaction."
        ),
    )

    # Bridge the LLM with our RAG pipeline
    @assistant.on("llm_query")
    def on_llm_query(query: str):
        logger.info(f"Voice Query received: {query}")
        # Perform RAG retrieval
        try:
            # We reuse the existing backend search logic
            res = controller.search_and_retrieve_result(query=query)
            context = res.get('answer', "I couldn't find relevant information in the documents.")
            
            # Update the assistant's context with the retrieved knowledge
            assistant.chat_ctx.append(
                role="assistant",
                text=f"Based on the documents: {context}"
            )
            logger.info("RAG context injected into voice stream")
        except Exception as e:
            logger.error(f"RAG Retrieval failed for voice: {e}")

    # Start the assistant in the room
    assistant.start(ctx.room)
    
    await assistant.say("Hello! I am DocuMentor AI. How can I help you with your documents today?", allow_interruptions=True)

if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))
