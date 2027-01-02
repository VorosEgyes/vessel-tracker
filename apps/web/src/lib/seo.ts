import { languages, messages, type Language } from "./catalog";

/** A nyilvános oldalak közös SEO- és AI-feldolgozási segédei. */

export const siteName = "dunaihajok.hu";

/** Az alapértelmezett robots érték: indexelhető, nagy előnézeti kép. */
export const defaultRobots =
  "index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1";

export const ogLocales: Record<Language, string> = {
  hu: "hu_HU",
  en: "en_GB",
  de: "de_DE",
};

export type AlternateLink = { language: string; href: string };

export type BreadcrumbItem = { name: string; url: string };

type LocalizedText = Record<Language, string>;

export function absoluteUrl(site: URL, path: string): string {
  return new URL(path, site).href;
}

/** Minden nyelvre azonos útvonalú oldalak hreflang listája (x-default: hu). */
export function languageAlternates(
  site: URL,
  pathForLanguage: (lang: Language) => string,
): AlternateLink[] {
  return [
    ...languages.map((language) => ({
      language,
      href: new URL(pathForLanguage(language), site).href,
    })),
    {
      language: "x-default",
      href: new URL(pathForLanguage(languages[0]), site).href,
    },
  ];
}

export function breadcrumbTrail(
  site: URL,
  items: Array<{ name: string; path: string }>,
): BreadcrumbItem[] {
  return items.map((item) => ({
    name: item.name,
    url: new URL(item.path, site).href,
  }));
}

const listPageDescriptions: Record<string, LocalizedText> = {
  catalog: {
    hu: "A dunaihajok.hu háromnyelvű hajókatalógusa: a Dunán AIS-vevővel észlelt hajók neve, azonosítói, típusa, üzemeltetője és utolsó ismert helyzete.",
    en: "The trilingual vessel catalogue of dunaihajok.hu: names, identifiers, types, operators and last known positions of vessels observed on the Danube by AIS.",
    de: "Der dreisprachige Schiffskatalog von dunaihajok.hu: Namen, Kennungen, Typen, Betreiber und letzte bekannte Positionen der per AIS auf der Donau erfassten Schiffe.",
  },
  vesselTypes: {
    hu: "A katalógusban szereplő hajótípusok: szállodahajók, teherhajók, vontatók és egyéb dunai járművek típuskód, kategória és meghajtás szerint.",
    en: "Vessel types in the catalogue: river cruise ships, freight vessels, tugs and other Danube craft by type code, category and propulsion.",
    de: "Schiffstypen im Katalog: Flusskreuzfahrtschiffe, Frachtschiffe, Schlepper und weitere Donauschiffe nach Typcode, Kategorie und Antrieb.",
  },
  ports: {
    hu: "A Dunához rendelt nyilvántartott kikötők és vízi létesítmények listája kóddal, folyókilométerrel, típussal és országgal.",
    en: "Registered ports and waterway facilities on the Danube with code, river kilometre, type and country.",
    de: "Verzeichnete Häfen und Wasseranlagen an der Donau mit Code, Stromkilometer, Typ und Land.",
  },
  locks: {
    hu: "Zsilipek a Dunán: kamraméretek, áthaladási idő, kapcsolódó kikötő és műszaki törzsadatok.",
    en: "Locks on the Danube: chamber dimensions, transit time, associated port and technical reference data.",
    de: "Schleusen an der Donau: Kammerabmessungen, Durchfahrtszeit, zugeordneter Hafen und technische Stammdaten.",
  },
  sections: {
    hu: "Dunai folyószakaszok országkóddal, folyókilométer-tartománnyal és tárolt legnagyobb merüléssel.",
    en: "Danube river sections with country code, river kilometre range and recorded maximum draught.",
    de: "Donauabschnitte mit Ländercode, Stromkilometerbereich und erfasstem maximalen Tiefgang.",
  },
  operators: {
    hu: "A katalógusban szereplő hajóüzemeltetők listája flottáikkal és a hajóikhoz vezető katalógusszűréssel.",
    en: "Operators listed in the catalogue with their fleets and catalogue filters for their vessels.",
    de: "Im Katalog erfasste Betreiber mit ihren Flotten und Katalogfiltern zu ihren Schiffen.",
  },
  articles: {
    hu: "Cikkek és háttérinformációk a dunai hajózásról, a hajókról és a katalógus adatforrásairól.",
    en: "Articles and background on Danube shipping, vessels and the catalogue's data sources.",
    de: "Artikel und Hintergrundinformationen zur Donauschifffahrt, zu Schiffen und zu den Datenquellen des Katalogs.",
  },
};

export type ListPageKey = keyof typeof listPageDescriptions;

export function listPageDescription(key: ListPageKey, lang: Language): string {
  return listPageDescriptions[key][lang];
}

export function vesselDetailDescription(
  lang: Language,
  name: string,
  locationLabel: string,
  locationValue: string,
): string {
  const base = `${name} · ${locationLabel}: ${locationValue}`;
  return {
    hu: `${base} · hajóadatlap azonosítókkal, műszaki adatokkal és adatforrásokkal.`,
    en: `${base} · vessel sheet with identifiers, technical data and data sources.`,
    de: `${base} · Schiffsdatenblatt mit Kennungen, technischen Daten und Datenquellen.`,
  }[lang];
}

export function portDetailDescription(lang: Language, name: string): string {
  return {
    hu: `${name} kikötő a Dunán – kód, folyókilométer, kikötőhelyek, terminálok és kapcsolódó zsilipek.`,
    en: `${name} – Danube port with code, river kilometre, berths, terminals and associated locks.`,
    de: `${name} – Hafen an der Donau mit Code, Stromkilometer, Liegeplätzen, Terminals und zugehörigen Schleusen.`,
  }[lang];
}

export function lockDetailDescription(lang: Language, name: string): string {
  return {
    hu: `${name} zsilip a Dunán – kamraméretek, áthaladási idő és kapcsolódó kikötő.`,
    en: `${name} – Danube lock with chamber dimensions, transit time and associated port.`,
    de: `${name} – Schleuse an der Donau mit Kammerabmessungen, Durchfahrtszeit und zugehörigem Hafen.`,
  }[lang];
}

export function sectionDetailDescription(lang: Language, name: string): string {
  return {
    hu: `${name} dunai folyószakasz – ország, folyókilométer-tartomány és hajózási törzsadatok.`,
    en: `${name} – Danube river section with country, river kilometre range and navigation reference data.`,
    de: `${name} – Donauabschnitt mit Land, Stromkilometerbereich und schifffahrtlichen Stammdaten.`,
  }[lang];
}

export function vesselTypeDetailDescription(
  lang: Language,
  name: string,
): string {
  return {
    hu: `${name} hajótípus a dunaihajok.hu katalógusában – jellemzők és a típussal szűrhető hajók.`,
    en: `${name} – vessel type in the dunaihajok.hu catalogue with characteristics and filterable vessels.`,
    de: `${name} – Schiffstyp im Katalog von dunaihajok.hu mit Merkmalen und filterbaren Schiffen.`,
  }[lang];
}

export function operatorDetailDescription(
  lang: Language,
  name: string,
): string {
  return {
    hu: `${name} üzemeltető – flottája és hajói a dunaihajok.hu katalógusában.`,
    en: `${name} – operator fleet and vessels in the dunaihajok.hu catalogue.`,
    de: `${name} – Betreiber mit Flotte und Schiffen im Katalog von dunaihajok.hu.`,
  }[lang];
}

export type PageGraphInput = {
  site: URL;
  lang: Language;
  canonical: string;
  name: string;
  description: string;
  pageType?:
    | "WebPage"
    | "AboutPage"
    | "CollectionPage"
    | "ItemPage"
    | "SearchResultsPage";
  trail?: BreadcrumbItem[];
  extra?: Record<string, unknown>[];
};

/** Egységes JSON-LD gráf: WebSite + WebPage (+ BreadcrumbList + további csomópontok). */
export function pageGraph({
  site,
  lang,
  canonical,
  name,
  description,
  pageType = "WebPage",
  trail,
  extra = [],
}: PageGraphInput): Record<string, unknown> {
  const websiteId = `${site.origin}/#website`;
  const webpageId = `${canonical}#webpage`;
  const graph: Record<string, unknown>[] = [
    {
      "@type": "WebSite",
      "@id": websiteId,
      name: siteName,
      alternateName: "Dunai hajók",
      url: `${site.origin}/hu/`,
      inLanguage: [...languages],
      potentialAction: {
        "@type": "SearchAction",
        target: {
          "@type": "EntryPoint",
          urlTemplate: `${site.origin}/${lang}/duna/kereses/?q={search_term_string}`,
        },
        "query-input": "required name=search_term_string",
      },
    },
    {
      "@type": pageType,
      "@id": webpageId,
      url: canonical,
      name,
      description,
      inLanguage: lang,
      isPartOf: { "@id": websiteId },
      ...(trail?.length
        ? { breadcrumb: { "@id": `${canonical}#breadcrumb` } }
        : {}),
    },
  ];
  if (trail?.length) {
    graph.push({
      "@type": "BreadcrumbList",
      "@id": `${canonical}#breadcrumb`,
      itemListElement: trail.map((item, index) => ({
        "@type": "ListItem",
        position: index + 1,
        name: item.name,
        item: item.url,
      })),
    });
  }
  graph.push(...extra);
  return { "@context": "https://schema.org", "@graph": graph };
}

/** A katalógus gyökér breadcrumb eleme (az adott nyelven). */
export function catalogCrumb(site: URL, lang: Language) {
  return { name: messages[lang].title, path: `/${lang}/duna/hajok/` };
}
