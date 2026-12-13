import { createApiClient } from "@vessel-tracker/api-client";
import { languages, messages } from "../lib/catalog";
import {
  formatRiverKilometer,
  formatTimestamp,
  photoParts,
  photoSourceParts,
  renderPositionRows,
  renderPhotoThumbs,
  splitPhotos,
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
// **A GALÉRIA** (a `0039` bovites) -> **a live frissites ujrarajzolja**
// -> **a kontener a hero-media reszen van** (a figure rejtett allapotban
// is a kepek listaja).
const galleryContainer = document.querySelector<HTMLElement>(
  "[data-photo-gallery]",
);
const thumbs = document.querySelector<HTMLElement>("[data-photo-thumbs]");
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
    // **A KEPEK** (a `0039` bovites) -> **a pozicio 1 a FO KEP** (a
    // hero) -> **a 2-3 a galeria** -> **a live frissites a kepeket is
    // frissiti** -> **a lightbox a mindig aktualis listan lapoz**.
    const { main, gallery } = splitPhotos(vessel.photos);
    const apiBase = root!.dataset.apiBase || "";
    const parts = [...(main ? [main] : []), ...gallery].map((photo) =>
      photoParts(apiBase, id, photo),
    );
    photo!.hidden = !main;
    // **a helyőrző monogram** -> **a fotó megjelenésekor eltűnik** ->
    // **a két állapot nem fedezi egymást**.
    photoPlaceholder!.hidden = !!main;
    if (main) {
      photoImage!.src = parts[0]!.src;
      const source = photoSourceParts(main.source);
      photoSource!.textContent = source.label;
      if (source.url) photoSource!.href = source.url;
      else photoSource!.removeAttribute("href");
      photoRights!.textContent = main.rights;
    } else {
      photoImage!.removeAttribute("src");
    }
    // **A GALÉRIA** -> **a live frissites ujrarajzolja** -> **a kesztyu
    // a valtozasokat is**.
    if (thumbs) {
      renderPhotoThumbs(thumbs, parts, 1, vesselMessages[lang].photoOpen);
      thumbs.hidden = parts.length < 2;
    }
    // **A LIGHTBOX LISTÁJA** -> **a mindig aktualis** -> **a lapozás a
    // valós képeken megy**.
    if (galleryContainer)
      galleryContainer.dataset.photos = JSON.stringify(parts);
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
