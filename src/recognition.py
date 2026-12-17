from collections import defaultdict, Counter

class RecognitionEngine:

    def __init__(self):

        self.index = defaultdict(list)

    def register_recording(
        self,
        recording_id,
        fingerprints
    ):

        for fingerprint, timestamp in fingerprints:

            self.index[fingerprint].append(
                (recording_id, timestamp)
            )

    def recognise(
        self,
        query_fingerprints
    ):

        votes = Counter()

        for fingerprint, query_time in query_fingerprints:

            matches = self.index.get(
                fingerprint,
                []
            )

            for recording_id, reference_time in matches:

                offset = reference_time - query_time

                votes[(recording_id, offset)] += 1

        if not votes:
            return None

        best_match, match_count = votes.most_common(1)[0]

        recording_id, offset = best_match

        return {
            "recording_id": recording_id,
            "offset_frames": offset,
            "matching_fingerprints": match_count
        }