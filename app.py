from dotenv import load_dotenv
load_dotenv()

from pydantic import BaseModel
from DocumentController import DocumentController
from generation.groq_chat import ChatGroq
from util import setup_logging

from fastapi import FastAPI, UploadFile, HTTPException, status, Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
import uvicorn
import logging
import os
import requests

setup_logging()
logger = logging.getLogger(__name__)
app = FastAPI()

os.makedirs("data/uploads", exist_ok=True)
app.mount("/data/uploads", StaticFiles(directory="data/uploads"), name="uploads")

origins = [
    "http://localhost:3000",  # Local front-end
    "https://www.example.com",
]

# Add middleware to allow cross-origin requests from the specified origins.
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,  # Allows specified origins to make requests.
    allow_credentials=True,
    allow_methods=["*"],  # Allows all methods.
    allow_headers=["*"],  # Allows all headers.
)

controller = DocumentController()
generate = ChatGroq()


logger.info("Starting...")


@app.post("/upload-file")
async def upload_file(key: str, file: UploadFile):
    if os.getenv("USAGE_KEY") != key:
        raise HTTPException(status_code=401, detail="Unauthorized access")
    
    # Determine type
    file_ext = file.filename.split('.')[-1].lower() if '.' in file.filename else ''
    file_type = 'pdf'
    if file_ext in ['png', 'jpg', 'jpeg', 'tiff']:
        file_type = 'image'
    elif file_ext != 'pdf':
        raise HTTPException(status_code=400, detail="Invalid file type. Only PDF and Image files are accepted.")

    try:
        # Save the uploaded file to a directory
        logger.debug(f"Got file {file.filename}. Saving..")
        file_location = f"data/uploads/{file.filename}"
        os.makedirs(os.path.dirname(file_location), exist_ok=True)
        with open(file_location, "wb+") as file_object:
            file_object.write(await file.read())

        doc_id = await controller.process_file_and_store(file_location, file_type=file_type)
        return {"status": "success", "doc_id": str(doc_id), "file_path": file_location, "file_type": file_type}
    except Exception as e:
        logger.error(f"Upload failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/documents")
async def get_documents(key: str, user_id: str = "a84080ee-b3d3-4269-bb8a-ff3887a90edb"):
    if os.getenv("USAGE_KEY") != key:
        raise HTTPException(status_code=401, detail="Unauthorized access")
    from uuid import UUID
    return controller.get_all_documents(UUID(user_id))

@app.delete("/documents/{doc_id}")
async def delete_document(doc_id: str, key: str, user_id: str = "a84080ee-b3d3-4269-bb8a-ff3887a90edb"):
    if os.getenv("DELETE_INDEX_KEY") != key:
        raise HTTPException(status_code=401, detail="Unauthorized access")
    from uuid import UUID
    controller.delete_document(UUID(doc_id), UUID(user_id))
    return Response(status_code=202)


@app.delete("/indexes")
async def delete_index(key: str):
    if os.getenv("DELETE_INDEX_KEY") != key:
        raise HTTPException(status_code=401, detail="Unauthorized access")
    controller.delete_indexes()
    return Response(status_code=202)


from typing import List, Optional
from uuid import UUID

class Question(BaseModel):
    question: str
    selected_doc_ids: Optional[List[UUID]] = None
    reply_to_message_id: Optional[str] = None
    reply_context: Optional[str] = None


class CompareRequest(BaseModel):
    question: str
    selected_doc_ids: List[UUID]


@app.post("/question")
async def question_answer(key: str, body: Question):
    if os.getenv("USAGE_KEY") != key:
        raise HTTPException(status_code=401, detail="Unauthorized access")
        
    try:
        result = controller.search_and_retrieve_result(
            query=body.question,
            selected_doc_ids=body.selected_doc_ids,
            reply_context=body.reply_context
        )
        return result
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Error in /question: {error_msg}")
        if "rate limit" in error_msg.lower() or "429" in error_msg:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS, 
                detail="Groq Rate Limit Exceeded. Please wait a minute before asking another question."
            )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Backend Error: {error_msg}"
        )


@app.post("/compare-documents")
async def compare_documents(key: str, body: CompareRequest):
    if os.getenv("USAGE_KEY") != key:
        raise HTTPException(status_code=401, detail="Unauthorized access")

    logger.info(f"Compare endpoint received: question={body.question}, selected_doc_ids={body.selected_doc_ids}, type={type(body.selected_doc_ids)}")
    
    try:
        result = controller.compare_documents(
            query=body.question,
            selected_doc_ids=body.selected_doc_ids,
        )
        return result
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Error in /compare-documents: {error_msg}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Comparison failed: {error_msg}"
        )


@app.get("/memory")
async def get_memory(key: str, user_id: str = "a84080ee-b3d3-4269-bb8a-ff3887a90edb"):
    if os.getenv("USAGE_KEY") != key:
        raise HTTPException(status_code=401, detail="Unauthorized access")

    from uuid import UUID
    return controller.get_research_memory(UUID(user_id))


@app.delete("/memory")
async def clear_memory(key: str, user_id: str = "a84080ee-b3d3-4269-bb8a-ff3887a90edb"):
    if os.getenv("DELETE_INDEX_KEY") != key:
        raise HTTPException(status_code=401, detail="Unauthorized access")

    from uuid import UUID
    controller.clear_research_memory(UUID(user_id))
    return Response(status_code=202)

@app.get("/voice/token")
async def get_voice_token():
    """Generates a LiveKit access token for voice interaction."""
    # Ensure keys are loaded from env
    api_key = os.getenv('LIVEKIT_API_KEY')
    api_secret = os.getenv('LIVEKIT_API_SECRET')
    
    if not api_key or not api_secret:
        # Fallback for dev if keys not set yet
        api_key = "devkey"
        api_secret = "secret"
    
    from livekit import api
    import uuid
    
    identity = f"user_{uuid.uuid4().hex[:8]}"
    room_name = "documenai_voice_room"
    
    token = api.AccessToken(api_key, api_secret) \
        .with_identity(identity) \
        .with_grants(api.VideoGrants(
            room_join=True,
            room=room_name,
        ))
    
    return {"token": token.to_jwt(), "url": os.getenv('LIVEKIT_URL', 'ws://localhost:7880'), "room": room_name}


@app.post("/speech-to-text")
async def speech_to_text(key: str, file: UploadFile):
    if os.getenv("USAGE_KEY") != key:
        raise HTTPException(status_code=401, detail="Unauthorized access")

    api_key = os.getenv("DEEPGRAM_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="Speech transcription is not configured")

    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="No audio data received")

    params = {
        "model": "nova-3",
        "language": "multi",
        "smart_format": "true",
        "punctuate": "true",
        "detect_language": "true",
    }

    headers = {
        "Authorization": f"Token {api_key}",
        "Content-Type": file.content_type or "audio/webm",
    }

    response = requests.post(
        "https://api.deepgram.com/v1/listen",
        params=params,
        headers=headers,
        data=audio_bytes,
        timeout=60,
    )
    response.raise_for_status()

    payload = response.json()
    results = payload.get("results", {})
    channels = results.get("channels", [])
    alternatives = channels[0].get("alternatives", []) if channels else []
    transcript = alternatives[0].get("transcript", "") if alternatives else ""

    return {
        "text": transcript,
        "language": payload.get("metadata", {}).get("detected_language")
            or payload.get("metadata", {}).get("language"),
        "raw": payload,
    }




if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
