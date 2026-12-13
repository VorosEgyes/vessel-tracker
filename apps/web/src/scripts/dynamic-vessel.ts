import { createApiClient } from "@vessel-tracker/api-client";
import { languages, messages } from "../lib/catalog";
import { renderAisObservations } from "../lib/ais-observations";
import {
  formatTimestamp,
  originLabel,
  photoParts,
  photoSourceParts,
  renderPositionRows,
  renderPhotoThumbs,
  splitPhotos,
  vesselMessages,
} from "../lib/vessel";
import { setupVesselCorrection } from "./vessel-correction";

const root = document.querySelector<HTMLElement>("#dynamic-vessel");
const status = root?.querySelector<HTMLElement>("[data-status]");
const retry = root?.querySelector<HTMLButtonElement>("[data-retry]");
const detail = root?.querySelector<HTMLElement>("[data-detail]");
const correction = root?.querySelector<HTMLElement>("[data-vessel-correction]");
const lang = languages.find((item) => item === root?.dataset.lang);
const rawId = new URLSearchParams(location.search).get("id");
const id = rawId && /^[1-9]\d*$/.test(rawId) ? Number(rawId) : NaN;
if (!root || !status || !retry || !detail || !correction || !lang)
  throw new Error("Vessel page is incomplete");

// **A CÉLADAT A DINAMIKUS NÉZETBEN SEM JELENIK MEG** (a 2026-12-08-i
// döntés, a 2026-12-11-i pontosítással) -> **a statikus adatlap
// `displayedFields` szűrőjével egyezően** -> **a forráslista sem mutat
// célmezőt**.
const hiddenDestinationFields = new Set([
  "destination",
  "destination_eta",
  "destination_port_id",
]);

async function load() {
  status!.textContent = messages[lang!].loading;
  status!.hidden = false;
  retry!.hidden = true;
  detail!.hidden = true;
  try {
    if (!Number.isSafeInteger(id) || id < 1)
      throw new Error("Invalid vessel ID");
    const client = createApiClient({
      baseUrl: root!.dataset.apiBase || location.origin,
    });
    const result = await client.GET("/api/v1/vessels/{id}", {
      params: { path: { id }, query: { lang: lang! } },
    });
    if (!result.response.ok || !result.data)
      throw new Error(
        `Vessel ${id} request failed: HTTP ${result.response.status}`,
      );
    const vessel = result.data.data;
    // **A LAPOS AZONOSITO MEZOK NEM JONNEK A RESZLETES ADATLAPBA**
    // (a 2026-12-07-i hajoadatlap-egyszerusites) -> **a
    // `vessel_identifier` tabla a KANONIKUS** -> **a hivojel, az
    // ENI, az IMO, az MMSI a STATIKUS adatlapon van** (a
    // "Nyilvantrott azonositok" listaban) ->
    //
    // **A DINAMIKUS NEZET NEM KERI AZ `/identifiers`-t** ->
    // **a kiegeszito vegpont hivas nem szukseges** (a pozicio es a
    // keszlet a fo vegpontbol jon) -> **a keszitoi nez mukodik
    // akkor is, ha a kiegeszito vegpontok nem elerhetoek** ->
    // **egy datum, egy hely** (az azonositok a static adatlapon).
    if (vessel.id !== id) throw new Error("Invalid vessel response");
    const t = messages[lang!];
    const labels = vesselMessages[lang!];
    const heading = document.createElement("h1");
    heading.className = "vessel-hero__name";
    heading.textContent = vessel.name;
    const list = document.createElement("dl");
    const rows: [string, string | number | null | undefined][] = [
      [t.type, vessel.vessel_type_name],
      [
        labels.positionTime,
        vessel.last_position_ts
          ? formatTimestamp(vessel.last_position_ts, lang!)
          : null,
      ],
      // **AZ AZONOSITOK NEM ITT JELENNEK MEG** -> **a static
      // adatlapon vannak** (a hero-ban, a tipussal es az
      // ervenyesseggel) -> **a dinamikus nezet a friss alloapotot
      // mutatja** -> **nem kell a kiegeszito vegpontot kerni**.
      [labels.location, vessel.location_text],
      // **A MUSZAKI SOROK SORRENDJE** (a 2026-12-13-i keres) ->
      // **ugyanaz, mint a static adatlapon** -> **az epult, az
      // uzemelteto, a teljesitmeny, a hossz, a szelesseg, a merules,
      // a befogado kepeseg** -> **a teljesitmeny a motor leirasa, ha
      // van** (a pl. "2x1544 LE"), **egyebkent a kW**.
      [labels.built, vessel.build_year],
      [t.operator, vessel.operator_name],
      [labels.power, vessel.engine_description ?? vessel.power_kw],
      [t.length, vessel.length_m],
      [labels.beam, vessel.beam_m],
      [labels.draught, vessel.draught_max_m],
      [
        labels.passengers,
        vessel.passenger_capacity == null
          ? null
          : `${vessel.passenger_capacity} ${labels.passengerUnit}`,
      ],
      [labels.grossTonnage, vessel.gross_tonnage],
      [labels.deadweight, vessel.deadweight_t],
      [labels.flag, vessel.flag_country_name],
    ];
    for (const [label, value] of rows) {
      // **AZ URES SOROK KIESNEK** (a 2026-12-13-i
      // adatlap-egyszerusites) -> **ugyanaz a szabaly, mint a static
      // adatlapon** -> **a dinamikus nezet sem mutat "Nincs adat"
      // sort**.
      if (value == null || value === "") continue;
      // **A SOROK A TÖBBI PANELHEZ IGEN** -> **a `<div>` burkolat** ->
      // **a cimke balra, az ertek jobbra**.
      const row = document.createElement("div");
      const term = document.createElement("dt");
      const definition = document.createElement("dd");
      term.textContent = label;
      definition.textContent = String(value);
      row.append(term, definition);
      list.append(row);
    }
    // **A HERO** (a fotó + a név) -> **a statikus adatlap vizuális
    // nyelve** -> **a két nézet ugyanazt a képet mutatja**.
    const hero = document.createElement("div");
    hero.className = "vessel-hero";
    const identity = document.createElement("div");
    identity.className = "vessel-hero__identity";
    identity.append(heading);
    const media = document.createElement("div");
    media.className = "vessel-hero__media";
    // **A KEPEK** (a `0039` bovites) -> **a pozicio 1 a FO KEP** (a
    // hero) -> **a 2-3 a galeria** -> **a lightbox mindegyiken
    // lapozhat** -> **a dinamikus nezet ugyanaz, mint a static**.
    const apiBase = root!.dataset.apiBase || "";
    const { main, gallery } = splitPhotos(vessel.photos);
    const photoList = [...(main ? [main] : []), ...gallery].map((photo) =>
      photoParts(apiBase, id, photo),
    );
    media.dataset.photoGallery = "";
    media.dataset.photoName = vessel.name;
    media.dataset.photos = JSON.stringify(photoList);
    if (main) {
      const figure = document.createElement("figure");
      figure.className = "vessel-photo";
      const open = document.createElement("button");
      open.type = "button";
      open.className = "vessel-photo__open";
      open.dataset.photoOpen = "0";
      open.setAttribute("aria-haspopup", "dialog");
      const image = document.createElement("img");
      image.src = photoList[0]!.src;
      image.alt = vessel.name;
      image.loading = "eager";
      open.append(image);
      // **A FORRAS LINK** -> **a nyers URL nem szoveg** (a
      // 2026-12-13-i adatlap-egyszerusites).
      const parts = photoSourceParts(main.source);
      const source = document.createElement("span");
      const sourceLink = document.createElement("a");
      sourceLink.textContent = parts.label;
      if (parts.url) sourceLink.href = parts.url;
      source.append(`${labels.source}: `, sourceLink);
      const rights = document.createElement("span");
      rights.textContent = `${labels.photoRights}: ${main.rights}`;
      const caption = document.createElement("figcaption");
      caption.append(source, rights);
      figure.append(open, caption);
      media.append(figure);
      if (gallery.length) {
        const thumbs = document.createElement("ul");
        thumbs.className = "vessel-gallery";
        thumbs.dataset.photoThumbs = "";
        renderPhotoThumbs(thumbs, photoList, 1, labels.photoOpen);
        media.append(thumbs);
      }
    } else {
      const placeholder = document.createElement("div");
      placeholder.className = "vessel-placeholder";
      placeholder.setAttribute("aria-hidden", "true");
      placeholder.textContent = vessel.name.slice(0, 2).toUpperCase();
      media.append(placeholder);
    }
    hero.append(identity, media);
    detail!.replaceChildren(hero);
    const panel = document.createElement("section");
    panel.className = "detail-panel";
    panel.append(list);
    detail!.append(panel);
    // **A POZICIOS BLOKK** -> **a panelbe** -> **a sorok igy ugyanazt
    // a megjelenest kapjak, mint a static adatlapon**.
    const positionPanel = document.createElement("section");
    positionPanel.className = "detail-panel";
    const positionData = document.createElement("dl");
    positionData.dataset.aisPositionData = "";
    renderPositionRows(positionData, vessel, lang!);
    const positionNote = document.createElement("p");
    positionNote.textContent = labels.positionSpeedNote;
    positionPanel.append(positionData, positionNote);
    detail!.append(positionPanel);
    const observationsTitle = document.createElement("h2");
    // **A CIM AZONOS A STATIKUS ADATLAPAL** (a 2026-12-07-i
    // hajoadatlap-egyszerusites) -> **a "Nyers AIS-meresek"** ->
    // **egy szoveg, ket helyen** -> **a felhasznalo nem lat ket
    // elnevezest ugyanarról a tartalomrol**.
    observationsTitle.textContent = labels.aisMeasurements;
    const note = document.createElement("p");
    note.textContent = labels.aisMeasurementNote;
    const observations = document.createElement("dl");
    renderAisObservations(observations, vessel.origins ?? [], lang!);
    detail!.append(observationsTitle, note, observations);
    if (vessel.origins?.length) {
      const title = document.createElement("h2");
      title.textContent = labels.sources;
      const origins = document.createElement("ul");
      for (const origin of vessel.origins.filter(
        (item) =>
          !item.field_name.startsWith("ais.") &&
          !hiddenDestinationFields.has(item.field_name),
      )) {
        const row = document.createElement("li");
        row.textContent = `${origin.field_name}: ${origin.value_snapshot ?? t.missing} · ${originLabel(origin.origin, lang!)} · ${formatTimestamp(origin.observed_at, lang!)}`;
        origins.append(row);
      }
      detail!.append(title, origins);
    }
    const values = {
      length_m: vessel.length_m,
      beam_m: vessel.beam_m,
      draught_max_m: vessel.draught_max_m,
      passenger_capacity: vessel.passenger_capacity,
    };
    for (const input of correction!.querySelectorAll<HTMLInputElement>(
      "[data-original]",
    )) {
      if (!(input.name in values))
        throw new Error(`Unknown correction field: ${input.name}`);
      const value = values[input.name as keyof typeof values];
      input.value = value == null ? "" : String(value);
      input.dataset.original = input.value;
    }
    setupVesselCorrection(correction!, lang!, root!.dataset.apiBase ?? "", id);
    status!.hidden = true;
    detail!.hidden = false;
    correction!.hidden = false;
  } catch (error) {
    console.error("Vessel detail request failed", error);
    status!.textContent = messages[lang!].error;
    retry!.hidden = false;
  }
}

retry.addEventListener("click", () => void load());
void load();
