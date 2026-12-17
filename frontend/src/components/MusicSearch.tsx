import type useMusicSearch
    from "../hooks/useMusicSearch";

interface MusicSearchProps {
    music: ReturnType<typeof useMusicSearch>;
}

export default function MusicSearch({
    music
}: MusicSearchProps) {

    return (

        <section className="music-search">

            <form
                className="music-search-form"
                onSubmit={(event) => {
                    event.preventDefault();
                    void music.search();
                }}
            >

                <input
                    className="search-bar"
                    type="search"
                    placeholder="Search songs or artists"
                    aria-label="Search songs or artists"
                    value={music.query}
                    onChange={(event) =>
                        music.setQuery(event.target.value)
                    }
                />

                <button
                    type="submit"
                    className="search-submit"
                    disabled={
                        music.loading ||
                        !music.query.trim()
                    }
                >
                    Search
                </button>

            </form>

            {music.loading && (
                <p role="status">
                    Searching...
                </p>
            )}

            {music.error && (
                <p className="error-message" role="alert">
                    {music.error}
                </p>
            )}

            {music.hasSearched &&
                music.results.length === 0 && (
                    <p>No recordings found.</p>
                )
            }

            <div className="search-results">

                {music.results.map((track) => (

                    <button
                        key={track.id}
                        className="track-result"
                        disabled={music.loading}
                        onClick={() =>
                            void music.selectTrack(track)
                        }
                    >

                        <strong>{track.title}</strong>

                        <span>{track.artist}</span>

                    </button>

                ))}

            </div>

            {music.relationships && (

                <div className="sample-results">

                    <h3>Samples from</h3>

                    {music.relationships.samples_from
                        .length === 0 && (
                            <p>
                                No documented samples found.
                            </p>
                        )
                    }

                    {music.relationships.samples_from.map(
                        (track) => (
                            <div
                                className="sample-track"
                                key={track.id}
                            >
                                <strong>
                                    {track.title}
                                </strong>
                                <span>
                                    {track.artist}
                                </span>
                            </div>
                        )
                    )}

                    <h3>Sampled by</h3>

                    {music.relationships.sampled_by
                        .length === 0 && (
                            <p>
                                No documented relationships found.
                            </p>
                        )
                    }

                    {music.relationships.sampled_by.map(
                        (track) => (
                            <div
                                className="sample-track"
                                key={track.id}
                            >
                                <strong>
                                    {track.title}
                                </strong>
                                <span>
                                    {track.artist}
                                </span>
                            </div>
                        )
                    )}

                    <small>
                        Source: MusicBrainz
                    </small>

                </div>

            )}

        </section>
    );
}