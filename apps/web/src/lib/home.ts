import type { components } from "@vessel-tracker/api-client";
import {
  fetchCatalogQuery,
  messages,
  vesselPathForLanguages,
  type Language,
} from "./catalog";
import {
  fetchVessel,
  formatVesselNumber,
  photoParts,
  splitPhotos,
  vesselFlag,
  vesselMessages,
  type PhotoParts,
} from "./vessel";

type ListItem = components["schemas"]["VesselListItem"];
type VesselDetail = components["schemas"]["VesselDetail"];

/** A főoldal címe és leírása (SEO) nyelvenként. */
export const homeTitles: Record<Language, string> = {
  hu: "Hajók a Dunán – nemrég észlelt hajók · dunaihajok.hu",
  en: "Vessels on the Danube – recently observed · dunaihajok.hu",
  de: "Schiffe auf der Donau – zuletzt erfasst · dunaihajok.hu",
};

export const homeDescriptions: Record<Language, string> = {
  hu: "A dunaihajok.hu főoldala: a saját budapesti AIS-vevőnkkel nemrég észlelt dunai hajók képekkel és adatokkal, valamint belépő a háromnyelvű hajókatalógusba.",
  en: "The dunaihajok.hu home page: Danube vessels recently observed by our own Budapest AIS receiver with photos and data, plus entry to the trilingual vessel catalogue.",
  de: "Die Startseite von dunaihajok.hu: Schiffe auf der Donau, die zuletzt von unserem eigenen Budapester AIS-Empfänger erfasst wurden – mit Fotos und Daten sowie Einstieg in den dreisprachigen Schiffskatalog.",
};

export const homeMessages = {
  hu: {
    eyebrow: "Dunai hajók · AIS-észlelés",
    title: "Hajók a Dunán, nemrég észlelve",
    lead: "A saját budapesti AIS-vevőnk figyeli a Duna hajóforgalmát. Itt azok közül látsz néhányat, amelyeket legutóbb észlelt – képpel és adatokkal, ha vannak róluk.",
    cta: "Hajókatalógus megnyitása",
    ctaHint: "Kereshető adatlapok az észlelt hajókról, három nyelven.",
    catalogTotal: "{count} hajó a katalógusban",
    latestAisLabel: "Legutóbbi AIS-észlelés",
    recentTitle: "Nemrég észlelt hajók",
    recentLead:
      "A legutóbbi AIS-vételek sorrendjében; csak azt mutatjuk, amit valóban tudunk a hajóról.",
    lastSeen: "Utoljára észlelve",
    calloutTitle: "Böngéssz a teljes hajókatalógusban",
    calloutText:
      "Név, azonosító, típus, üzemeltető és utolsó ismert helyzet szerint kereshetsz a Dunán észlelt hajók között.",
    more: "Összes hajó a katalógusban",
  },
  en: {
    eyebrow: "Danube vessels · AIS observation",
    title: "Vessels on the Danube, recently observed",
    lead: "Our own AIS receiver in Budapest watches Danube shipping. Here are a few of the vessels it detected most recently – with a photo and data when we have them.",
    cta: "Open the vessel catalogue",
    ctaHint:
      "Searchable vessel sheets for observed vessels, in three languages.",
    catalogTotal: "{count} vessels in the catalogue",
    latestAisLabel: "Latest AIS observation",
    recentTitle: "Recently observed vessels",
    recentLead:
      "In order of the latest AIS reception; we only show what we actually know about the vessel.",
    lastSeen: "Last observed",
    calloutTitle: "Browse the full vessel catalogue",
    calloutText:
      "Search vessels observed on the Danube by name, identifier, type, operator and last known position.",
    more: "All vessels in the catalogue",
  },
  de: {
    eyebrow: "Donauschiffe · AIS-Beobachtung",
    title: "Schiffe auf der Donau, zuletzt erfasst",
    lead: "Unser eigener AIS-Empfänger in Budapest beobachtet die Donauschifffahrt. Hier sind einige der zuletzt erfassten Schiffe – mit Foto und Daten, wenn wir sie haben.",
    cta: "Schiffskatalog öffnen",
    ctaHint:
      "Durchsuchbare Schiffsdatenblätter zu erfassten Schiffen, in drei Sprachen.",
    catalogTotal: "{count} Schiffe im Katalog",
    latestAisLabel: "Letzte AIS-Erfassung",
    recentTitle: "Zuletzt erfasste Schiffe",
    recentLead:
      "In der Reihenfolge des letzten AIS-Empfangs; wir zeigen nur, was wir über das Schiff wirklich wissen.",
    lastSeen: "Zuletzt erfasst",
    calloutTitle: "Im vollständigen Schiffskatalog stöbern",
    calloutText:
      "Durchsuche die auf der Donau erfassten Schiffe nach Name, Kennung, Typ, Betreiber und letzter bekannter Position.",
    more: "Alle Schiffe im Katalog",
  },
} as const;

/** A főoldali csempékhez ennyi legutóbbi hajót kérünk le, és ennyi jelenik meg. */
export const homeFetchLimit = 16;
export const homeVesselLimit = 8;

export interface HomeFact {
  label: string;
  value: string;
}

export interface HomeVesselTile {
  id: number;
  slug: string;
  name: string;
  href: string;
  nameLanguage: string | null;
  category: string | null;
  categoryLanguage: string | null;
  operator: string | null;
  operatorLanguage: string | null;
  excerpt: string | null;
  flag: { glyph: string; label: string } | null;
  photo: PhotoParts | null;
  facts: HomeFact[];
  lastAisReceivedAt: string | null;
}

export interface HomeTeaser {
  total: number | null;
  latestAisReceivedAt: string | null;
  vessels: HomeVesselTile[];
}

/** Egy rövid, első bekezdésből vett idézet a hajó leírásából. */
export function homeExcerpt(
  value: string | null | undefined,
  limit = 120,
): string | null {
  const first = (value ?? "")
    .trim()
    .split(/\r?\n\s*\r?\n/)
    .map((part) => part.replace(/\s+/g, " ").trim())
    .find((part) => part.length > 0);
  if (!first) return null;
  if (first.length <= limit) return first;
  const cut = first.slice(0, limit);
  const boundary = cut.lastIndexOf(" ");
  const text = (
    boundary > limit * 0.6 ? cut.slice(0, boundary) : cut
  ).trimEnd();
  return `${text}…`;
}

function homeTile(
  item: ListItem,
  detail: VesselDetail,
  lang: Language,
  photoBaseUrl: string,
): HomeVesselTile {
  const labels = vesselMessages[lang];
  const photos = splitPhotos(detail.photos);
  const mainPhoto = photos.main ?? photos.gallery[0] ?? null;
  const flag = vesselFlag(detail, lang);
  const facts: HomeFact[] = [];
  if (detail.build_year != null)
    facts.push({ label: labels.built, value: String(detail.build_year) });
  if (detail.length_m != null)
    facts.push({
      label: messages[lang].length,
      value: `${formatVesselNumber(detail.length_m, lang)} m`,
    });
  if (
    detail.passenger_capacity != null &&
    Number(detail.passenger_capacity) > 0
  )
    facts.push({
      label: labels.passengers,
      value: `${formatVesselNumber(detail.passenger_capacity, lang)} ${labels.passengerUnit}`,
    });
  const operator = item.operator_name?.trim() || detail.operator_name?.trim();
  const operatorTranslation = item.operator_name_translation;
  const operatorLanguage =
    operatorTranslation?.fallback && operatorTranslation.used
      ? operatorTranslation.used
      : null;
  return {
    id: item.id,
    slug: item.slug,
    name: item.name,
    href: vesselPathForLanguages(
      lang,
      item.slug,
      item.available_languages,
      item.name_language,
    ),
    nameLanguage: item.name_fallback ? item.name_language : null,
    category: item.vessel_category_name?.trim() || null,
    categoryLanguage: item.vessel_category_name_fallback
      ? item.vessel_category_name_language
      : null,
    operator: operator || null,
    operatorLanguage,
    excerpt: homeExcerpt(detail.description),
    flag,
    photo: mainPhoto ? photoParts(photoBaseUrl, item.id, mainPhoto) : null,
    facts,
    lastAisReceivedAt: item.last_ais_received_at ?? null,
  };
}

function hasTeaserData(tile: HomeVesselTile): boolean {
  return Boolean(
    tile.photo ||
    tile.category ||
    tile.operator ||
    tile.excerpt ||
    tile.facts.length ||
    tile.lastAisReceivedAt,
  );
}

/**
 * A főoldal kedvcsinálójának adatai: a legutóbb észlelt (utolsó AIS-vétel
 * szerint rendezett) hajók közül legfeljebb `homeVesselLimit` darab.
 * A képes hajók előnyt kapnak, de a kiválasztottak a valódi észlelési
 * sorrendben jelennek meg. Csak olyan hajó kerül a csempékre, amelyről
 * legalább egy megjeleníthető adat van; adat hiányában üres a lista.
 */
export async function fetchHomeTeaser(
  baseUrl: string,
  photoBaseUrl: string,
  lang: Language,
  fetcher?: typeof fetch,
): Promise<HomeTeaser> {
  const catalog = await fetchCatalogQuery(
    baseUrl,
    {
      area: "duna",
      lang,
      sort: "updated_at",
      order: "desc",
      page: 1,
      per_page: homeFetchLimit,
    },
    fetcher,
  );
  const latestAisReceivedAt =
    catalog.data.find((item) => item.last_ais_received_at)
      ?.last_ais_received_at ?? null;
  const candidates = catalog.data.filter(
    (item) =>
      item.available_languages.length > 0 || item.name_language === null,
  );
  const details = await Promise.all(
    candidates.map((item) => fetchVessel(baseUrl, item.id, lang, fetcher)),
  );
  const ranked = candidates.flatMap((item, index) => {
    const detail = details[index]?.vessel;
    if (!detail) return [];
    const tile = homeTile(item, detail, lang, photoBaseUrl);
    return hasTeaserData(tile) ? [{ index, tile }] : [];
  });
  const withPhoto = ranked.filter(({ tile }) => tile.photo !== null);
  const withoutPhoto = ranked.filter(({ tile }) => tile.photo === null);
  const vessels = [...withPhoto, ...withoutPhoto]
    .slice(0, homeVesselLimit)
    .sort((left, right) => left.index - right.index)
    .map(({ tile }) => tile);
  return {
    total: catalog.meta.total ?? null,
    latestAisReceivedAt,
    vessels,
  };
}
