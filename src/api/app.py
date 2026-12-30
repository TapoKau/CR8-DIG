import requests
import asyncio
import logging
import os
from typing import Literal
from contextlib import contextmanager
from time import perf_counter
from uuid import uuid4
from threading import BoundedSemaphore

from uuid import UUID
from fastapi import FastAPI, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware

from src.services.musicbrainz_service import (
    MusicServiceUnavailable,
    search_recordings,
    format_recording,
    get_sample_relationships
)

from src.acoustic_features import (
    read_pcm_wav, fingerprint_audio, MAX_QUERY_BYTES
)
from src.deployment import settings_from_env
from src import reference_store, metadata_cache
from src.ml_runtime import configured_catalogue
from src.metric_runtime import configured_catalogue as configured_metric_catalogue

SETTINGS = settings_from_env()
# The administrator must opt into a validated local catalogue or the fixed
# original-signal preview. A bad explicit configuration fails closed.
try:
    ML_CATALOGUE = configured_catalogue(os.environ)
    METRIC_CATALOGUE = configured_metric_catalogue(os.environ)
except (ValueError, OSError):
    raise RuntimeError("Configured experimental catalogue is unavailable or invalid.") from None

# Limit expensive recognition work to one request at a time in this local prototype.
RECOGNITION_SLOT = BoundedSemaphore(1)
# MusicBrainz serializes requests while calling the network. Bound the waiting
# handlers so an upstream outage cannot consume the entire AnyIO thread pool.
METADATA_SLOTS = BoundedSemaphore(2)
DIAGNOSTIC_SLOTS = BoundedSemaphore(2)
LOGGER = logging.getLogger("uvicorn.error")


@contextmanager
def limited_slot(semaphore):
    if not semaphore.acquire(blocking=False):
        raise HTTPException(429, "Service is busy. Try again shortly.",
                            headers={"Retry-After": "5"})
    try:
        yield
    finally:
        semaphore.release()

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
    allow_headers=["Content-Type"],
    expose_headers=["Retry-After", "X-Request-ID"]
)

@app.middleware("http")
async def privacy_safe_request_log(request: Request, call_next):
    # Generate our own correlation ID; never trust or log an attacker-supplied ID.
    request_id = uuid4().hex
    request.state.request_id = request_id
    start = perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    # Use the route template, not the URL or query string. No audio, titles,
    # database credentials, IP addresses or user-supplied values are recorded.
    route = request.scope.get("route")
    LOGGER.info("request_id=%s method=%s route=%s status=%s duration_ms=%.1f",
                request_id, request.method, getattr(route, "path", "unmatched"),
                response.status_code, (perf_counter() - start) * 1000)
    return response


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


def metadata_unavailable(request: Request, error: MusicServiceUnavailable):
    # Diagnostic fields come from our fixed error categories, not from the
    # provider's response body, exception string, URL or the user's search.
    LOGGER.warning(
        "request_id=%s provider=musicbrainz reason=%s upstream_status=%s retry_after=%s",
        request.state.request_id, error.reason, error.upstream_status, error.retry_after,
    )
    headers = {"Retry-After": str(error.retry_after)} if error.retry_after else None
    return HTTPException(503, "Music service temporarily unavailable.", headers=headers)


def optional_cache(request, operation, *args):
    if SETTINGS.metadata_cache:
        try:
            return operation(SETTINGS, *args)
        except metadata_cache.CacheUnavailable:
            # A missing migration or unavailable cache must not masquerade
            # as an empty catalogue or disable the otherwise healthy API.
            LOGGER.warning("request_id=%s metadata_cache=unavailable", request.state.request_id)
    return None


@app.get("/search")
def search_music(
    request: Request,
    q: str = Query(min_length=1, max_length=200),
    limit: int = Query(default=5, ge=1, le=25)
):

    if not q.strip():
        raise HTTPException(
            status_code=400,
            detail="Search query cannot be empty."
        )

    with limited_slot(METADATA_SLOTS):
        enforce_budget("metadata", SETTINGS.metadata_limit)
        try:
            recordings = search_recordings(q.strip(), limit)
        except MusicServiceUnavailable as error:
            failure = metadata_unavailable(request, error)
            cached = optional_cache(request, metadata_cache.search, q.strip(), limit)
            if cached:
                return {"query": q, "count": len(cached["results"]), **cached}
            raise failure from None
        except requests.RequestException:
            raise HTTPException(503, "Music service temporarily unavailable.") from None

    return {
        "query": q,
        "count": len(recordings),
        "results": [format_recording(recording) for recording in recordings],
    }

@app.get("/recordings/{recording_id}/samples")
def discover_samples(request: Request, recording_id: UUID):

    with limited_slot(METADATA_SLOTS):
        enforce_budget("metadata", SETTINGS.metadata_limit)
        try:
            relationships = get_sample_relationships(str(recording_id))
        except MusicServiceUnavailable as error:
            failure = metadata_unavailable(request, error)
            relationships = optional_cache(request, metadata_cache.relationships, str(recording_id))
            if relationships is None:
                raise failure from None
        except requests.HTTPError as error:
            if error.response is not None and error.response.status_code == 404:
                raise HTTPException(404, "Recording not found.") from None
            raise HTTPException(503, "Music service temporarily unavailable.") from None
        except requests.RequestException:
            raise HTTPException(503, "Unable to retrieve sample relationships.") from None
        else:
            # Never write a degraded or failed response back as fresh evidence.
            optional_cache(request, metadata_cache.store, str(recording_id), relationships)

    return {
        "recording_id": str(recording_id),
        "source": "MusicBrainz",
        "recording": relationships["recording"],
        "samples_from": relationships["samples_from"],
        "sampled_by": relationships["sampled_by"],
        **({"cache": relationships["cache"]} if "cache" in relationships else {}),
    }


@app.get("/recognition/library")
def recognition_library():
    with limited_slot(DIAGNOSTIC_SLOTS):
        enforce_budget("diagnostics", 120)
        try:
            result = {"indexed_recordings": reference_store.count(SETTINGS)}
            if ML_CATALOGUE is not None:
                result["experimental_indexed_recordings"] = len(ML_CATALOGUE.references)
            if METRIC_CATALOGUE is not None:
                result["metric_indexed_recordings"] = len(METRIC_CATALOGUE.references)
            return result
        except reference_store.StoreUnavailable:
            raise HTTPException(503, "The reference index is unavailable.") from None


def _recognise_clip(data, mode="exact"):
    audio, rate = read_pcm_wav(data)
    if mode == "metric":
        return METRIC_CATALOGUE.identify(audio, rate)
    if mode == "experimental":
        return ML_CATALOGUE.identify(audio, rate)
    result = reference_store.match(SETTINGS, fingerprint_audio(audio, rate))
    # Keep the legacy exact-response contract; advertise the optional second
    # search only when a validated catalogue really is loaded.
    if ML_CATALOGUE is not None:
        result["experimental_available"] = True
    if METRIC_CATALOGUE is not None:
        result["metric_available"] = True
    return result


@app.post("/recognition")
async def recognise_audio(request: Request, mode: Literal["exact", "experimental", "metric"] = "exact"):
    """Search exact hashes or explicitly request the separate experimental catalogue."""
    if mode == "metric" and METRIC_CATALOGUE is None:
        raise HTTPException(503, "V2 sample search is not configured.")
    if mode == "experimental" and ML_CATALOGUE is None:
        raise HTTPException(503, "Experimental sample search is not configured.")
    if request.headers.get("content-type", "").split(";")[0].lower() != "audio/wav":
        raise HTTPException(415, "Send a 16-bit PCM WAV using audio/wav.")
    if not RECOGNITION_SLOT.acquire(blocking=False):
        raise HTTPException(429, "Recognition is busy. Try again shortly.",
                            headers={"Retry-After": "5"})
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
            return await run_in_threadpool(_recognise_clip, bytes(data), mode)
        except reference_store.StoreUnavailable:
            raise HTTPException(503, "The reference index is unavailable.")
        except ValueError as error:
            # read_pcm_wav only emits predefined input-validation messages.
            raise HTTPException(422, str(error)) from None
    finally:
        RECOGNITION_SLOT.release()
