import time
import requests

from src.services.musicbrainz_service import (
    search_recordings,
    format_recording,
    get_sample_relationships
)


def main():

    print("CR8 DIG - Sample Discovery")
    print("---------------------------")

    query = input("Search for a song: ").strip()

    if not query:
        print("Please enter a song.")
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

            print(
                f"{index}. {track['title']} "
                f"- {track['artist']}"
            )

        selection = input(
            "\nSelect a recording: "
        ).strip()

        if not selection.isdigit():
            print("Invalid selection.")
            return

        index = int(selection) - 1

        if not 0 <= index < len(recordings):
            print("Invalid selection.")
            return

        selected = format_recording(
            recordings[index]
        )

        print("\nSelected:", selected["title"])
        print("Artist:", selected["artist"])

        # Respect the API rate limit.
        time.sleep(1.1)

        relationships = get_sample_relationships(
            selected["id"]
        )

        print("\nSAMPLES FROM")
        print("---------------------------")

        if relationships["samples_from"]:

            for track in relationships["samples_from"]:

                print(
                    track["title"],
                    "-",
                    track["artist"] or "Artist unavailable"
                )

        else:
            print("No documented recording samples found.")

        print("\nSAMPLED BY")
        print("---------------------------")

        if relationships["sampled_by"]:

            for track in relationships["sampled_by"]:

                print(
                    track["title"],
                    "-",
                    track["artist"] or "Artist unavailable"
                )

        else:
            print("No documented sampled-by recordings found.")

    except requests.RequestException as error:

        print("Music service error:", error)


if __name__ == "__main__":
    main()
    