import { areas, languages } from "../lib/catalog";
import { catalogContext, catalogReturnPath } from "../lib/catalog-navigation";
import { searchMessages } from "../lib/search";
import { searchReturnPath, validSearchContext } from "../lib/search-navigation";
import { setupVesselCorrection } from "./vessel-correction";

const root = document.querySelector<HTMLElement>("[data-detail-lang]");
const back = document.querySelector<HTMLAnchorElement>(".back-link");
if (!root || !back)
  throw new Error("Vessel page is missing navigation elements");

const lang = languages.find((item) => item === root.dataset.detailLang);
const area = areas.find((item) => item === root.dataset.detailArea);
if (!lang || !area) throw new Error("Vessel page has invalid language or area");

// **A KORREKCIOS URLAP A MINIMAL ADATLAPON NINCS** (a 2026-12-13-i
// keres) -> **a script csak akkor kot a urlaphoz, ha letezik** -> **az
// elozmeny- es a nyelvlink-logika a lap nelkul is mukodik**.
if (root.querySelector("#correction-form")) {
  setupVesselCorrection(
    root,
    lang,
    root.dataset.apiBase ?? "",
    Number(root.dataset.vesselId),
  );
}

const params = new URLSearchParams(window.location.search);
const searchContext = validSearchContext(window.location.search, area);
const sourceArea = areas.find((item) => item === params.get("catalog_area"));
if (searchContext) {
  back.href = searchReturnPath(lang, area, searchContext);
  back.textContent = `← ${searchMessages[lang].back}`;
  for (const link of document.querySelectorAll<HTMLAnchorElement>(
    ".languages a",
  )) {
    link.href = `${link.pathname}?${searchContext}`;
  }
} else if (sourceArea) {
  back.href = catalogReturnPath(lang, area, window.location.search);
  const context = catalogContext(sourceArea, params.get("catalog_query") ?? "");
  for (const link of document.querySelectorAll<HTMLAnchorElement>(
    ".languages a",
  )) {
    link.href = `${link.pathname}?${context}`;
  }
}
