import { areas, languages } from "../lib/catalog";
import { catalogContext, catalogReturnPath } from "../lib/catalog-navigation";
import { correctionMessages, submitCorrection } from "../lib/feedback";
import { searchMessages } from "../lib/search";
import { searchReturnPath, validSearchContext } from "../lib/search-navigation";

const root = document.querySelector<HTMLElement>("[data-detail-lang]");
const back = document.querySelector<HTMLAnchorElement>(".back-link");
const print = document.querySelector<HTMLButtonElement>("[data-print]");
const correctionForm =
  document.querySelector<HTMLFormElement>("#correction-form");
const correctionBody =
  correctionForm?.querySelector<HTMLTextAreaElement>('[name="body"]');
const sendCorrection =
  document.querySelector<HTMLButtonElement>("#send-correction");
const correctionStatus =
  document.querySelector<HTMLElement>("#correction-status");
if (
  !root ||
  !back ||
  !print ||
  !correctionForm ||
  !correctionBody ||
  !sendCorrection ||
  !correctionStatus
)
  throw new Error("Vessel page is missing navigation elements");

print.addEventListener("click", () => window.print());

const lang = languages.find((item) => item === root.dataset.detailLang);
const area = areas.find((item) => item === root.dataset.detailArea);
if (!lang || !area) throw new Error("Vessel page has invalid language or area");

/** A kérelemben megadott mezőértékek (csak a megváltozottak). */
function claimedValues(): Record<string, string | number> {
  const values: Record<string, string | number> = {};
  for (const input of correctionForm!.querySelectorAll<HTMLInputElement>(
    "[data-original]",
  )) {
    const original = input.dataset.original ?? "";
    const value = input.value.trim();
    if (value === original) continue;
    if (!value) continue;
    values[input.name] = input.type === "number" ? Number(value) : value;
  }
  return values;
}

sendCorrection.addEventListener("click", async () => {
  if (!correctionForm.reportValidity()) return;
  sendCorrection.disabled = true;
  correctionStatus.hidden = false;
  correctionStatus.textContent = "";
  const apiBase = root.dataset.apiBase?.replace(/\/+$/, "") ?? "";
  const submittedBody = correctionBody.value;
  try {
    const result = await submitCorrection(
      apiBase,
      Number(root.dataset.vesselId),
      submittedBody,
      claimedValues(),
    );
    correctionStatus.textContent = correctionMessages[lang][result];
    if (result === "success") {
      if (correctionBody.value === submittedBody) correctionBody.value = "";
    }
  } catch (error) {
    console.error("Feedback submission failed", error);
    correctionStatus.textContent = correctionMessages[lang].error;
  } finally {
    sendCorrection.disabled = false;
  }
});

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
