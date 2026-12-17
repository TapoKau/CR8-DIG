// A small editorial starter graph, not a complete or inferred genre taxonomy.
export const genres = [
    "Hip-hop", "Funk", "Disco", "Salsa", "Soul", "Jazz", "Afrobeat",
    "West African traditions", "House", "Kwaito", "Amapiano", "Gqom",
] as const;
export type Genre = typeof genres[number];

type Edge = { from: Genre; to: Genre; note: string; source: string; url: string };
const smithsonian = "https://www.americanhistory.si.edu/explore/stories/sazon-hip-hop";
const breaks = "https://postalmuseum.si.edu/stamp-stories-hip-hop";
const saHouse = "https://theconversation.com/south-africas-dance-music-craze-amapiano-could-conquer-the-world-if-its-stars-step-up-192417";
const afrobeat = "https://theconversation.com/from-nigeria-to-the-world-afrobeats-is-having-a-global-moment-179910";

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
    { from: "House", to: "Gqom", note: "Durban's gqom emerged from South African house experimentation.", source: "The Conversation", url: saHouse },
];
