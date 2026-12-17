import requests

from src.services.musicbrainz_service import (
    search_recordings,
    format_recording
)

def main():

    print("CR8 DIG - Music Discovery")
    print("--------------------------")

    query = input(
        "Search for a song or artist: "
    ).strip()

    if not query:
        print("Please enter a search term.")
        return

    try:

        recordings = search_recordings(query)

        if not recordings:
            print("No recordings found.")
            return

        for index, recording in enumerate(
            recordings,
            start=1
        ):

            track = format_recording(recording)

            print(f"\nResult {index}")

            print("Title:", track["title"])
            print("Artist:", track["artist"])
            print("Duration:", track["duration"])
            print("Release:", track["release_date"])
            print("MBID:", track["id"])
            print("Search score:", track["search_score"])

    except requests.RequestException as error:

        print("Music service unavailable.")
        print("Error:", error)

if __name__ == "__main__":
    main()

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