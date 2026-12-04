import { areas, languages } from "../lib/catalog";
import { catalogContext, catalogReturnPath } from "../lib/catalog-navigation";
import { searchMessages } from "../lib/search";
import { searchReturnPath, validSearchContext } from "../lib/search-navigation";
import { setupVesselCorrection } from "./vessel-correction";

const root = document.querySelector<HTMLElement>("[data-detail-lang]");
const back = document.querySelector<HTMLAnchorElement>(".back-link");
const print = document.querySelector<HTMLButtonElement>("[data-print]");
if (!root || !back || !print)
  throw new Error("Vessel page is missing navigation elements");

print.addEventListener("click", () => window.print());
const additionalDetails = root.querySelector<HTMLDetailsElement>(
  ".additional-details",
);
let restoreClosedDetails = false;
window.addEventListener("beforeprint", () => {
  if (additionalDetails && !additionalDetails.open) {
    restoreClosedDetails = true;
    additionalDetails.open = true;
  }
});
window.addEventListener("afterprint", () => {
  if (additionalDetails && restoreClosedDetails) {
    additionalDetails.open = false;
    restoreClosedDetails = false;
  }
});

const lang = languages.find((item) => item === root.dataset.detailLang);
const area = areas.find((item) => item === root.dataset.detailArea);
if (!lang || !area) throw new Error("Vessel page has invalid language or area");

setupVesselCorrection(
  root,
  lang,
  root.dataset.apiBase ?? "",
  Number(root.dataset.vesselId),
);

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
