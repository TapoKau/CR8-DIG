import hashlib

def generate_fingerprints(
    frequency_indices,
    time_indices,
    fan_value=5,
    min_time_delta=1,
    max_time_delta=100
):
    """
    Generate acoustic fingerprints
    from spectral peak relationships.
    """

    fingerprints = []

    peaks = sorted(
        zip(time_indices, frequency_indices)
    )

    for i in range(len(peaks)):

        time1, frequency1 = peaks[i]

        for j in range(
            1,
            fan_value + 1
        ):

            if i + j >= len(peaks):
                break

            time2, frequency2 = peaks[i + j]

            time_delta = time2 - time1

            if (
                min_time_delta
                <= time_delta
                <= max_time_delta
            ):

                data = (
                    f"{frequency1}|"
                    f"{frequency2}|"
                    f"{time_delta}"
                )

                fingerprint = hashlib.sha256(
                    data.encode()
                ).hexdigest()

                fingerprints.append(
                    (fingerprint, int(time1))
                )

    return fingerprints