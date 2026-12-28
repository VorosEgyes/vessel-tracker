import type { Language } from "./catalog";

export interface SiteMenuItem {
  href: string;
  label: string;
}

export interface SiteMenuMessages {
  toggle: string;
  label: string;
}

export const siteMenuMessages: Record<Language, SiteMenuMessages> = {
  hu: { toggle: "Menü", label: "Főmenü" },
  en: { toggle: "Menu", label: "Main menu" },
  de: { toggle: "Menü", label: "Hauptmenü" },
};

const siteMenuLabels: Record<
  Language,
  {
    catalogue: string;
    aisReceiver: string;
    dataSources: string;
    vesselTypes: string;
    operators: string;
    feedback: string;
    about: string;
  }
> = {
  hu: {
    catalogue: "Hajókatalógus",
    aisReceiver: "AIS vevő",
    dataSources: "Adatforrások",
    vesselTypes: "Hajótípusok",
    operators: "Üzemeltetők",
    feedback: "Észrevétel",
    about: "About",
  },
  en: {
    catalogue: "Vessel catalogue",
    aisReceiver: "AIS receiver",
    dataSources: "Data sources",
    vesselTypes: "Vessel types",
    operators: "Operators",
    feedback: "Feedback",
    about: "About",
  },
  de: {
    catalogue: "Schiffskatalog",
    aisReceiver: "AIS-Empfänger",
    dataSources: "Datenquellen",
    vesselTypes: "Schiffstypen",
    operators: "Betreiber",
    feedback: "Hinweis",
    about: "About",
  },
};

/**
 * A főmenü pontjai a kiválasztott nyelven, a megadott sorrendben:
 * katalógus, AIS vevő, adatforrások, hajótípusok, üzemeltetők,
 * észrevétel, About.
 */
export function siteMenuItems(lang: Language): SiteMenuItem[] {
  const labels = siteMenuLabels[lang];
  return [
    { href: `/${lang}/duna/hajok/`, label: labels.catalogue },
    { href: `/${lang}/ais-vevo/`, label: labels.aisReceiver },
    { href: `/${lang}/forrasok/`, label: labels.dataSources },
    { href: `/${lang}/hajotipusok/`, label: labels.vesselTypes },
    { href: `/${lang}/uzemeltetok/`, label: labels.operators },
    { href: `/${lang}/visszajelzes/`, label: labels.feedback },
    { href: `/${lang}/about/`, label: labels.about },
  ];
}
