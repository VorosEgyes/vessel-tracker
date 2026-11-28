import { areas, languages } from "../lib/catalog";
import { catalogContext, catalogReturnPath } from "../lib/catalog-navigation";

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

const correctionMessages = {
  hu: {
    success: "Köszönjük, az észrevételt rögzítettük.",
    error: "Az észrevételt nem sikerült elküldeni. Próbáld újra később.",
    rateLimit: "Túl sok észrevétel érkezett. Próbáld újra később.",
  },
  en: {
    success: "Thank you. Your suggestion has been recorded.",
    error: "The suggestion could not be sent. Please try again later.",
    rateLimit: "Too many suggestions. Please try again later.",
  },
  de: {
    success: "Danke. Ihr Hinweis wurde gespeichert.",
    error:
      "Der Hinweis konnte nicht gesendet werden. Bitte versuchen Sie es später erneut.",
    rateLimit: "Zu viele Hinweise. Bitte versuchen Sie es später erneut.",
  },
} as const;

sendCorrection.addEventListener("click", async () => {
  if (!correctionForm.reportValidity()) return;
  sendCorrection.disabled = true;
  correctionStatus.hidden = false;
  correctionStatus.textContent = "";
  const apiBase = root.dataset.apiBase?.replace(/\/+$/, "") ?? "";
  try {
    const response = await fetch(`${apiBase}/api/v1/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        vessel_id: Number(root.dataset.vesselId),
        subject: "data_correction",
        category: "data_correction",
        body: correctionBody.value,
      }),
    });
    if (response.status === 429) {
      correctionStatus.textContent = correctionMessages[lang].rateLimit;
    } else if (response.ok) {
      correctionStatus.textContent = correctionMessages[lang].success;
      correctionBody.value = "";
    } else {
      correctionStatus.textContent = correctionMessages[lang].error;
    }
  } catch {
    correctionStatus.textContent = correctionMessages[lang].error;
  } finally {
    sendCorrection.disabled = false;
  }
});

const params = new URLSearchParams(window.location.search);
const sourceArea = areas.find((item) => item === params.get("catalog_area"));
if (sourceArea) {
  back.href = catalogReturnPath(lang, area, window.location.search);
  const context = catalogContext(sourceArea, params.get("catalog_query") ?? "");
  for (const link of document.querySelectorAll<HTMLAnchorElement>(
    ".languages a",
  )) {
    link.href = `${link.pathname}?${context}`;
  }
}
