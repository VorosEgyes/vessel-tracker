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
    vesselTypes: string;
    feedback: string;
    about: string;
  }
> = {
  hu: {
    catalogue: "Hajókatalógus",
    aisReceiver: "AIS vevő",
    vesselTypes: "Hajótípusok",
    feedback: "Észrevétel",
    about: "Az oldalról",
  },
  en: {
    catalogue: "Vessel catalogue",
    aisReceiver: "AIS receiver",
    vesselTypes: "Vessel types",
    feedback: "Feedback",
    about: "About",
  },
  de: {
    catalogue: "Schiffskatalog",
    aisReceiver: "AIS-Empfänger",
    vesselTypes: "Schiffstypen",
    feedback: "Hinweis",
    about: "About",
  },
};

/**
 * A főmenü pontjai a kiválasztott nyelven, a megadott sorrendben:
 * katalógus, AIS vevő, hajótípusok, észrevétel, About
 * (magyarul: Az oldalról). Az üzemeltetők oldal a menüből kimarad.
 */
export function siteMenuItems(lang: Language): SiteMenuItem[] {
  const labels = siteMenuLabels[lang];
  return [
    { href: `/${lang}/duna/hajok/`, label: labels.catalogue },
    { href: `/${lang}/ais-vevo/`, label: labels.aisReceiver },
    { href: `/${lang}/hajotipusok/`, label: labels.vesselTypes },
    { href: `/${lang}/visszajelzes/`, label: labels.feedback },
    { href: `/${lang}/about/`, label: labels.about },
  ];
}
