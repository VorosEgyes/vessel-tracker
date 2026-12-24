import { createApiClient, type components } from "@vessel-tracker/api-client";
import { countryFlag, countryName } from "../lib/catalog";
import { readEditorSession } from "../lib/editor-session";
import { photoSourceParts, photoUrl, vesselMessages } from "../lib/vessel";

type EditingView = components["schemas"]["VesselEditingView"];
type FieldUpdate = components["schemas"]["VesselFieldUpdate"];
type TranslationUpdate = components["schemas"]["VesselTranslationUpdate"];
type VesselType = components["schemas"]["VesselType"];
type VesselCategory = components["schemas"]["VesselCategory"];
type Operator = components["schemas"]["Operator"];
type Port = components["schemas"]["Port"];
type Country = components["schemas"]["Country"];
type ListItem = components["schemas"]["VesselListItem"];

function required<T extends HTMLElement>(selector: string): T {
  const element = document.querySelector<T>(selector);
  if (!element) throw new Error(`Missing element: ${selector}`);
  return element;
}

const root = required<HTMLElement>("#vessel-sheet");
const picker = required<HTMLElement>("#sheet-picker");
const searchForm = required<HTMLFormElement>("#sheet-search");
const searchInput = required<HTMLInputElement>('#sheet-search input[name="q"]');
const pickerStatus = required<HTMLElement>("#sheet-picker-status");
const results = required<HTMLUListElement>("#sheet-results");
const message = required<HTMLElement>("#sheet-message");
const editor = required<HTMLElement>("#sheet-editor");
const backButton = required<HTMLButtonElement>("#sheet-back");
const langSelect = required<HTMLSelectElement>("#sheet-lang");
const langNote = required<HTMLElement>("#sheet-lang-note");
const saveButton = required<HTMLButtonElement>("#sheet-save");
const changeCount = required<HTMLElement>("#sheet-change-count");
const changesList = required<HTMLUListElement>("#sheet-changes");
const changesEmpty = required<HTMLElement>("#sheet-changes-empty");
const sheetBody = required<HTMLElement>("#sheet-body");
const nameInput = required<HTMLInputElement>("#sheet-name");
const descriptionInput = required<HTMLTextAreaElement>("#sheet-description");
const descriptionLang = required<HTMLElement>("#sheet-desc-lang");
const areaLabel = required<HTMLElement>("#sheet-area-label");
const idLabel = required<HTMLElement>("#sheet-id-label");
const flagGlyph = required<HTMLElement>("#sheet-flag");
const selfPropelled = required<HTMLElement>("#sheet-self-propelled");
const factBuilt = required<HTMLElement>("#sheet-fact-built");
const factLength = required<HTMLElement>("#sheet-fact-length");
const factPassengers = required<HTMLElement>("#sheet-fact-passengers");
const factDraught = required<HTMLElement>("#sheet-fact-draught");
const photoWrap = required<HTMLElement>("#sheet-photo-wrap");
const photoImage = required<HTMLImageElement>("#sheet-photo");
const photoSource = required<HTMLElement>("#sheet-photo-source");
const photoRights = required<HTMLElement>("#sheet-photo-rights");
const originsList = required<HTMLUListElement>("#sheet-origins");

const client = createApiClient({
  baseUrl: root.dataset.apiBase || location.origin,
});
const apiBase = root.dataset.apiBase || "";

const LANGUAGES = ["hu", "en", "de"] as const;
type Lang = (typeof LANGUAGES)[number];
const LANG_LABELS: Record<Lang, string> = {
  hu: "magyar",
  en: "angol",
  de: "német",
};
const LANG_SHORT: Record<Lang, string> = { hu: "HU", en: "EN", de: "DE" };

const VESSEL_FIELDS = [
  "length_m",
  "beam_m",
  "draught_max_m",
  "draught_reference",
  "engine_description",
  "power_kw",
  "passenger_capacity",
  "build_year",
  "category_code",
  "operator_id",
  "home_port_id",
  "status",
  "vessel_type_code",
  "operating_area",
  "flag_country_code",
  "mmsi",
  "eni",
  "imo",
  "callsign",
] as const;
type VesselField = (typeof VESSEL_FIELDS)[number];

const FIELD_LABELS: Record<VesselField, string> = {
  length_m: "Hossz",
  beam_m: "Szélesség",
  draught_max_m: "Legnagyobb merülés",
  draught_reference: "Merülés referenciája",
  engine_description: "Motor leírása",
  power_kw: "Teljesítmény (kW)",
  passenger_capacity: "Befogadó képesség",
  build_year: "Építési év",
  category_code: "Megjelenítési kategória",
  operator_id: "Üzemeltető",
  home_port_id: "Honos kikötő",
  status: "Állapot",
  vessel_type_code: "Hajótípus",
  operating_area: "Vízterület",
  flag_country_code: "Zászlóország",
  mmsi: "MMSI",
  eni: "ENI",
  imo: "IMO",
  callsign: "Hívójel",
};
const INTEGER_FIELDS = new Set<VesselField>([
  "power_kw",
  "passenger_capacity",
  "build_year",
  "operator_id",
  "home_port_id",
]);
const DECIMAL_FIELDS = new Set<VesselField>([
  "length_m",
  "beam_m",
  "draught_max_m",
]);
const REQUIRED_FIELDS = new Set<VesselField>([
  "status",
  "vessel_type_code",
  "operating_area",
]);
const IDENTIFIER_DIGITS: Partial<Record<VesselField, number>> = {
  mmsi: 9,
  eni: 8,
  imo: 7,
};

const fieldControls = new Map<
  VesselField,
  HTMLInputElement | HTMLSelectElement
>();
for (const element of document.querySelectorAll<
  HTMLInputElement | HTMLSelectElement
>("[data-field]")) {
  const field = element.dataset.field as VesselField | undefined;
  if (field && (VESSEL_FIELDS as readonly string[]).includes(field)) {
    fieldControls.set(field, element);
  }
}

let types: VesselType[] = [];
let categories: VesselCategory[] = [];
let operators: Operator[] = [];
let ports: Port[] = [];
let countries: Country[] = [];

let editing: EditingView | undefined;
let originalFields: Record<string, string | null> = {};
let originalTranslations: Partial<
  Record<Lang, { name: string | null; description: string | null }>
> = {};
let draft: Record<Lang, { name: string; description: string }> = {
  hu: { name: "", description: "" },
  en: { name: "", description: "" },
  de: { name: "", description: "" },
};
let saving = false;
let viewRequestId = 0;

function setMessage(text: string) {
  message.textContent = text;
}

function selectedLang(): Lang {
  const value = langSelect.value;
  return value === "en" || value === "de" ? value : "hu";
}

function controlValue(field: VesselField): string | null {
  const control = fieldControls.get(field);
  if (!control) return null;
  const raw = control.value.trim();
  return raw === "" ? null : raw;
}

function fieldsFromView(view: EditingView): Record<string, string | null> {
  const result: Record<string, string | null> = {};
  for (const field of VESSEL_FIELDS) {
    result[field] = view.fields[field] ?? null;
  }
  return result;
}

function appendOptions(
  select: HTMLSelectElement,
  entries: readonly [string, string][],
) {
  const existing = new Map(
    [...select.options].map((option) => [option.value, option]),
  );
  const fragment = document.createDocumentFragment();
  for (const [value, label] of entries) {
    const found = existing.get(value);
    if (found) {
      found.textContent = label;
      continue;
    }
    const option = document.createElement("option");
    option.value = value;
    option.textContent = label;
    fragment.append(option);
    existing.set(value, option);
  }
  select.append(fragment);
}

function operatorLabel(item: Operator): string {
  return item.name.trim() || item.legal_name.trim() || `Üzemeltető #${item.id}`;
}

function ensureSelectOption(
  select: HTMLSelectElement,
  value: string,
  field: VesselField,
) {
  if (!value) return;
  if ([...select.options].some((option) => option.value === value)) return;
  let label = value;
  if (field === "operator_id") label = `Üzemeltető #${value}`;
  else if (field === "home_port_id") label = `Kikötő #${value}`;
  else if (field === "flag_country_code")
    label = `${countryName(value, "hu")} (${value})`;
  const option = document.createElement("option");
  option.value = value;
  option.textContent = label;
  select.append(option);
}

function populateOptions() {
  const typeSelect = fieldControls.get("vessel_type_code");
  if (typeSelect instanceof HTMLSelectElement) {
    appendOptions(
      typeSelect,
      types.map((item) => [item.code, `${item.name} (${item.code})`]),
    );
  }
  const categorySelect = fieldControls.get("category_code");
  if (categorySelect instanceof HTMLSelectElement) {
    appendOptions(
      categorySelect,
      categories.map((item) => [item.code, item.name]),
    );
  }
  const operatorSelect = fieldControls.get("operator_id");
  if (operatorSelect instanceof HTMLSelectElement) {
    appendOptions(
      operatorSelect,
      operators.map((item) => [String(item.id), operatorLabel(item)]),
    );
  }
  const portSelect = fieldControls.get("home_port_id");
  if (portSelect instanceof HTMLSelectElement) {
    appendOptions(
      portSelect,
      ports.map((item) => [String(item.id), item.name]),
    );
  }
  const countrySelect = fieldControls.get("flag_country_code");
  if (countrySelect instanceof HTMLSelectElement) {
    appendOptions(
      countrySelect,
      countries.map((item) => [item.code, `${item.name_local} (${item.code})`]),
    );
  }
}

async function loadTypes() {
  try {
    const result = await client.GET("/api/v1/vessel-types", {
      params: { query: { lang: "hu", page: 1, per_page: 200 } },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (result.response.ok && result.data) types = result.data.data;
  } catch {
    // **Az ures lista is ervenyes** -> **ilyenkor a jelenlegi ertek
    // kerul a valasztoba** (az `ensureSelectOption`).
  }
}

async function loadCategories() {
  try {
    const result = await client.GET("/api/v1/vessel-categories", {
      params: { query: { lang: "hu", page: 1, per_page: 200 } },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (result.response.ok && result.data) categories = result.data.data;
  } catch {
    // **Az ures lista is ervenyes.**
  }
}

async function loadOperators() {
  try {
    const result = await client.GET("/api/v1/operators", {
      params: { query: { lang: "hu", page: 1, per_page: 200 } },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (result.response.ok && result.data) operators = result.data.data;
  } catch {
    // **Az ures lista is ervenyes.**
  }
}

async function loadPorts() {
  try {
    const result = await client.GET("/api/v1/ports", {
      params: { query: { lang: "hu", page: 1, per_page: 200 } },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (result.response.ok && result.data) ports = result.data.data;
  } catch {
    // **Az ures lista is ervenyes.**
  }
}

async function loadCountries() {
  try {
    const result = await client.GET("/api/v1/countries", {
      params: { query: { page: 1, per_page: 200 } },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (result.response.ok && result.data) countries = result.data.data;
  } catch {
    // **Az ures lista is ervenyes.**
  }
}

async function loadReferences() {
  await Promise.all([
    loadTypes(),
    loadCategories(),
    loadOperators(),
    loadPorts(),
    loadCountries(),
  ]);
  populateOptions();
  updatePreviews();
}

function updatePreviews() {
  const flagCode = controlValue("flag_country_code");
  const glyph = flagCode ? countryFlag(flagCode) : "";
  if (flagCode && glyph) {
    const name = countryName(flagCode, "hu");
    flagGlyph.textContent = glyph;
    flagGlyph.setAttribute("aria-label", name);
    flagGlyph.title = name;
    flagGlyph.hidden = false;
  } else {
    flagGlyph.hidden = true;
    flagGlyph.textContent = "";
    flagGlyph.removeAttribute("aria-label");
    flagGlyph.removeAttribute("title");
  }

  const typeCode = controlValue("vessel_type_code");
  const type = types.find((item) => item.code === typeCode);
  selfPropelled.textContent = type
    ? type.is_self_propelled
      ? vesselMessages.hu.selfPropelled
      : vesselMessages.hu.notSelfPropelled
    : "–";

  areaLabel.textContent = controlValue("operating_area")?.toUpperCase() ?? "–";

  const built = controlValue("build_year");
  const length = controlValue("length_m");
  const passengers = controlValue("passenger_capacity");
  const draught = controlValue("draught_max_m");
  factBuilt.textContent = built ?? "–";
  factLength.textContent = length ? `${length} m` : "–";
  factPassengers.textContent = passengers
    ? `${passengers} ${vesselMessages.hu.passengerUnit}`
    : "–";
  factDraught.textContent = draught ? `${draught} m` : "–";

  for (const field of VESSEL_FIELDS) {
    const control = fieldControls.get(field);
    if (!control) continue;
    const changed = controlValue(field) !== (originalFields[field] ?? null);
    control.classList.toggle("is-changed", changed);
  }
}

function displayValue(field: VesselField, value: string | null): string {
  if (value === null) return "nincs érték";
  const control = fieldControls.get(field);
  if (control instanceof HTMLSelectElement) {
    const option = [...control.options].find((item) => item.value === value);
    return option?.textContent?.trim() || value;
  }
  return value;
}

function shorten(value: string, limit = 48): string {
  const text = value.replace(/\s+/g, " ").trim();
  return text.length > limit ? `${text.slice(0, limit)}…` : text;
}

type TranslationChange = {
  lang: Lang;
  body: TranslationUpdate;
  nameChanged: boolean;
  descriptionChanged: boolean;
};

function translationChanges(): TranslationChange[] {
  const result: TranslationChange[] = [];
  for (const lang of LANGUAGES) {
    const original = originalTranslations[lang] ?? null;
    const current = draft[lang];
    const name = current.name.trim();
    const description = current.description.trim() || null;
    if (original === null) {
      if (!name && description === null) continue;
      result.push({
        lang,
        body: { lang, name, description },
        nameChanged: true,
        descriptionChanged: description !== null,
      });
      continue;
    }
    const nameChanged = name !== (original.name ?? "");
    const descriptionChanged = description !== (original.description ?? null);
    if (!nameChanged && !descriptionChanged) continue;
    const body: TranslationUpdate = { lang };
    if (nameChanged) body.name = name;
    if (descriptionChanged) body.description = description;
    result.push({ lang, body, nameChanged, descriptionChanged });
  }
  return result;
}

type Changes = {
  fields: Record<string, string | number | null>;
  translations: TranslationChange[];
};

function computeChanges(): Changes {
  const fields: Record<string, string | number | null> = {};
  for (const field of VESSEL_FIELDS) {
    const current = controlValue(field);
    const original = originalFields[field] ?? null;
    if (current === original) continue;
    if (INTEGER_FIELDS.has(field)) {
      fields[field] = current === null ? null : Number(current);
    } else {
      fields[field] = current;
    }
  }
  return { fields, translations: translationChanges() };
}

function markInvalid(invalid: ReadonlySet<string>) {
  for (const field of VESSEL_FIELDS) {
    const control = fieldControls.get(field);
    if (!control) continue;
    control.classList.toggle("is-invalid", invalid.has(field));
  }
  nameInput.classList.toggle("is-invalid", invalid.has("translation-name"));
  descriptionInput.classList.toggle(
    "is-invalid",
    invalid.has("translation-description"),
  );
}

function validate(changes: Changes): {
  errors: string[];
  invalid: Set<string>;
} {
  const errors: string[] = [];
  const invalid = new Set<string>();
  for (const field of VESSEL_FIELDS) {
    if (!(field in changes.fields)) continue;
    const value = controlValue(field);
    if (REQUIRED_FIELDS.has(field) && value === null) {
      errors.push(`A(z) ${FIELD_LABELS[field]} kötelező.`);
      invalid.add(field);
      continue;
    }
    if (value === null) continue;
    if (DECIMAL_FIELDS.has(field)) {
      if (!/^\d+(?:\.\d+)?$/.test(value)) {
        errors.push(
          `A(z) ${FIELD_LABELS[field]} szám legyen (mértékegység nélkül, ponttal).`,
        );
        invalid.add(field);
      }
    } else if (INTEGER_FIELDS.has(field)) {
      if (!/^\d+$/.test(value) || !Number.isSafeInteger(Number(value))) {
        errors.push(
          `A(z) ${FIELD_LABELS[field]} nemnegatív egész szám legyen.`,
        );
        invalid.add(field);
      }
    } else if (field in IDENTIFIER_DIGITS) {
      const digits = IDENTIFIER_DIGITS[field]!;
      if (
        value.length !== digits ||
        !/^\d+$/.test(value) ||
        /^0+$/.test(value)
      ) {
        errors.push(
          `A(z) ${FIELD_LABELS[field]} ${digits} számjegy legyen (nem csupa nulla).`,
        );
        invalid.add(field);
      }
    } else if (field === "callsign" && value.length > 32) {
      errors.push("A hívójel legfeljebb 32 karakter legyen.");
      invalid.add(field);
    }
  }
  for (const change of changes.translations) {
    if (typeof change.body.name === "string" && !change.body.name.trim()) {
      errors.push(`A(z) ${LANG_LABELS[change.lang]} név nem lehet üres.`);
      invalid.add("translation-name");
    }
  }
  return { errors, invalid };
}

function renderChanges() {
  if (!editing) return;
  const changes = computeChanges();
  const rows = document.createDocumentFragment();
  let count = 0;
  for (const field of VESSEL_FIELDS) {
    const current = controlValue(field);
    const original = originalFields[field] ?? null;
    if (current === original) continue;
    count++;
    const row = document.createElement("li");
    row.textContent = `${FIELD_LABELS[field]}: ${displayValue(field, original)} → ${displayValue(field, current)}`;
    rows.append(row);
  }
  for (const change of changes.translations) {
    const original = originalTranslations[change.lang] ?? null;
    if (change.nameChanged) {
      count++;
      const row = document.createElement("li");
      row.textContent = `${LANG_SHORT[change.lang]} név: ${shorten(original?.name ?? "nincs érték")} → ${shorten(draft[change.lang].name.trim() || "nincs érték")}`;
      rows.append(row);
    }
    if (change.descriptionChanged) {
      count++;
      const row = document.createElement("li");
      row.textContent = `${LANG_SHORT[change.lang]} leírás módosítva`;
      rows.append(row);
    }
  }
  changesList.replaceChildren(rows);
  changesEmpty.hidden = count > 0;
  changeCount.textContent = count > 0 ? `${count} mentetlen változás` : "";
  saveButton.disabled = saving || count === 0;
}

function updateLangNote() {
  const lang = selectedLang();
  const saved = originalTranslations[lang];
  langNote.textContent = saved
    ? `Mentett név ezen a nyelven: ${saved.name ?? "–"}`
    : "Ehhez a nyelvhez még nincs mentett fordítás; a mentéshez név kell.";
}

function fillLanguageFields() {
  const lang = selectedLang();
  nameInput.value = draft[lang].name;
  descriptionInput.value = draft[lang].description;
  descriptionLang.textContent = LANG_LABELS[lang];
  updateLangNote();
}

function renderOrigins(items: EditingView["origins"]) {
  const rows = document.createDocumentFragment();
  for (const item of items ?? []) {
    const row = document.createElement("li");
    row.textContent = `${item.field_name}: ${item.value_snapshot ?? "nincs érték"} (${item.origin}, ${item.observed_at})`;
    rows.append(row);
  }
  originsList.replaceChildren(rows);
}

function renderPhoto(view: EditingView) {
  const main = [...(view.photos ?? [])]
    .sort((a, b) => a.position - b.position)
    .find((photo) => photo.position === 1);
  photoImage.onerror = null;
  photoImage.onload = null;
  if (!main) {
    photoWrap.hidden = true;
    photoImage.removeAttribute("src");
    return;
  }
  const source = photoSourceParts(main.source);
  photoSource.textContent = source.label || "–";
  photoRights.textContent = main.rights || "–";
  photoImage.onerror = () => {
    photoWrap.hidden = true;
  };
  photoImage.onload = () => {
    photoWrap.hidden = false;
  };
  photoImage.src = photoUrl(apiBase, view.id, main);
  photoImage.alt = view.translations.hu?.name ?? view.slug;
  photoWrap.hidden = false;
}

function applyFieldValues(view: EditingView) {
  for (const field of VESSEL_FIELDS) {
    const control = fieldControls.get(field);
    if (!control) continue;
    const value = view.fields[field] ?? "";
    if (control instanceof HTMLSelectElement) {
      ensureSelectOption(control, value, field);
    }
    control.value = value;
    control.classList.remove("is-changed", "is-invalid");
  }
}

function applyView(view: EditingView) {
  editing = view;
  originalFields = fieldsFromView(view);
  originalTranslations = {};
  draft = {
    hu: { name: "", description: "" },
    en: { name: "", description: "" },
    de: { name: "", description: "" },
  };
  for (const lang of LANGUAGES) {
    const translation = view.translations[lang];
    originalTranslations[lang] = translation
      ? {
          name: translation.name ?? null,
          description: translation.description ?? null,
        }
      : undefined;
    draft[lang] = {
      name: translation?.name ?? "",
      description: translation?.description ?? "",
    };
  }
  idLabel.textContent = `#${view.id}`;
  applyFieldValues(view);
  renderPhoto(view);
  renderOrigins(view.origins ?? []);
  fillLanguageFields();
  updatePreviews();
  markInvalid(new Set());
  renderChanges();
}

async function fetchView(vesselId: number): Promise<EditingView | null> {
  const result = await client.GET("/api/admin/v1/vessels/{vessel_id}", {
    params: { path: { vessel_id: vesselId } },
    credentials: "include",
    cache: "no-store",
    referrerPolicy: "no-referrer",
  });
  if (!result.response.ok || !result.data) return null;
  return result.data as EditingView;
}

function statusMessage(status: number): string {
  if (status === 401)
    return "Érvényes szerkesztői munkamenet szükséges; jelentkezz be a szerkesztői felületen.";
  if (status === 403)
    return "A művelet nincs engedélyezve (pl. kötelező jelszócsere).";
  if (status === 404) return "A hajó nem található.";
  if (status === 422)
    return "Érvénytelen mezőérték vagy már más hajóhoz tartozó azonosító.";
  if (status === 503) return "A szerkesztői felület jelenleg nem érhető el.";
  return "Próbáld újra később.";
}

async function openVessel(vesselId: number) {
  if (!Number.isSafeInteger(vesselId) || vesselId < 1) return;
  const requestId = ++viewRequestId;
  setMessage("A hajó betöltése…");
  const view = await fetchView(vesselId);
  if (requestId !== viewRequestId) return;
  if (!view) {
    setMessage("A hajó nem tölthető be. " + statusMessage(0));
    return;
  }
  applyView(view);
  picker.hidden = true;
  editor.hidden = false;
  setMessage("");
  history.replaceState(null, "", `?id=${view.id}`);
  window.scrollTo({ top: 0 });
}

async function loadList() {
  const query = searchInput.value.trim();
  pickerStatus.textContent = "A hajólista betöltése…";
  try {
    const result = await client.GET("/api/v1/vessels", {
      params: {
        query: {
          area: "duna",
          lang: "hu",
          q: query || undefined,
          page: 1,
          per_page: 50,
        },
      },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (!result.response.ok || !result.data) {
      pickerStatus.textContent =
        "A hajólista nem tölthető be. Próbáld újra később.";
      return;
    }
    const items = result.data.data as ListItem[];
    const rows = document.createDocumentFragment();
    for (const item of items) {
      const row = document.createElement("li");
      const link = document.createElement("a");
      link.href = `/szerkeszto/adatlap/?id=${item.id}`;
      link.textContent = `${item.name} · ${item.vessel_type_name}${
        item.identifier ? ` · ${item.identifier}` : ""
      }`;
      link.addEventListener("click", (event) => {
        event.preventDefault();
        void openVessel(item.id);
      });
      row.append(link);
      rows.append(row);
    }
    results.replaceChildren(rows);
    pickerStatus.textContent = items.length ? "" : "Nincs találat.";
  } catch {
    pickerStatus.textContent =
      "A hajólista nem tölthető be. Próbáld újra később.";
  }
}

function onFormChange(event: Event) {
  const target = event.target;
  if (target instanceof HTMLElement) {
    target.classList.remove("is-invalid");
    if (target.id === "sheet-name" && editing) {
      draft[selectedLang()].name = (target as HTMLInputElement).value;
    } else if (target.id === "sheet-description" && editing) {
      draft[selectedLang()].description = (target as HTMLTextAreaElement).value;
    }
  }
  updatePreviews();
  renderChanges();
}

async function save() {
  if (!editing || saving) return;
  const vesselId = editing.id;
  const changes = computeChanges();
  const { errors, invalid } = validate(changes);
  markInvalid(invalid);
  if (errors.length) {
    setMessage(errors.join(" "));
    return;
  }
  const hasFieldChanges = Object.keys(changes.fields).length > 0;
  if (!hasFieldChanges && changes.translations.length === 0) {
    setMessage("Nincs mentetlen változás.");
    return;
  }
  saving = true;
  saveButton.disabled = true;
  setMessage("Mentés…");
  try {
    const session = await readEditorSession(client);
    if (editing?.id !== vesselId) return;
    if (!session) {
      setMessage(statusMessage(401));
      return;
    }
    if (session.passwordChangeRequired) {
      setMessage(statusMessage(403));
      return;
    }
    const csrf = { "X-CSRF-Token": session.csrfToken };
    let fieldsOk = true;
    let fieldsStatus = 0;
    if (hasFieldChanges) {
      const result = await client.PATCH("/api/admin/v1/vessels/{vessel_id}", {
        params: { path: { vessel_id: vesselId }, header: csrf },
        body: changes.fields as unknown as FieldUpdate,
        credentials: "include",
        cache: "no-store",
        referrerPolicy: "no-referrer",
      });
      if (editing?.id !== vesselId) return;
      if (result.response.status !== 204) {
        fieldsOk = false;
        fieldsStatus = result.response.status;
      }
    }
    const savedLangs: Lang[] = [];
    let failedLang: { lang: Lang; status: number } | null = null;
    if (fieldsOk) {
      for (const change of changes.translations) {
        const result = await client.PATCH(
          "/api/admin/v1/vessels/{vessel_id}/i18n",
          {
            params: { path: { vessel_id: vesselId }, header: csrf },
            body: change.body,
            credentials: "include",
            cache: "no-store",
            referrerPolicy: "no-referrer",
          },
        );
        if (editing?.id !== vesselId) return;
        if (result.response.status === 204) {
          savedLangs.push(change.lang);
        } else {
          failedLang = { lang: change.lang, status: result.response.status };
          break;
        }
      }
    }
    if (!fieldsOk) {
      setMessage(`A mentés nem sikerült. ${statusMessage(fieldsStatus)}`);
      return;
    }
    const anySaved = hasFieldChanges || savedLangs.length > 0;
    if (anySaved) {
      const fresh = await fetchView(vesselId);
      if (editing?.id !== vesselId) return;
      if (fresh) {
        editing = fresh;
        originalFields = fieldsFromView(fresh);
        applyFieldValues(fresh);
        renderOrigins(fresh.origins ?? []);
        const changedLangs = new Set(
          changes.translations.map((change) => change.lang),
        );
        for (const lang of LANGUAGES) {
          if (changedLangs.has(lang) && !savedLangs.includes(lang)) continue;
          const saved = fresh.translations[lang];
          originalTranslations[lang] = saved
            ? {
                name: saved.name ?? null,
                description: saved.description ?? null,
              }
            : undefined;
          draft[lang] = {
            name: saved?.name ?? "",
            description: saved?.description ?? "",
          };
        }
        fillLanguageFields();
        updatePreviews();
        markInvalid(new Set());
        renderChanges();
      }
    }
    if (failedLang) {
      const reason =
        failedLang.status === 401
          ? "Lejárt a munkamenet."
          : failedLang.status === 422
            ? "A fordítás értéke nem megfelelő (pl. üres név)."
            : statusMessage(failedLang.status);
      setMessage(
        `A mezők elmentve, de a(z) ${LANG_LABELS[failedLang.lang]} nyelvű fordítás mentése nem sikerült. ${reason}`,
      );
    } else {
      setMessage("A mentés sikerült.");
    }
  } catch (error) {
    console.error("Vessel sheet save failed", error);
    if (editing?.id === vesselId)
      setMessage("A mentés nem sikerült. Próbáld újra később.");
  } finally {
    saving = false;
    if (editing?.id === vesselId) renderChanges();
  }
}

searchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void loadList();
});

backButton.addEventListener("click", () => {
  viewRequestId++;
  editing = undefined;
  editor.hidden = true;
  picker.hidden = false;
  setMessage("");
  history.replaceState(null, "", "/szerkeszto/adatlap/");
  void loadList();
});

langSelect.addEventListener("change", () => {
  fillLanguageFields();
  renderChanges();
});

sheetBody.addEventListener("input", onFormChange);
sheetBody.addEventListener("change", onFormChange);
saveButton.addEventListener("click", () => void save());

void loadReferences();
const initialId = Number(new URLSearchParams(location.search).get("id"));
if (Number.isSafeInteger(initialId) && initialId > 0) {
  void openVessel(initialId);
} else {
  void loadList();
}
