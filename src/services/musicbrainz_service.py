import requests

BASE_URL = "https://musicbrainz.org/ws/2"

HEADERS = {
    "User-Agent": "CR8-DIG/0.1 (Tshepokau58@gmail.com)"
}

def search_recordings(query, limit=5):

    endpoint = f"{BASE_URL}/recording"

    parameters = {
        "query": query,
        "fmt": "json",
        "limit": limit
    }

    response = requests.get(
        endpoint,
        params=parameters,
        headers=HEADERS,
        timeout=15
    )

    response.raise_for_status()

    return response.json().get("recordings", [])

def format_recording(recording):

    artist_credits = recording.get(
        "artist-credit", []
    )

    artists = "".join(
        credit.get("name", "")
        + credit.get("joinphrase", "")
        for credit in artist_credits
    )

    duration_ms = recording.get("length")

    return {
        "id": recording.get("id"),
        "title": recording.get("title"),
        "artist": artists,
        "duration": (
            duration_ms / 1000
            if duration_ms is not None
            else None
        ),
        "release_date": recording.get(
            "first-release-date"
        ),
        "search_score": recording.get("score")
    }

def get_sample_relationships(recording_id):

    endpoint = f"{BASE_URL}/recording/{recording_id}"

    parameters = {
        "inc": "recording-rels+artist-credits",
        "fmt": "json"
    }

    response = requests.get(
        endpoint,
        params=parameters,
        headers=HEADERS,
        timeout=15
    )

    response.raise_for_status()

    data = response.json()

    samples_from = []
    sampled_by = []

    for relation in data.get("relations", []):

        if relation.get("type") != "samples material":
            continue

        recording = relation.get("recording")

        if not recording:
            continue

        track = format_recording(recording)

        track["source"] = "MusicBrainz"

        if relation.get("direction") == "forward":

            samples_from.append(track)

        elif relation.get("direction") == "backward":

            sampled_by.append(track)

    return {
        "samples_from": samples_from,
        "sampled_by": sampled_by
    }