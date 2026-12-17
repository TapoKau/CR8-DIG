import requests
import asyncio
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
from src.deployment import settings_from_env
from src import reference_store

SETTINGS = settings_from_env()

# Limit expensive recognition work to one request at a time in this local prototype.
RECOGNITION_SLOT = BoundedSemaphore(1)

app = FastAPI(
    title="CR8 DIG API",
    description="Music discovery and acoustic investigation",
    version="0.1.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(SETTINGS.origins),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"]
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

def enforce_budget(scope, limit):
    try:
        allowed = reference_store.budget(SETTINGS, scope, limit)
    except reference_store.StoreUnavailable:
        raise HTTPException(503, "The reference index is unavailable.") from None
    if not allowed:
        raise HTTPException(429, "Request limit reached. Try again in a minute.",
                            headers={"Retry-After": "60"})


@app.get("/ready")
def ready():
    return {"status": "ready", "mode": "cloud" if SETTINGS.cloud else "local",
            **recognition_library()}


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

    enforce_budget("metadata", SETTINGS.metadata_limit)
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

    enforce_budget("metadata", SETTINGS.metadata_limit)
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
        return {"indexed_recordings": reference_store.count(SETTINGS)}
    except reference_store.StoreUnavailable:
        raise HTTPException(503, "The reference index is unavailable.")


def _recognise_clip(data):
    audio, rate = read_pcm_wav(data)
    return reference_store.match(SETTINGS, fingerprint_audio(audio, rate))


@app.post("/recognition")
async def recognise_audio(request: Request):
    """Identify a bounded PCM WAV clip against the configured reference index."""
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
        await run_in_threadpool(enforce_budget, "recognition", SETTINGS.recognition_limit)
        data = bytearray()
        try:
            async with asyncio.timeout(15):
                async for chunk in request.stream():
                    if len(data) + len(chunk) > MAX_QUERY_BYTES:
                        raise HTTPException(413, "Audio exceeds the 4 MB limit.")
                    data.extend(chunk)
        except TimeoutError:
            raise HTTPException(408, "Audio upload timed out.") from None
        try:
            # CPU-intensive work must not block MusicBrainz or health requests.
            return await run_in_threadpool(_recognise_clip, bytes(data))
        except reference_store.StoreUnavailable:
            raise HTTPException(503, "The reference index is unavailable.")
        except ValueError as error:
            raise HTTPException(422, str(error))
    finally:
        RECOGNITION_SLOT.release()
