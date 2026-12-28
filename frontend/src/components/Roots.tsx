import { useState } from "react";
import { genres, influences, traceInfluence } from "../data/roots";
import type { Edge, Genre } from "../data/roots";

function Evidence({ edge }: { edge: Edge }) {
    return <div className="root-source">
        <strong>{edge.from} → {edge.to}</strong>
        <p>{edge.note} <a href={edge.url} target="_blank" rel="noreferrer">{edge.source} ↗</a></p>
    </div>;
}

export default function Roots() {
    const [genre, setGenre] = useState<Genre>("Hip-hop");
    const [destination, setDestination] = useState<Genre | "">("");
    const earlier = influences.filter(edge => edge.to === genre);
    const later = influences.filter(edge => edge.from === genre);
    const path = destination ? traceInfluence(genre, destination) : null;

    function chooseGenre(name: Genre) {
        setGenre(name);
        if (destination === name) setDestination("");
    }

    return <section className="view-panel">
        <h2>Roots</h2>
        <div className="genre-select">
            <label htmlFor="genre">Explore a genre</label>
            <select id="genre" value={genre} onChange={event => chooseGenre(event.target.value as Genre)}>
                {genres.map(name => <option key={name}>{name}</option>)}
            </select>
        </div>
        <div className="roots-graph">
            <h3>Influences</h3>
            <div className="genre-branches">
                {earlier.map(edge => <button className="genre-node" key={edge.from}
                    onClick={() => chooseGenre(edge.from)}>{edge.from}</button>)}
                {!earlier.length && <p className="subtle">No earlier genres documented here yet.</p>}
            </div>
            <div className="graph-connector" aria-hidden="true"><span>↓</span></div>
            <div className="genre-focus">{genre}</div>
            <div className="graph-connector" aria-hidden="true"><span>↓</span></div>
            <h3>Influenced</h3>
            <div className="genre-branches">
                {later.map(edge => <button className="genre-node" key={edge.to}
                    onClick={() => chooseGenre(edge.to)}>{edge.to}</button>)}
                {!later.length && <p className="subtle">No later genres documented here yet.</p>}
            </div>
        </div>
        <div className="genre-select">
            <label htmlFor="genre-destination">Trace an influence path</label>
            <select id="genre-destination" value={destination}
                onChange={event => setDestination(event.target.value as Genre | "")}>
                <option value="">Choose a destination</option>
                {genres.filter(name => name !== genre).map(name => <option key={name}>{name}</option>)}
            </select>
        </div>
        {destination && <section className="root-path" aria-live="polite">
            {path?.length ? <>
                <ol className="influence-path" aria-label="Documented influence path">
                    <li>{genre}</li>
                    {path.map(edge => <li key={edge.to}>{edge.to}</li>)}
                </ol>
                <p className="subtle">One shortest documented path, not exclusive ancestry.</p>
                {path.map(edge => <Evidence key={edge.from + edge.to} edge={edge}/>)}
            </> : <p className="subtle">No directed path documented from {genre} to {destination}.</p>}
        </section>}
        <details className="root-sources">
            <summary>Sources for {genre}</summary>
            {[...earlier, ...later].map(edge => <Evidence key={edge.from + edge.to} edge={edge}/>)}
        </details>
        <p className="subtle">Selected historical influences, not track-level sample claims.</p>
    </section>;
}
