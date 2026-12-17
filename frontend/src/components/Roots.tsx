import { useState } from "react";
import { genres, influences } from "../data/roots";
import type { Genre } from "../data/roots";

export default function Roots() {
    const [genre, setGenre] = useState<Genre>("Hip-hop");
    const earlier = influences.filter(edge => edge.to === genre);
    const later = influences.filter(edge => edge.from === genre);
    return <section className="view-panel">
        <h2>Roots</h2>
        <div className="genre-select">
            <label htmlFor="genre">Explore a genre</label>
            <select id="genre" value={genre} onChange={event => setGenre(event.target.value as Genre)}>
                {genres.map(name => <option key={name}>{name}</option>)}
            </select>
        </div>
        <div className="roots-graph">
            <h3>Influences</h3>
            <div className="genre-branches">
                {earlier.map(edge => <button className="genre-node" key={edge.from}
                    onClick={() => setGenre(edge.from)}>{edge.from}</button>)}
                {!earlier.length && <p className="subtle">No earlier genres in this starter graph.</p>}
            </div>
            <div className="graph-connector" aria-hidden="true"><span>↓</span></div>
            <div className="genre-focus">{genre}</div>
            <div className="graph-connector" aria-hidden="true"><span>↓</span></div>
            <h3>Influenced</h3>
            <div className="genre-branches">
                {later.map(edge => <button className="genre-node" key={edge.to}
                    onClick={() => setGenre(edge.to)}>{edge.to}</button>)}
                {!later.length && <p className="subtle">No later genres in this starter graph.</p>}
            </div>
        </div>
        <div className="root-sources">
            {[...earlier, ...later].map(edge => <div className="root-source" key={edge.from + edge.to}>
                <strong>{edge.from} → {edge.to}</strong>
                <p>{edge.note} <a href={edge.url} target="_blank" rel="noreferrer">{edge.source} ↗</a></p>
            </div>)}
        </div>
        <p className="subtle">Selected historical influences, not a complete family tree or track-level sample claims.</p>
    </section>;
}
