import { createApiClient } from "@vessel-tracker/api-client";
import { languages, messages } from "../lib/catalog";
import {
  formatRiverKilometer,
  formatTimestamp,
  photoSourceParts,
  renderPositionRows,
  vesselMessages,
} from "../lib/vessel";
import { renderAisObservations } from "../lib/ais-observations";

const root = document.querySelector<HTMLElement>("[data-vessel-id]");
const panel = document.querySelector<HTMLElement>("#live-ais");
const position = panel?.querySelector<HTMLElement>("[data-ais-position]");
const positionData = panel?.querySelector<HTMLElement>(
  "[data-ais-position-data]",
);
const location = document.querySelector<HTMLElement>("[data-ais-location]");
const locationRow = document.querySelector<HTMLElement>(
  "[data-ais-location-row]",
);
const status = panel?.querySelector<HTMLElement>("[data-ais-status]");
const retry = panel?.querySelector<HTMLButtonElement>("[data-ais-retry]");
const photo = document.querySelector<HTMLElement>("#vessel-photo");
const photoImage = photo?.querySelector<HTMLImageElement>("[data-photo-image]");
const photoSource = photo?.querySelector<HTMLAnchorElement>(
  "[data-photo-source]",
);
const photoRights = photo?.querySelector<HTMLElement>("[data-photo-rights]");
const photoPlaceholder = document.querySelector<HTMLElement>(
  "[data-photo-placeholder]",
);
// **A Nyers AIS panel OPSZIONÁLIS** (a 2026-12-13-i
// adatlap-egyszerusites: **az ures blokk kiesik**) -> **a hajonak
// lehet nincs nyers AIS-merese** -> **a script ekkor is mukodik**.
const observations = document.querySelector<HTMLElement>(
  "[data-ais-observations]",
);
// **A HIANYZO ELEMEK** -> **a hiba reszletes** -> **a hibakozpont
// azonnal lathato** (a 2026-12-13-i adatlap-egyszerusites).
const missing = Object.entries({
  root,
  panel,
  position,
  positionData,
  location,
  locationRow,
  status,
  retry,
  photo,
  photoImage,
  photoSource,
  photoRights,
  photoPlaceholder,
})
  .filter(([, element]) => !element)
  .map(([name]) => name);
if (missing.length)
  throw new Error(`AIS detail panel is incomplete: ${missing.join(", ")}`);

const selectedLanguage = languages.find(
  (item) => item === root!.dataset.detailLang,
);
const id = Number(root!.dataset.vesselId);
if (!selectedLanguage || !Number.isSafeInteger(id) || id < 1)
  throw new Error("Invalid AIS detail identity");
const lang = selectedLanguage;
const client = createApiClient({
  baseUrl: root!.dataset.apiBase || window.location.origin,
  fetch: (input: Request) => fetch(input, { cache: "no-store" }),
});
async function refresh() {
  retry!.hidden = true;
  try {
    const result = await client.GET("/api/v1/vessels/{id}", {
      params: { path: { id }, query: { lang } },
    });
    if (!result.response.ok || !result.data || result.data.data.id !== id)
      throw new Error(
        `AIS detail request failed: HTTP ${result.response.status}`,
      );
    const vessel = result.data.data;
    const positionText = formatTimestamp(vessel.last_position_ts ?? null, lang);
    // **AZ URES HELY SOR** -> **a sor csak akkor latszik, ha van
    // hely** (a 2026-12-13-i adatlap-egyszerusites) -> **az elojeles
    // elrejtik, az elo frissites megjeleniti**.
    locationRow!.hidden =
      !vessel.location_parts.length && !vessel.location_text?.trim();
    location!.replaceChildren();
    if (vessel.location_parts.length) {
      for (const [index, part] of vessel.location_parts.entries()) {
        if (index) location!.append(", ");
        const text = document.createElement("span");
        if (part.translation?.used) text.lang = part.translation.used;
        text.textContent =
          part.kind === "river_km" && part.text != null
            ? formatRiverKilometer(part.text, lang)
            : (part.text ?? messages[lang].missing);
        location!.append(text);
        const translation = part.translation;
        const notice = translation?.missing
          ? messages[lang].translationMissing
          : translation?.fallback && translation.used
            ? `${messages[lang].fallbackLanguage}: ${translation.used.toUpperCase()}`
            : null;
        if (notice) {
          const label = document.createElement("span");
          label.className = "translation-notice";
          label.textContent = notice;
          location!.append(label);
        }
      }
    } else {
      location!.textContent = vessel.location_text ?? messages[lang].missing;
    }
    position!.textContent = positionText;
    renderPositionRows(positionData!, vessel, lang);
    if (observations)
      renderAisObservations(observations, vessel.origins ?? [], lang);
    photo!.hidden = !vessel.photo;
    // **a helyőrző monogram** -> **a fotó megjelenésekor eltűnik** ->
    // **a két állapot nem fedezi egymást**.
    photoPlaceholder!.hidden = !!vessel.photo;
    if (vessel.photo) {
      photoImage!.src = `${root!.dataset.apiBase || ""}/api/v1/vessels/${id}/photo?v=${encodeURIComponent(vessel.photo.updated_at)}`;
      const parts = photoSourceParts(vessel.photo.source);
      photoSource!.textContent = parts.label;
      if (parts.url) photoSource!.href = parts.url;
      else photoSource!.removeAttribute("href");
      photoRights!.textContent = vessel.photo.rights;
    } else {
      photoImage!.removeAttribute("src");
    }
    status!.hidden = true;
  } catch (error) {
    console.error("AIS detail refresh failed", error);
    status!.textContent = vesselMessages[lang].receptionError;
    status!.hidden = false;
    retry!.hidden = false;
  }
}

retry!.addEventListener("click", () => void refresh());
void refresh();
