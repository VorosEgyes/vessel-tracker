import { createApiClient, type components } from "@vessel-tracker/api-client";
import { countryFlag, countryName } from "../lib/catalog";
import { readEditorSession } from "../lib/editor-session";
import {
  compareOptionLabels,
  sortOptionEntries,
  type OptionEntry,
} from "../lib/option-order";
import {
  formatTimestamp,
  originLabel,
  photoSourceParts,
  photoUrl,
  vesselMessages,
} from "../lib/vessel";

type EditingView = components["schemas"]["VesselEditingView"];
type FieldUpdate = components["schemas"]["VesselFieldUpdate"];
type TranslationUpdate = components["schemas"]["VesselTranslationUpdate"];
type FieldOrigin = components["schemas"]["FieldOrigin"];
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
const missingOnly = root.dataset.filter === "missing-photos";
const pickerPath = missingOnly
  ? "/szerkeszto/forditasok/"
  : "/szerkeszto/adatlap/";
const picker = required<HTMLElement>("#sheet-picker");
const searchForm = required<HTMLFormElement>("#sheet-search");
const searchInput = required<HTMLInputElement>('#sheet-search input[name="q"]');
const pickerStatus = required<HTMLElement>("#sheet-picker-status");
const results = required<HTMLUListElement>("#sheet-results");
const message = required<HTMLElement>("#sheet-message");
const editor = required<HTMLElement>("#sheet-editor");
const backButton = required<HTMLButtonElement>("#sheet-back");
const saveButton = required<HTMLButtonElement>("#sheet-save");
const deleteButton = required<HTMLButtonElement>("#sheet-delete");
const discardButton = required<HTMLButtonElement>("#sheet-discard");
const changeCount = required<HTMLElement>("#sheet-change-count");
const changesList = required<HTMLUListElement>("#sheet-changes");
const changesEmpty = required<HTMLElement>("#sheet-changes-empty");
const sheetBody = required<HTMLElement>("#sheet-body");
const nameInput = required<HTMLInputElement>("#sheet-name");
const nameLang = required<HTMLElement>("#sheet-name-lang");
const descriptionInput = required<HTMLTextAreaElement>("#sheet-description");
const descriptionLang = required<HTMLElement>("#sheet-desc-lang");
const descriptionCount = required<HTMLElement>("#sheet-desc-count");
const langNote = required<HTMLElement>("#sheet-lang-note");
const heading = required<HTMLElement>("#sheet-heading");
const areaLabel = required<HTMLElement>("#sheet-area-label");
const idLabel = required<HTMLElement>("#sheet-id-label");
const flagGlyph = required<HTMLElement>("#sheet-flag");
const selfPropelled = required<HTMLElement>("#sheet-self-propelled");
const photoWrap = required<HTMLElement>("#sheet-photo-wrap");
const photoImage = required<HTMLImageElement>("#sheet-photo");
const photoSource = required<HTMLElement>("#sheet-photo-source");
const photoRights = required<HTMLElement>("#sheet-photo-rights");
const langTabs = Array.from(
  document.querySelectorAll<HTMLButtonElement>("[data-sheet-lang]"),
);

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
  engine_description: "Motor",
  power_kw: "Teljesítmény (kW)",
  passenger_capacity: "Befogadó képesség (fő)",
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
let originRows: FieldOrigin[] = [];
let originalFields: Record<string, string | null> = {};
let originalTranslations: Partial<
  Record<Lang, { name: string | null; description: string | null }>
> = {};
let draft: Record<Lang, { name: string; description: string }> = {
  hu: { name: "", description: "" },
  en: { name: "", description: "" },
  de: { name: "", description: "" },
};
let activeLang: Lang = "hu";
let saving = false;
let deleting = false;
let viewRequestId = 0;

function setMessage(text: string, tone: "info" | "error" = "info") {
  message.textContent = text;
  message.classList.toggle("is-error", tone === "error" && text !== "");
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
  entries: readonly OptionEntry[],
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
  // **A HIANYZÓ ÉRTÉK IS ABC-HELYEN** -> **a lista sorrendje nem
  // törik meg** (a `populateOptions` a betöltött értékeket rendezi) ->
  // **az üres értékű (helykitöltő) opció az első helyen marad**.
  const next = [...select.options].find(
    (item) =>
      item.value !== "" &&
      compareOptionLabels(item.textContent ?? "", label) > 0,
  );
  select.insertBefore(option, next ?? null);
}

function populateOptions() {
  const typeSelect = fieldControls.get("vessel_type_code");
  if (typeSelect instanceof HTMLSelectElement) {
    appendOptions(
      typeSelect,
      sortOptionEntries(
        types.map(
          (item): OptionEntry => [item.code, `${item.name} (${item.code})`],
        ),
      ),
    );
  }
  const categorySelect = fieldControls.get("category_code");
  if (categorySelect instanceof HTMLSelectElement) {
    appendOptions(
      categorySelect,
      sortOptionEntries(
        categories.map((item): OptionEntry => [item.code, item.name]),
      ),
    );
  }
  const operatorSelect = fieldControls.get("operator_id");
  if (operatorSelect instanceof HTMLSelectElement) {
    appendOptions(
      operatorSelect,
      sortOptionEntries(
        operators.map(
          (item): OptionEntry => [String(item.id), operatorLabel(item)],
        ),
      ),
    );
  }
  const portSelect = fieldControls.get("home_port_id");
  if (portSelect instanceof HTMLSelectElement) {
    appendOptions(
      portSelect,
      sortOptionEntries(
        ports.map((item): OptionEntry => [String(item.id), item.name]),
      ),
    );
  }
  const countrySelect = fieldControls.get("flag_country_code");
  if (countrySelect instanceof HTMLSelectElement) {
    appendOptions(
      countrySelect,
      sortOptionEntries(
        countries.map(
          (item): OptionEntry => [
            item.code,
            `${item.name_local} (${item.code})`,
          ],
        ),
      ),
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

function updateDescCount() {
  descriptionCount.textContent = String(descriptionInput.value.length);
}

function updateLangNote() {
  const saved = originalTranslations[activeLang];
  langNote.textContent = saved?.name
    ? `Ezen a nyelven mentett név: ${saved.name}`
    : "Ehhez a nyelvhez még nincs mentett fordítás; mentéshez add meg a nevet.";
}

function langDirty(lang: Lang): boolean {
  const original = originalTranslations[lang] ?? null;
  const current = draft[lang];
  const name = current.name.trim();
  const description = current.description.trim() || null;
  if (original === null) return Boolean(name) || description !== null;
  return (
    name !== (original.name ?? "") ||
    description !== (original.description ?? null)
  );
}

function updateLangTabs() {
  for (const tab of langTabs) {
    const lang = tab.dataset.sheetLang as Lang | undefined;
    if (!lang) continue;
    tab.setAttribute("aria-pressed", lang === activeLang ? "true" : "false");
    tab.classList.toggle("is-dirty", editing ? langDirty(lang) : false);
  }
}

function formatOrigin(item: FieldOrigin): string {
  const parts = [originLabel(item.origin, "hu")];
  if (item.confidence != null) {
    parts.push(`${Math.round(item.confidence * 100)}%`);
  }
  try {
    parts.push(formatTimestamp(item.observed_at, "hu"));
  } catch {
    parts.push(item.observed_at);
  }
  return parts.join(" · ");
}

function updateFieldOrigins() {
  for (const element of sheetBody.querySelectorAll<HTMLElement>(
    "[data-origin-for]",
  )) {
    const key = element.dataset.originFor;
    if (!key) continue;
    const resolved =
      key === "name" || key === "description" ? `${key}.${activeLang}` : key;
    const matches = originRows.filter((item) => item.field_name === resolved);
    if (!matches.length) {
      element.hidden = true;
      element.textContent = "";
      element.removeAttribute("title");
      continue;
    }
    element.hidden = false;
    element.textContent = `Eredet: ${matches.map(formatOrigin).join(" | ")}`;
    element.title = matches
      .map((item) => `${item.value_snapshot ?? "–"} · ${item.observed_at}`)
      .join("\n");
  }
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

  for (const field of VESSEL_FIELDS) {
    const control = fieldControls.get(field);
    if (!control) continue;
    const changed = controlValue(field) !== (originalFields[field] ?? null);
    control.classList.toggle("is-changed", changed);
    control.closest(".sheet-field")?.classList.toggle("is-changed", changed);
  }

  if (editing) {
    heading.textContent =
      draft.hu.name.trim() || editing.translations.hu?.name || editing.slug;
  }
  updateDescCount();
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

function wrapperFor(key: string): HTMLElement | null {
  return sheetBody.querySelector<HTMLElement>(`[data-field-wrap="${key}"]`);
}

function clearError(key: string) {
  const wrapper = wrapperFor(key);
  if (!wrapper) return;
  wrapper.classList.remove("is-invalid");
  const control = wrapper.querySelector<HTMLElement>("input, select, textarea");
  control?.removeAttribute("aria-invalid");
  const error = wrapper.querySelector<HTMLElement>(".sheet-field-error");
  if (error) {
    error.textContent = "";
    error.hidden = true;
  }
}

function markInvalid(messages: ReadonlyMap<string, string>) {
  for (const wrapper of sheetBody.querySelectorAll<HTMLElement>(
    ".sheet-field",
  )) {
    const key = wrapper.dataset.fieldWrap ?? "";
    const text = messages.get(key);
    const control = wrapper.querySelector<HTMLElement>(
      "input, select, textarea",
    );
    const error = wrapper.querySelector<HTMLElement>(".sheet-field-error");
    wrapper.classList.toggle("is-invalid", Boolean(text));
    if (text) control?.setAttribute("aria-invalid", "true");
    else control?.removeAttribute("aria-invalid");
    if (error) {
      error.textContent = text ?? "";
      error.hidden = !text;
    }
  }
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

function hasChanges(): boolean {
  const changes = computeChanges();
  return (
    Object.keys(changes.fields).length > 0 || changes.translations.length > 0
  );
}

function validate(changes: Changes): {
  errors: string[];
  messages: Map<string, string>;
} {
  const errors: string[] = [];
  const messages = new Map<string, string>();
  const add = (key: string, text: string) => {
    errors.push(text);
    messages.set(key, text);
  };
  for (const field of VESSEL_FIELDS) {
    if (!(field in changes.fields)) continue;
    const value = controlValue(field);
    if (REQUIRED_FIELDS.has(field) && value === null) {
      add(field, `A(z) ${FIELD_LABELS[field]} kötelező.`);
      continue;
    }
    if (value === null) continue;
    if (DECIMAL_FIELDS.has(field)) {
      if (!/^\d+(?:\.\d+)?$/.test(value)) {
        add(
          field,
          `A(z) ${FIELD_LABELS[field]} szám legyen (mértékegység nélkül, ponttal).`,
        );
      } else if (value.includes(".") && value.split(".")[1].length > 2) {
        add(
          field,
          `A(z) ${FIELD_LABELS[field]} legfeljebb két tizedest tartalmazhat.`,
        );
      }
    } else if (INTEGER_FIELDS.has(field)) {
      if (!/^\d+$/.test(value) || !Number.isSafeInteger(Number(value))) {
        add(field, `A(z) ${FIELD_LABELS[field]} nemnegatív egész szám legyen.`);
      }
    } else if (field in IDENTIFIER_DIGITS) {
      const digits = IDENTIFIER_DIGITS[field]!;
      if (
        value.length !== digits ||
        !/^\d+$/.test(value) ||
        /^0+$/.test(value)
      ) {
        add(
          field,
          `A(z) ${FIELD_LABELS[field]} ${digits} számjegy legyen (nem csupa nulla).`,
        );
      }
    } else if (field === "callsign" && value.length > 32) {
      add(field, "A hívójel legfeljebb 32 karakter legyen.");
    }
  }
  for (const change of changes.translations) {
    if (typeof change.body.name === "string" && !change.body.name.trim()) {
      add("name", `A(z) ${LANG_LABELS[change.lang]} név nem lehet üres.`);
    }
  }
  return { errors, messages };
}

function revertField(field: VesselField) {
  const control = fieldControls.get(field);
  if (!control) return;
  const original = originalFields[field] ?? "";
  if (control instanceof HTMLSelectElement) {
    ensureSelectOption(control, original, field);
  }
  control.value = original;
  clearError(field);
  updatePreviews();
  renderChanges();
}

function revertTranslation(lang: Lang, part: "name" | "description") {
  const original = originalTranslations[lang];
  if (!original) {
    draft[lang].name = "";
    draft[lang].description = "";
  } else {
    draft[lang][part] = original[part] ?? "";
  }
  if (activeLang === lang) fillLanguageFields();
  clearError(part);
  updatePreviews();
  renderChanges();
}

type ChangeRow = {
  label: string;
  from: string;
  to: string;
  revert: () => void;
};

function renderChanges() {
  updateLangTabs();
  if (!editing) return;
  const changes = computeChanges();
  const rows: ChangeRow[] = [];
  for (const field of VESSEL_FIELDS) {
    const current = controlValue(field);
    const original = originalFields[field] ?? null;
    if (current === original) continue;
    rows.push({
      label: FIELD_LABELS[field],
      from: displayValue(field, original),
      to: displayValue(field, current),
      revert: () => revertField(field),
    });
  }
  for (const change of changes.translations) {
    const original = originalTranslations[change.lang] ?? null;
    if (change.nameChanged) {
      rows.push({
        label: `${LANG_SHORT[change.lang]} név`,
        from: shorten(original?.name ?? "nincs érték"),
        to: shorten(draft[change.lang].name.trim() || "nincs érték"),
        revert: () => revertTranslation(change.lang, "name"),
      });
    }
    if (change.descriptionChanged) {
      rows.push({
        label: `${LANG_SHORT[change.lang]} leírás`,
        from: shorten(original?.description ?? "nincs érték"),
        to: shorten(draft[change.lang].description.trim() || "nincs érték"),
        revert: () => revertTranslation(change.lang, "description"),
      });
    }
  }

  const fragment = document.createDocumentFragment();
  for (const row of rows) {
    const item = document.createElement("li");
    const info = document.createElement("div");
    info.className = "sheet-change-info";
    const label = document.createElement("strong");
    label.className = "sheet-change-label";
    label.textContent = row.label;
    const values = document.createElement("span");
    values.className = "sheet-change-values";
    values.textContent = `${row.from} → ${row.to}`;
    info.append(label, values);
    const revert = document.createElement("button");
    revert.type = "button";
    revert.className = "sheet-change-revert";
    revert.textContent = "Vissza";
    revert.setAttribute("aria-label", `${row.label} visszaállítása`);
    revert.addEventListener("click", () => row.revert());
    item.append(info, revert);
    fragment.append(item);
  }
  changesList.replaceChildren(fragment);
  changesEmpty.hidden = rows.length > 0;
  changeCount.textContent =
    rows.length > 0
      ? `${rows.length} mentetlen változás`
      : "Minden változás mentve";
  saveButton.disabled = saving || deleting || rows.length === 0;
  discardButton.disabled = saving || deleting || rows.length === 0;
  deleteButton.disabled = saving || deleting || !editing;
}

function fillLanguageFields() {
  nameInput.value = draft[activeLang].name;
  descriptionInput.value = draft[activeLang].description;
  const label = LANG_LABELS[activeLang];
  descriptionLang.textContent = label;
  nameLang.textContent = label;
  updateLangNote();
  updateDescCount();
  updateFieldOrigins();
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
  for (const wrapper of sheetBody.querySelectorAll<HTMLElement>(
    ".sheet-field.is-changed, .sheet-field.is-invalid",
  )) {
    wrapper.classList.remove("is-changed", "is-invalid");
  }
}

function applyView(view: EditingView) {
  editing = view;
  originRows = view.origins ?? [];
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
  markInvalid(new Map());
  fillLanguageFields();
  updatePreviews();
  renderChanges();
  updateFieldOrigins();
}

async function fetchView(
  vesselId: number,
): Promise<{ view: EditingView | null; status: number }> {
  const result = await client.GET("/api/admin/v1/vessels/{vessel_id}", {
    params: { path: { vessel_id: vesselId } },
    credentials: "include",
    cache: "no-store",
    referrerPolicy: "no-referrer",
  });
  if (!result.response.ok || !result.data) {
    return { view: null, status: result.response.status };
  }
  return { view: result.data as EditingView, status: result.response.status };
}

function statusMessage(status: number): string {
  if (status === 401)
    return "Érvényes szerkesztői munkamenet szükséges; jelentkezz be a szerkesztői felületen.";
  if (status === 403)
    return "A művelet nincs engedélyezve (pl. kötelező jelszócsere).";
  if (status === 404) return "A hajó nem található.";
  if (status === 409)
    return "A hajó adatait közben más szerkesztő módosította. Töltsd újra az oldalt, és próbáld újra.";
  if (status === 422)
    return "Érvénytelen mezőérték vagy már más hajóhoz tartozó azonosító.";
  if (status === 503) return "A szerkesztői felület jelenleg nem érhető el.";
  return "Próbáld újra később.";
}

async function openVessel(vesselId: number) {
  if (!Number.isSafeInteger(vesselId) || vesselId < 1) return;
  const requestId = ++viewRequestId;
  deleteButton.disabled = true;
  setMessage("A hajó betöltése…");
  const { view, status } = await fetchView(vesselId);
  if (requestId !== viewRequestId) return;
  if (!view) {
    // **A HIBA A LÁTHATÓ LISTÁNÁL JELENIK MEG** -> **a `#sheet-message`
    // a rejtett szerkesztőn belül van** -> **kattintásra nem látszana
    // semmi**.
    pickerStatus.classList.add("is-error");
    pickerStatus.textContent =
      status === 401
        ? "Érvényes szerkesztői munkamenet szükséges; jelentkezz be a szerkesztői felületen."
        : `A hajó nem tölthető be. ${statusMessage(status)}`;
    return;
  }
  pickerStatus.classList.remove("is-error");
  pickerStatus.textContent = "";
  activeLang = "hu";
  applyView(view);
  picker.hidden = true;
  editor.hidden = false;
  setMessage("");
  history.replaceState(null, "", `${pickerPath}?id=${view.id}`);
  window.scrollTo({ top: 0 });
}

async function fetchListItems(query: string): Promise<ListItem[]> {
  const items: ListItem[] = [];
  const seen = new Set<number>();
  // **Minden oldalt betolt** (a maximalis `per_page` 200) -> **a
  // szerkesztoi listaban az osszes hajo latszik** (a korabbi elso oldal
  // utan megallt, ezert a lista tobbi hajoja nem volt elerheto).
  const perPage = 200;
  for (let page = 1; ; page++) {
    const result = await client.GET("/api/v1/vessels", {
      params: {
        query: {
          area: "duna",
          lang: "hu",
          q: query || undefined,
          page,
          per_page: perPage,
        },
      },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (!result.response.ok || !result.data)
      throw new Error(`Vessel list request failed: ${result.response.status}`);
    const { data, meta } = result.data;
    if (
      !meta ||
      meta.page !== page ||
      typeof meta.has_more !== "boolean" ||
      !Array.isArray(data) ||
      (meta.has_more && data.length === 0)
    )
      throw new Error("Invalid vessel list response");
    for (const item of data as ListItem[]) {
      if (
        !item ||
        typeof item.id !== "number" ||
        typeof item.name !== "string" ||
        !Array.isArray(item.available_languages) ||
        typeof item.photo_count !== "number" ||
        !Number.isInteger(item.photo_count) ||
        item.photo_count < 0
      )
        throw new Error("Invalid vessel list item");
      if (seen.has(item.id)) continue;
      seen.add(item.id);
      items.push(item);
    }
    if (!meta.has_more) break;
    if (page >= 100) throw new Error("Too many vessel list pages");
  }
  return missingOnly ? items.filter((item) => item.photo_count === 0) : items;
}

async function loadList() {
  const query = searchInput.value.trim();
  pickerStatus.classList.remove("is-error");
  pickerStatus.textContent = missingOnly
    ? "A kép hiánylista betöltése…"
    : "A hajólista betöltése…";
  results.replaceChildren();
  try {
    const items = await fetchListItems(query);
    const rows = document.createDocumentFragment();
    for (const item of items) {
      const row = document.createElement("li");
      const link = document.createElement("a");
      link.href = `${pickerPath}?id=${item.id}`;
      const name = document.createElement("span");
      name.className = "sheet-result-name";
      name.textContent = item.name;
      const meta = document.createElement("span");
      meta.className = "sheet-result-meta";
      meta.textContent = [
        item.vessel_type_name,
        item.identifier,
        item.operator_name,
      ]
        .filter((part): part is string => Boolean(part))
        .join(" · ");
      link.append(name);
      if (meta.textContent) link.append(meta);
      if (item.photo_count === 0) {
        const missingLabel = document.createElement("span");
        missingLabel.className = "sheet-result-missing";
        missingLabel.textContent = "Nincs kép";
        link.append(missingLabel);
      }
      link.addEventListener("click", (event) => {
        event.preventDefault();
        void openVessel(item.id);
      });
      row.append(link);
      rows.append(row);
    }
    results.replaceChildren(rows);
    if (items.length) {
      pickerStatus.textContent = missingOnly
        ? `${items.length} hajónak nincs képe`
        : "";
    } else {
      pickerStatus.textContent = missingOnly
        ? "Minden hajónak van legalább egy képe."
        : "Nincs találat.";
    }
  } catch {
    pickerStatus.textContent = missingOnly
      ? "A kép hiánylistát nem sikerült betölteni. Próbáld újra később."
      : "A hajólistát nem sikerült betölteni. Próbáld újra később.";
  }
}

function onFormChange(event: Event) {
  const target = event.target;
  // **A SZOVEGES/NUMERIKUS MEZOK `change` ESEMENYE A FOKUSZ VESZTESE** ->
  // **az `input` mar kezelte** -> **a lista ujraepitese elvenne a kattintas
  // alol a `Vissza` gombot** -> **csak a select valtozasat kezeljuk**.
  if (
    event.type === "change" &&
    (target instanceof HTMLInputElement ||
      target instanceof HTMLTextAreaElement)
  ) {
    return;
  }
  if (target instanceof HTMLElement) {
    target.classList.remove("is-invalid");
    target.removeAttribute("aria-invalid");
    const key = target.closest<HTMLElement>(".sheet-field")?.dataset.fieldWrap;
    if (key) clearError(key);
    if (target.id === "sheet-name" && editing) {
      draft[activeLang].name = (target as HTMLInputElement).value;
    } else if (target.id === "sheet-description" && editing) {
      draft[activeLang].description = (target as HTMLTextAreaElement).value;
    }
  }
  updatePreviews();
  renderChanges();
}

function resetToSaved() {
  if (!editing) return;
  applyFieldValues(editing);
  for (const lang of LANGUAGES) {
    const saved = originalTranslations[lang];
    draft[lang] = {
      name: saved?.name ?? "",
      description: saved?.description ?? "",
    };
  }
  markInvalid(new Map());
  fillLanguageFields();
  updatePreviews();
  renderChanges();
}

async function save() {
  if (!editing || saving) return;
  const vesselId = editing.id;
  const changes = computeChanges();
  const { errors, messages } = validate(changes);
  markInvalid(messages);
  if (errors.length) {
    setMessage(errors.join(" "), "error");
    sheetBody
      .querySelector<HTMLElement>(
        ".sheet-field.is-invalid input, .sheet-field.is-invalid select, .sheet-field.is-invalid textarea",
      )
      ?.focus();
    return;
  }
  const hasFieldChanges = Object.keys(changes.fields).length > 0;
  if (!hasFieldChanges && changes.translations.length === 0) {
    setMessage("Nincs mentetlen változás.");
    return;
  }
  saving = true;
  saveButton.disabled = true;
  discardButton.disabled = true;
  setMessage("Mentés…");
  const expectedUpdatedAt = editing.updated_at;
  try {
    const session = await readEditorSession(client);
    if (editing?.id !== vesselId) return;
    if (!session) {
      setMessage(statusMessage(401), "error");
      return;
    }
    if (session.passwordChangeRequired) {
      setMessage(statusMessage(403), "error");
      return;
    }
    const csrf = { "X-CSRF-Token": session.csrfToken };
    let fieldsOk = true;
    let fieldsStatus = 0;
    if (hasFieldChanges) {
      const result = await client.PATCH("/api/admin/v1/vessels/{vessel_id}", {
        params: { path: { vessel_id: vesselId }, header: csrf },
        body: {
          ...changes.fields,
          expected_updated_at: expectedUpdatedAt,
        } as unknown as FieldUpdate,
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
      setMessage(
        `A mentés nem sikerült. ${statusMessage(fieldsStatus)}`,
        "error",
      );
      return;
    }
    const anySaved = hasFieldChanges || savedLangs.length > 0;
    if (anySaved) {
      const { view: fresh } = await fetchView(vesselId);
      if (editing?.id !== vesselId) return;
      if (fresh) {
        editing = fresh;
        originRows = fresh.origins ?? [];
        originalFields = fieldsFromView(fresh);
        applyFieldValues(fresh);
        renderPhoto(fresh);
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
        markInvalid(new Map());
        renderChanges();
        updateFieldOrigins();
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
        "error",
      );
    } else {
      setMessage("A mentés sikerült.");
    }
  } catch (error) {
    console.error("Vessel sheet save failed", error);
    if (editing?.id === vesselId) {
      setMessage("A mentés nem sikerült. Próbáld újra később.", "error");
    }
  } finally {
    saving = false;
    if (editing?.id === vesselId) renderChanges();
  }
}

for (const tab of langTabs) {
  tab.addEventListener("click", () => {
    const lang = tab.dataset.sheetLang;
    if (lang !== "hu" && lang !== "en" && lang !== "de") return;
    if (lang === activeLang) return;
    activeLang = lang;
    clearError("name");
    clearError("description");
    fillLanguageFields();
    renderChanges();
  });
}

searchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void loadList();
});

backButton.addEventListener("click", () => {
  if (editing && hasChanges()) {
    const confirmed = window.confirm(
      "Mentetlen változások vannak. Biztosan elveted őket és visszatérsz a listához?",
    );
    if (!confirmed) return;
  }
  viewRequestId++;
  editing = undefined;
  originRows = [];
  deleteButton.disabled = true;
  editor.hidden = true;
  picker.hidden = false;
  setMessage("");
  history.replaceState(null, "", pickerPath);
  void loadList();
});

async function deleteVessel() {
  if (!editing || saving || deleting) return;
  const vesselId = editing.id;
  const name =
    editing.translations.hu?.name ||
    editing.translations[activeLang]?.name ||
    editing.slug;
  if (
    !window.confirm(
      `Biztosan törlöd a(z) „${name}” hajót (#${vesselId})? ` +
        "A hajó minden adata, fordítása, azonosítója és képe véglegesen törlődik. " +
        "A művelet nem visszavonható.",
    )
  ) {
    return;
  }
  deleting = true;
  setMessage("Törlés…");
  renderChanges();
  try {
    const session = await readEditorSession(client);
    if (editing?.id !== vesselId) return;
    if (!session) {
      setMessage(statusMessage(401), "error");
      return;
    }
    if (session.passwordChangeRequired) {
      setMessage(statusMessage(403), "error");
      return;
    }
    const result = await client.DELETE("/api/admin/v1/vessels/{vessel_id}", {
      params: {
        path: { vessel_id: vesselId },
        header: { "X-CSRF-Token": session.csrfToken },
      },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (editing?.id !== vesselId) return;
    if (result.response.status === 204) {
      viewRequestId++;
      editing = undefined;
      originRows = [];
      editor.hidden = true;
      picker.hidden = false;
      history.replaceState(null, "", pickerPath);
      setMessage("");
      await loadList();
      if (!pickerStatus.textContent?.includes("nem sikerült")) {
        pickerStatus.classList.remove("is-error");
        pickerStatus.textContent = `A(z) „${name}” hajó törölve.`;
      }
      return;
    }
    setMessage(
      `A törlés nem sikerült. ${statusMessage(result.response.status)}`,
      "error",
    );
  } catch (error) {
    console.error("Vessel deletion failed", error);
    if (editing?.id === vesselId) {
      setMessage("A törlés nem sikerült. Próbáld újra később.", "error");
    }
  } finally {
    deleting = false;
    if (editing?.id === vesselId) renderChanges();
    else deleteButton.disabled = true;
  }
}

discardButton.addEventListener("click", () => {
  if (!editing || saving) return;
  resetToSaved();
  setMessage("Minden mentetlen változás elvetve.");
});

sheetBody.addEventListener("input", onFormChange);
sheetBody.addEventListener("change", onFormChange);
saveButton.addEventListener("click", () => void save());
deleteButton.addEventListener("click", () => void deleteVessel());

window.addEventListener("beforeunload", (event) => {
  if (!editing || !hasChanges()) return;
  event.preventDefault();
  event.returnValue = "";
});

void loadReferences();
const initialId = Number(new URLSearchParams(location.search).get("id"));
if (Number.isSafeInteger(initialId) && initialId > 0) {
  void openVessel(initialId);
} else {
  void loadList();
}
