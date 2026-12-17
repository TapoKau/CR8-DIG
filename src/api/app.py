import requests

from uuid import UUID
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from src.services.musicbrainz_service import (
    search_recordings,
    format_recording,
    get_sample_relationships
)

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
    allow_methods=["GET"],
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