// Editorial influence graph, not a complete taxonomy or a set of sample claims.
export const genres = [
    "Hip-hop", "Funk", "Disco", "Salsa", "Soul", "Jazz", "Afrobeat",
    "West African traditions", "House", "Kwaito", "Amapiano", "Gqom",
    "Blues", "Gospel", "Rhythm and blues", "Swing", "Rock and roll",
    "Jamaican sound systems", "Ska", "Rocksteady", "Reggae", "diBacardi",
] as const;
export type Genre = typeof genres[number];

export type Edge = { from: Genre; to: Genre; note: string; source: string; url: string };
const smithsonian = "https://www.americanhistory.si.edu/explore/stories/sazon-hip-hop";
const breaks = "https://postalmuseum.si.edu/stamp-stories-hip-hop";
const saHouse = "https://theconversation.com/south-africas-dance-music-craze-amapiano-could-conquer-the-world-if-its-stars-step-up-192417";
const afrobeat = "https://theconversation.com/from-nigeria-to-the-world-afrobeats-is-having-a-global-moment-179910";

const rnb = "https://folklife.si.edu/magazine/freedom-sounds-tell-it-like-it-is-a-history-of-rhythm-and-blues";
const rock = "https://music.si.edu/story/rb-trivia-rhythm-and-blues-or-rock-and-roll";
const soul = "https://folkways-media.si.edu/docs/folkways/artwork/SFW47003.pdf#page=18";
const chicago = "https://www.si.edu/object/dancing-epiphanies-house-music-dj-duane-powells-sunday-service%3Aposts_4cb23fdb9a66ebab9028424e46d832f2";
const jamaica = "https://ich.unesco.org/en/RL/reggae-music-of-jamaica-01398";
const piano = "https://newsroom.spotify.com/2024-06-13/amapianos-origins-taking-root-at-home-then-spreading-seeds-globally/";

export const influences: Edge[] = [
    { from: "Funk", to: "Hip-hop", note: "Funk records provided drum breaks for early DJs.", source: "Smithsonian", url: breaks },
    { from: "Disco", to: "Hip-hop", note: "Disco grooves were part of the early Bronx DJ sound.", source: "Smithsonian", url: smithsonian },
    { from: "Salsa", to: "Hip-hop", note: "Latin percussion helped shape the Bronx's musical environment.", source: "Smithsonian", url: smithsonian },
    { from: "Soul", to: "Funk", note: "Soul performers such as James Brown helped develop funk.", source: "Smithsonian", url: breaks },
    { from: "Jazz", to: "Afrobeat", note: "Jazz contributed to Fela Kuti's blended sound.", source: "The Conversation", url: afrobeat },
    { from: "Funk", to: "Afrobeat", note: "Funk was one of Afrobeat's musical influences.", source: "The Conversation", url: afrobeat },
    { from: "West African traditions", to: "Afrobeat", note: "Regional chants and rhythms informed Afrobeat.", source: "The Conversation", url: afrobeat },
    { from: "House", to: "Kwaito", note: "South African musicians adapted international house into a local sound.", source: "The Conversation", url: "https://theconversation.com/game-changer-mandoza-defied-south-africas-elitist-cultural-norms-65916" },
    { from: "House", to: "Amapiano", note: "Local house experimentation helped shape amapiano.", source: "The Conversation", url: saHouse },
    { from: "Jazz", to: "Amapiano", note: "Jazz-influenced melodic passages are part of amapiano's sound.", source: "The Conversation", url: saHouse },
    { from: "Blues", to: "Rhythm and blues", note: "Blues piano, guitar and vocal traditions helped shape early R&B.", source: "Smithsonian", url: rnb },
    { from: "Gospel", to: "Rhythm and blues", note: "Sacred vocal traditions were among the foundations of R&B.", source: "Smithsonian", url: rnb },
    { from: "Swing", to: "Rhythm and blues", note: "Big-band swing influenced the horn-driven jump blues sound.", source: "Smithsonian", url: rnb },
    { from: "Rhythm and blues", to: "Rock and roll", note: "Early rock and roll developed in close relationship with R&B.", source: "Smithsonian", url: rock },
    { from: "Gospel", to: "Rock and roll", note: "Black gospel vocal traditions informed early rock and roll.", source: "Smithsonian", url: rock },
    { from: "Rhythm and blues", to: "Soul", note: "Soul developed from R&B traditions, with distinctive vocal expression.", source: "Smithsonian Folkways", url: soul },
    { from: "Gospel", to: "Soul", note: "Gospel vocal approaches shaped secular soul performance.", source: "Smithsonian Folkways", url: soul },
    { from: "Disco", to: "House", note: "Disco was part of the musical palette of early Chicago house DJs.", source: "Smithsonian", url: chicago },
    { from: "Soul", to: "House", note: "Chicago's Warehouse DJs incorporated soul into their dance sets.", source: "Smithsonian", url: chicago },
    { from: "Gospel", to: "House", note: "Gospel also formed part of early house DJ culture.", source: "Smithsonian", url: chicago },
    { from: "Jamaican sound systems", to: "Hip-hop", note: "Kool Herc brought aspects of Jamaican sound-system culture to the Bronx.", source: "Smithsonian", url: breaks },
    { from: "Rhythm and blues", to: "Ska", note: "Jamaican musicians absorbed North American R&B while developing ska.", source: "UNESCO", url: jamaica },
    { from: "Ska", to: "Rocksteady", note: "The Jamaican ska sound developed into the slower rocksteady style.", source: "UNESCO", url: jamaica },
    { from: "Rocksteady", to: "Reggae", note: "Rocksteady was an important precursor to reggae.", source: "UNESCO", url: jamaica },
    { from: "Soul", to: "Reggae", note: "North American soul was one influence on Jamaican reggae.", source: "UNESCO", url: jamaica },
    { from: "Kwaito", to: "Amapiano", note: "Amapiano builds in part on kwaito's bass and harmonic vocabulary.", source: "Spotify editorial", url: piano },
    { from: "Gospel", to: "Amapiano", note: "Gospel is among the influences on amapiano's melodies and vocals.", source: "Spotify editorial", url: piano },
    { from: "diBacardi", to: "Amapiano", note: "Pretoria's diBacardi contributes to amapiano's rhythmic heritage.", source: "Spotify editorial", url: piano },
    { from: "House", to: "Gqom", note: "Durban's gqom emerged from South African house experimentation.", source: "The Conversation", url: saHouse },
];


/**
 * Breadth-first search finds one shortest directed chain of documented edges.
 * The visited set prevents cycles; this is not a claim of exclusive ancestry.
 * A missing path means the editorial graph lacks evidence, not no influence.
 */
export function traceInfluence(from: Genre, to: Genre, edges: readonly Edge[] = influences): Edge[] | null {
    if (from === to) return [];
    const visited = new Set<Genre>([from]);
    const queue: { genre: Genre; path: Edge[] }[] = [{ genre: from, path: [] }];
    for (let i = 0; i < queue.length; i++) {
        const { genre, path } = queue[i];
        for (const edge of edges) {
            if (edge.from !== genre || visited.has(edge.to)) continue;
            const next = [...path, edge];
            if (edge.to === to) return next;
            visited.add(edge.to);
            queue.push({ genre: edge.to, path: next });
        }
    }
    return null;
}
