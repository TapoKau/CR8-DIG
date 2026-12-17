import requests
import sqlite3
from threading import BoundedSemaphore

from uuid import UUID
from fastapi import FastAPI, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware

from src.services.musicbrainz_service import (
    search_recordings,
    format_recording,
    get_sample_relationships
)

from src.acoustic_features import (
    read_pcm_wav, fingerprint_audio, MAX_QUERY_BYTES
)
from src.acoustic_index import index_path, count_recordings, recognise, IndexVersionError

# Limit expensive recognition work to one request at a time in this local prototype.
RECOGNITION_SLOT = BoundedSemaphore(1)

app = FastAPI(
    title="CR8 DIG API",
    description="Music discovery and acoustic investigation",
    version="0.1.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"]
)

@app.get("/")
def root():

    return {
        "application": "CR8 DIG",
        "version": "0.1.0",
        "status": "online"
    }

@app.get("/health")
def health():

    return {
        "status": "healthy"
    }

@app.get("/search")
def search_music(
    q: str = Query(min_length=1, max_length=200),
    limit: int = Query(default=5, ge=1, le=25)
):

    if not q.strip():
        raise HTTPException(
            status_code=400,
            detail="Search query cannot be empty."
        )

    try:

        recordings = search_recordings(
            q.strip(),
            limit
        )

        tracks = [
            format_recording(recording)
            for recording in recordings
        ]

        return {
            "query": q,
            "count": len(tracks),
            "results": tracks
        }

    except requests.RequestException:

        raise HTTPException(
            status_code=503,
            detail="Music service temporarily unavailable."
        )

@app.get("/recordings/{recording_id}/samples")
def discover_samples(recording_id: UUID):

    try:

        relationships = get_sample_relationships(
            str(recording_id)
        )

        return {
            "recording_id": str(recording_id),
            "source": "MusicBrainz",
            "recording": relationships["recording"],
            "samples_from": relationships["samples_from"],
            "sampled_by": relationships["sampled_by"]
        }

    except requests.HTTPError as error:

        if (
            error.response is not None
            and error.response.status_code == 404
        ):
            raise HTTPException(
                status_code=404,
                detail="Recording not found."
            )

        raise HTTPException(
            status_code=503,
            detail="Music service temporarily unavailable."
        )

    except requests.RequestException:

        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve sample relationships."
        )

@app.get("/recognition/library")
def recognition_library():
    try:
        return {"indexed_recordings": count_recordings(index_path())}
    except (sqlite3.Error, ValueError, OSError):
        raise HTTPException(503, "The reference index is unavailable.")


def _recognise_clip(data):
    audio, rate = read_pcm_wav(data)
    return recognise(index_path(), fingerprint_audio(audio, rate))


@app.post("/recognition")
async def recognise_audio(request: Request):
    """Identify a bounded PCM WAV clip against the developer's local index."""
    if request.headers.get("content-type", "").split(";")[0].lower() != "audio/wav":
        raise HTTPException(415, "Send a 16-bit PCM WAV using audio/wav.")
    if not RECOGNITION_SLOT.acquire(blocking=False):
        raise HTTPException(429, "Recognition is busy. Try again shortly.")
    try:
        try:
            length = int(request.headers.get("content-length", "0"))
        except ValueError:
            raise HTTPException(400, "Invalid content length.")
        if length < 0 or length > MAX_QUERY_BYTES:
            raise HTTPException(413, "Audio exceeds the 4 MB limit.")
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_QUERY_BYTES:
                raise HTTPException(413, "Audio exceeds the 4 MB limit.")
            data.extend(chunk)
        try:
            # CPU-intensive work must not block MusicBrainz or health requests.
            return await run_in_threadpool(_recognise_clip, bytes(data))
        except (IndexVersionError, sqlite3.Error, OSError):
            raise HTTPException(503, "The reference index is unavailable.")
        except ValueError as error:
            raise HTTPException(422, str(error))
    finally:
        RECOGNITION_SLOT.release()
