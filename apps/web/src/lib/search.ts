import { createApiClient } from "@vessel-tracker/api-client";
import type { Area, Language } from "./catalog";

export const searchMessages = {
  hu: {
    label: "Hajónév vagy azonosító",
    button: "Keresés",
    title: "Hajókeresés",
    back: "Vissza a kereséshez",
    area: "Vízterület",
    selectArea: "Válassz vízterületet",
    invalidArea: "Válassz érvényes vízterületet a kereséshez.",
    prompt: "Adj meg legalább két karaktert.",
    loading: "Keresés folyamatban…",
    empty: (q: string) =>
      `Nincs találat a „${q}” keresésre. Próbálj más keresést vagy válts vízterületet.`,
    suggestions: "Mit tehetsz?",
    searchTip:
      "Ellenőrizd a helyesírást, vagy keress a név egy részére vagy azonosítóra.",
    otherArea: (area: string) => `Keresés a másik vízterületen: ${area}`,
    browse: "Hajókatalógus megtekintése",
    ports: "Kikötők és vízi létesítmények megtekintése",
    correction: "Hiányzó hajó bejelentése",
    correctionHelp:
      "Írd le a hajó nevét vagy azonosítóját és vízterületét. Ne adj meg személyes vagy bizalmas adatot.",
    correctionLabel: "Észrevétel",
    correctionSubmit: "Észrevétel beküldése",
    error: "A keresés nem érhető el. Próbáld újra később.",
    found: (count: number) => `Találatok: ${count}.`,
    unavailable: "Adatlap nem érhető el: nincs név támogatott nyelven.",
    hint: "A másik vízterületen található egyezés.",
    more: "További találatok lehetnek. Pontosítsd a keresést.",
    nojs: "A kereséshez JavaScript szükséges.",
  },
  en: {
    label: "Vessel name or identifier",
    button: "Search",
    title: "Vessel search",
    back: "Back to search",
    area: "Waterway",
    selectArea: "Select a waterway",
    invalidArea: "Select a valid waterway to search.",
    prompt: "Enter at least two characters.",
    loading: "Searching…",
    empty: (q: string) =>
      `No results for “${q}”. Try another search or switch waterways.`,
    suggestions: "What can you do?",
    searchTip:
      "Check the spelling, or search for part of the name or an identifier.",
    otherArea: (area: string) => `Search the other waterway: ${area}`,
    browse: "Browse the vessel catalogue",
    ports: "Browse ports and waterway facilities",
    correction: "Report a missing vessel",
    correctionHelp:
      "Describe the vessel name or identifier and waterway. Do not include personal or confidential information.",
    correctionLabel: "Suggestion",
    correctionSubmit: "Send suggestion",
    error: "Search is unavailable. Please try again later.",
    found: (count: number) => `Results: ${count}.`,
    unavailable: "Detail unavailable: no name in a supported language.",
    hint: "There are matches in the other waterway.",
    more: "There may be more results. Refine your search.",
    nojs: "JavaScript is required for search.",
  },
  de: {
    label: "Schiffsname oder Kennung",
    button: "Suchen",
    title: "Schiffssuche",
    back: "Zurück zur Suche",
    area: "Gewässer",
    selectArea: "Gewässer auswählen",
    invalidArea: "Wählen Sie ein gültiges Gewässer für die Suche.",
    prompt: "Geben Sie mindestens zwei Zeichen ein.",
    loading: "Suche läuft…",
    empty: (q: string) =>
      `Keine Treffer für „${q}“. Ändern Sie die Suche oder das Gewässer.`,
    suggestions: "Was können Sie tun?",
    searchTip:
      "Prüfen Sie die Schreibweise oder suchen Sie nach einem Namensteil oder einer Kennung.",
    otherArea: (area: string) => `Im anderen Gewässer suchen: ${area}`,
    browse: "Schiffskatalog ansehen",
    ports: "Häfen und Wasseranlagen ansehen",
    correction: "Fehlendes Schiff melden",
    correctionHelp:
      "Geben Sie Schiffsname oder Kennung und Gewässer an. Bitte keine persönlichen oder vertraulichen Daten angeben.",
    correctionLabel: "Hinweis",
    correctionSubmit: "Hinweis senden",
    error:
      "Die Suche ist nicht verfügbar. Bitte versuchen Sie es später erneut.",
    found: (count: number) => `Treffer: ${count}.`,
    unavailable:
      "Detailseite nicht verfügbar: kein Name in einer unterstützten Sprache.",
    hint: "Im anderen Gewässer gibt es Treffer.",
    more: "Es gibt möglicherweise weitere Treffer. Verfeinern Sie Ihre Suche.",
    nojs: "Für die Suche ist JavaScript erforderlich.",
  },
} as const;

export async function searchVessels(
  baseUrl: string,
  area: Area,
  lang: Language,
  q: string,
) {
  const result = await createApiClient({ baseUrl }).GET("/api/v1/search", {
    params: { query: { area, lang, q, limit: 100 } },
  });
  if (!result.response.ok || !result.data)
    throw new Error(`Search failed: HTTP ${result.response.status}`);
  return result.data;
}
