import { createApiClient, type components } from "@vessel-tracker/api-client";
import { countryFlag, countryName } from "../lib/catalog";
import { readCsrfToken } from "../lib/editor-session";
import { sortOptionEntries, type OptionEntry } from "../lib/option-order";

type OperatorSummary = components["schemas"]["OperatorSummary"];
type OperatorDetail = components["schemas"]["OperatorDetail"];
type OperatorUpdate = components["schemas"]["OperatorUpdate"];
type Country = components["schemas"]["Country"];
type MessageTone = "" | "success" | "error";
type TranslationForm = {
  lang: string;
  display_name: string;
  description: string;
};
type FormState = {
  legal_name: string;
  country_code: string;
  website: string;
  founded: string;
  translations: TranslationForm[];
};
type ValidationProblem = {
  message: string;
  field: HTMLElement;
  lang?: string;
};

function required<T extends HTMLElement>(selector: string): T {
  const element = document.querySelector<T>(selector);
  if (!element) throw new Error(`Missing element: ${selector}`);
  return element;
}

const root = required<HTMLElement>("#editor-operators");
const searchForm = required<HTMLFormElement>("#operator-search");
const searchInput = required<HTMLInputElement>("#operator-search-input");
const searchClear = required<HTMLButtonElement>("#operator-search-clear");
const newButton = required<HTMLButtonElement>("#operator-new");
const status = required<HTMLElement>("#operator-status");
const retry = required<HTMLButtonElement>("#operator-retry");
const count = required<HTMLElement>("#operator-count");
const list = required<HTMLUListElement>("#operator-list");
const pagination = required<HTMLElement>("#operator-pagination");
const previous = required<HTMLButtonElement>("#operator-previous");
const next = required<HTMLButtonElement>("#operator-next");
const pageLabel = required<HTMLElement>("#operator-page");
const editorPanel = required<HTMLElement>("#operator-editor");
const editorId = required<HTMLElement>("#operator-editor-id");
const editorMode = required<HTMLElement>("#operator-editor-mode");
const editorName = required<HTMLElement>("#operator-editor-name");
const dirtyBadge = required<HTMLElement>("#operator-dirty");
const form = required<HTMLFormElement>("#operator-form");
const legalName = required<HTMLInputElement>("#operator-legal-name");
const country = required<HTMLSelectElement>("#operator-country");
const website = required<HTMLInputElement>("#operator-website");
const founded = required<HTMLInputElement>("#operator-founded");
const translationTabs = required<HTMLElement>("#operator-translation-tabs");
const translations = required<HTMLElement>("#operator-translations");
const save = required<HTMLButtonElement>("#operator-save");
const cancel = required<HTMLButtonElement>("#operator-cancel");
const deleteButton = required<HTMLButtonElement>("#operator-delete");
const editorMessage = required<HTMLElement>("#operator-editor-message");

const client = createApiClient({
  baseUrl: root.dataset.apiBase || location.origin,
});
const PER_PAGE = 50;
const SESSION_MESSAGE =
  "Érvényes szerkesztői munkamenet szükséges; jelentkezz be a szerkesztői felületen.";
const LANGUAGE_LABELS: Record<string, string> = {
  hu: "Magyar",
  en: "Angol",
  de: "Német",
};
const LANGUAGE_ORDER = ["hu", "en", "de"];
const CONTROL = /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/;
const LINE_BREAK = /[\n\r\t]/;

let page = 1;
let query = "";
let requestId = 0;
let activeRequest: AbortController | undefined;
let detailRequestId = 0;
let current: OperatorDetail | undefined;
let originalState: FormState | undefined;
let activeLang = "hu";
let countries: Country[] = [];
let saving = false;
let deleting = false;
let detailLoading = false;
let creating = false;
let dirty = false;

function setMessage(text: string, tone: MessageTone = "") {
  editorMessage.textContent = text;
  editorMessage.classList.toggle("is-error", tone === "error");
  editorMessage.classList.toggle("is-success", tone === "success");
}

function showListError(code: number) {
  status.textContent =
    code === 401
      ? SESSION_MESSAGE
      : code === 503
        ? "Az üzemeltetők nem érhetők el. Próbáld újra később."
        : "Az üzemeltetők nem tölthetők be. Próbáld újra később.";
  retry.hidden = false;
}

function languageRank(lang: string): number {
  const index = LANGUAGE_ORDER.indexOf(lang);
  return index === -1 ? LANGUAGE_ORDER.length : index;
}

function countryLabel(code: string, fallback?: string): string {
  const localized = countryName(code, "hu");
  if (localized && localized !== code) return `${localized} (${code})`;
  if (fallback) return `${fallback} (${code})`;
  return code;
}

function fillCountryOptions(selected: string) {
  const seen = new Set<string>();
  const entries: OptionEntry[] = [];
  for (const item of countries) {
    if (seen.has(item.code)) continue;
    seen.add(item.code);
    entries.push([item.code, countryLabel(item.code, item.name_local)]);
  }
  if (selected && !seen.has(selected)) {
    entries.push([selected, countryLabel(selected)]);
  }
  // **ABC-SORREND** -> **a megjelenített címke szerint** (a közös
  // rendező a katalógus legördülőivel azonos szabályt ad).
  const fragment = document.createDocumentFragment();
  for (const [code, label] of sortOptionEntries(entries)) {
    const option = document.createElement("option");
    option.value = code;
    option.textContent = label;
    fragment.append(option);
  }
  country.replaceChildren(fragment);
  country.value = selected;
}

function readFormState(): FormState {
  return {
    legal_name: legalName.value.trim(),
    country_code: country.value,
    website: website.value.trim(),
    founded: founded.value.trim(),
    translations: [
      ...translations.querySelectorAll<HTMLElement>("[data-operator-lang]"),
    ].map((fieldset) => ({
      lang: fieldset.dataset.operatorLang ?? "",
      display_name:
        fieldset
          .querySelector<HTMLInputElement>(
            '[data-operator-field="display_name"]',
          )
          ?.value.trim() ?? "",
      description:
        fieldset
          .querySelector<HTMLTextAreaElement>(
            '[data-operator-field="description"]',
          )
          ?.value.trim() ?? "",
    })),
  };
}

function updateDescriptionCounter(textarea: HTMLTextAreaElement) {
  const fieldset = textarea.closest<HTMLElement>("[data-operator-lang]");
  const counter = fieldset?.querySelector<HTMLElement>(
    "[data-operator-description-count]",
  );
  if (counter) counter.textContent = String(textarea.value.length);
}

function updateTabIndicators() {
  if (!originalState) return;
  const state = readFormState();
  const originalByLang = new Map(
    originalState.translations.map((item) => [item.lang, item]),
  );
  for (const tab of translationTabs.querySelectorAll<HTMLButtonElement>(
    "[data-operator-lang-tab]",
  )) {
    const lang = tab.dataset.operatorLangTab ?? "";
    const currentItem = state.translations.find((item) => item.lang === lang);
    const originalItem = originalByLang.get(lang);
    const changed =
      JSON.stringify(currentItem ?? null) !==
      JSON.stringify(originalItem ?? null);
    const empty =
      !currentItem || (!currentItem.display_name && !currentItem.description);
    tab.classList.toggle("is-dirty", changed);
    tab.classList.toggle("is-empty", empty);
  }
}

function updateDirtyState() {
  dirty =
    originalState !== undefined &&
    JSON.stringify(readFormState()) !== JSON.stringify(originalState);
  dirtyBadge.hidden = !dirty;
  save.disabled = saving || deleting || detailLoading || (!dirty && !creating);
  cancel.disabled =
    saving || deleting || detailLoading || (!dirty && !creating);
  deleteButton.disabled = saving || deleting || detailLoading || !current;
  updateTabIndicators();
}

function applyActiveLanguage() {
  for (const tab of translationTabs.querySelectorAll<HTMLButtonElement>(
    "[data-operator-lang-tab]",
  )) {
    tab.setAttribute(
      "aria-pressed",
      tab.dataset.operatorLangTab === activeLang ? "true" : "false",
    );
  }
  for (const panel of translations.querySelectorAll<HTMLElement>(
    "[data-operator-lang]",
  )) {
    panel.hidden = panel.dataset.operatorLang !== activeLang;
  }
}

function renderTranslations(items: OperatorDetail["translations"]) {
  const ordered = [...items].sort(
    (left, right) => languageRank(left.lang) - languageRank(right.lang),
  );
  activeLang = ordered.some((item) => item.lang === "hu")
    ? "hu"
    : (ordered[0]?.lang ?? "");
  const tabs = document.createDocumentFragment();
  const panels = document.createDocumentFragment();
  for (const item of ordered) {
    const label = LANGUAGE_LABELS[item.lang] ?? item.lang;
    const tab = document.createElement("button");
    tab.type = "button";
    tab.className = "operator-lang-tab";
    tab.dataset.operatorLangTab = item.lang;
    tab.textContent = label;
    tab.setAttribute("aria-pressed", "false");
    tab.addEventListener("click", () => {
      activeLang = item.lang;
      applyActiveLanguage();
    });
    tabs.append(tab);

    const fieldset = document.createElement("fieldset");
    fieldset.className = "operator-language";
    fieldset.dataset.operatorLang = item.lang;
    const legend = document.createElement("legend");
    legend.textContent = `${label} megnevezés és leírás`;
    const nameLabel = document.createElement("label");
    nameLabel.htmlFor = `operator-display-name-${item.lang}`;
    nameLabel.textContent = "Megjelenített név";
    const nameInput = document.createElement("input");
    nameInput.id = nameLabel.htmlFor;
    nameInput.type = "text";
    nameInput.maxLength = 300;
    nameInput.autocomplete = "off";
    nameInput.placeholder = "Ha eltér a jogi névtől";
    nameInput.value = item.display_name ?? "";
    nameInput.dataset.operatorField = "display_name";
    const descriptionLabel = document.createElement("label");
    descriptionLabel.htmlFor = `operator-description-${item.lang}`;
    descriptionLabel.textContent = "Leírás";
    const descriptionInput = document.createElement("textarea");
    descriptionInput.id = descriptionLabel.htmlFor;
    descriptionInput.rows = 3;
    descriptionInput.maxLength = 4000;
    descriptionInput.value = item.description ?? "";
    descriptionInput.dataset.operatorField = "description";
    const counter = document.createElement("p");
    counter.className = "operator-counter";
    const counterValue = document.createElement("span");
    counterValue.dataset.operatorDescriptionCount = "";
    counterValue.textContent = String(descriptionInput.value.length);
    counter.append(counterValue, document.createTextNode(" / 4000 karakter"));
    fieldset.append(
      legend,
      nameLabel,
      nameInput,
      descriptionLabel,
      descriptionInput,
      counter,
    );
    panels.append(fieldset);
  }
  translationTabs.replaceChildren(tabs);
  translations.replaceChildren(panels);
  applyActiveLanguage();
}

function clearInvalid() {
  for (const element of form.querySelectorAll<HTMLElement>(
    '[aria-invalid="true"]',
  )) {
    element.removeAttribute("aria-invalid");
  }
}

function markSelected(id: number) {
  for (const button of list.querySelectorAll<HTMLButtonElement>(
    "button[data-operator-id]",
  )) {
    const selected = Number(button.dataset.operatorId) === id;
    button.classList.toggle("is-selected", selected);
    if (selected) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  }
}

function renderDetail(detail: OperatorDetail, successMessage = "") {
  detailLoading = false;
  creating = false;
  current = detail;
  editorPanel.hidden = false;
  form.hidden = false;
  editorMode.textContent = "Szerkesztés";
  editorId.textContent = `#${detail.id}`;
  editorName.textContent = detail.legal_name;
  legalName.value = detail.legal_name;
  fillCountryOptions(detail.country_code);
  website.value = detail.website ?? "";
  founded.value =
    detail.founded === null || detail.founded === undefined
      ? ""
      : String(detail.founded);
  renderTranslations(detail.translations);
  originalState = readFormState();
  clearInvalid();
  setMessage(successMessage, successMessage ? "success" : "");
  markSelected(detail.id);
  updateDirtyState();
}

async function openOperator(id: number, successMessage = ""): Promise<void> {
  const request = ++detailRequestId;
  detailLoading = true;
  deleting = false;
  creating = false;
  editorMode.textContent = "Szerkesztés";
  if (!current) {
    editorPanel.hidden = false;
    form.hidden = true;
    editorId.textContent = "";
    editorName.textContent = "Üzemeltető";
  }
  setMessage("Az üzemeltető betöltése…");
  updateDirtyState();
  if (window.matchMedia("(max-width: 960px)").matches) {
    editorPanel.scrollIntoView({ block: "start" });
  }
  try {
    const result = await client.GET("/api/admin/v1/operators/{operator_id}", {
      params: { path: { operator_id: id } },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (request !== detailRequestId) return;
    if (!result.response.ok || !result.data) {
      detailLoading = false;
      const code = result.response.status;
      setMessage(
        code === 401
          ? SESSION_MESSAGE
          : code === 404
            ? "Az üzemeltető nem található."
            : "Az üzemeltető nem tölthető be. Próbáld újra később.",
        "error",
      );
      updateDirtyState();
      return;
    }
    renderDetail(result.data as OperatorDetail, successMessage);
  } catch {
    if (request !== detailRequestId) return;
    detailLoading = false;
    setMessage("Az üzemeltető nem tölthető be. Próbáld újra később.", "error");
    updateDirtyState();
  }
}

function startCreate(): void {
  detailRequestId += 1;
  detailLoading = false;
  deleting = false;
  creating = true;
  current = undefined;
  editorPanel.hidden = false;
  form.hidden = false;
  editorMode.textContent = "Létrehozás";
  editorId.textContent = "";
  editorName.textContent = "Új üzemeltető";
  legalName.value = "";
  fillCountryOptions("HU");
  website.value = "";
  founded.value = "";
  renderTranslations(
    LANGUAGE_ORDER.map((lang) => ({
      lang,
      display_name: null,
      description: null,
    })),
  );
  originalState = readFormState();
  clearInvalid();
  setMessage("");
  markSelected(0);
  updateDirtyState();
  if (window.matchMedia("(max-width: 960px)").matches) {
    editorPanel.scrollIntoView({ block: "start" });
  }
  legalName.focus();
}

function applyFormState(state: FormState) {
  legalName.value = state.legal_name;
  country.value = state.country_code;
  if (country.value !== state.country_code)
    fillCountryOptions(state.country_code);
  website.value = state.website;
  founded.value = state.founded;
  for (const translation of state.translations) {
    const fieldset = translations.querySelector<HTMLElement>(
      `[data-operator-lang="${translation.lang}"]`,
    );
    if (!fieldset) continue;
    const nameField = fieldset.querySelector<HTMLInputElement>(
      '[data-operator-field="display_name"]',
    );
    const descriptionField = fieldset.querySelector<HTMLTextAreaElement>(
      '[data-operator-field="description"]',
    );
    if (nameField) nameField.value = translation.display_name;
    if (descriptionField) {
      descriptionField.value = translation.description;
      updateDescriptionCounter(descriptionField);
    }
  }
}

function validate(state: FormState): ValidationProblem | null {
  if (!state.legal_name) {
    return { message: "A jogi név kötelező.", field: legalName };
  }
  if (state.legal_name.length > 300) {
    return {
      message: "A jogi név legfeljebb 300 karakter lehet.",
      field: legalName,
    };
  }
  if (LINE_BREAK.test(state.legal_name) || CONTROL.test(state.legal_name)) {
    return {
      message: "A jogi név nem tartalmazhat sortörést vagy vezérlőkaraktert.",
      field: legalName,
    };
  }
  if (!/^[A-Z]{2}$/.test(state.country_code)) {
    return { message: "Válassz országot.", field: country };
  }
  if (state.website) {
    if (state.website.length > 500) {
      return {
        message: "A weboldal cím legfeljebb 500 karakter lehet.",
        field: website,
      };
    }
    if (/\s/.test(state.website) || CONTROL.test(state.website)) {
      return {
        message: "A weboldal cím nem tartalmazhat szóközt.",
        field: website,
      };
    }
    let parsed: URL | undefined;
    try {
      parsed = new URL(state.website);
    } catch {
      parsed = undefined;
    }
    if (
      !parsed ||
      (parsed.protocol !== "http:" && parsed.protocol !== "https:") ||
      !parsed.hostname ||
      parsed.username ||
      parsed.password
    ) {
      return {
        message:
          "A weboldal címnek http:// vagy https:// kezdettel kell kezdődnie, bejelentkezési adat nélkül.",
        field: website,
      };
    }
  }
  if (state.founded) {
    if (!/^\d+$/.test(state.founded)) {
      return {
        message: "Az alapítás éve egész szám legyen.",
        field: founded,
      };
    }
    const year = Number(state.founded);
    if (!Number.isInteger(year) || year < 1000 || year > 2100) {
      return {
        message: "Az alapítás éve 1000 és 2100 között legyen.",
        field: founded,
      };
    }
  }
  for (const translation of state.translations) {
    const fieldset = translations.querySelector<HTMLElement>(
      `[data-operator-lang="${translation.lang}"]`,
    );
    const nameField =
      fieldset?.querySelector<HTMLInputElement>(
        '[data-operator-field="display_name"]',
      ) ?? null;
    const descriptionField =
      fieldset?.querySelector<HTMLTextAreaElement>(
        '[data-operator-field="description"]',
      ) ?? null;
    const label = LANGUAGE_LABELS[translation.lang] ?? translation.lang;
    if (translation.display_name.length > 300) {
      return {
        message: `A(z) ${label} megjelenített név legfeljebb 300 karakter lehet.`,
        field: nameField ?? legalName,
        lang: translation.lang,
      };
    }
    if (
      LINE_BREAK.test(translation.display_name) ||
      CONTROL.test(translation.display_name)
    ) {
      return {
        message: `A(z) ${label} megjelenített név nem tartalmazhat sortörést.`,
        field: nameField ?? legalName,
        lang: translation.lang,
      };
    }
    if (translation.description.length > 4000) {
      return {
        message: `A(z) ${label} leírás legfeljebb 4000 karakter lehet.`,
        field: descriptionField ?? legalName,
        lang: translation.lang,
      };
    }
    if (CONTROL.test(translation.description)) {
      return {
        message: `A(z) ${label} leírás érvénytelen vezérlőkaraktert tartalmaz.`,
        field: descriptionField ?? legalName,
        lang: translation.lang,
      };
    }
  }
  return null;
}

function buildPayload(state: FormState): OperatorUpdate {
  const foundedValue = state.founded ? Number(state.founded) : null;
  return {
    legal_name: state.legal_name,
    country_code: state.country_code,
    website: state.website || null,
    founded:
      foundedValue !== null && Number.isInteger(foundedValue)
        ? foundedValue
        : null,
    translations: state.translations.map((translation) => ({
      lang: translation.lang,
      display_name: translation.display_name || null,
      description: translation.description || null,
    })),
  };
}

function renderList(
  data: OperatorSummary[],
  meta: components["schemas"]["PageMeta"],
) {
  const fragment = document.createDocumentFragment();
  for (const item of data) {
    const row = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "operator-item";
    button.dataset.operatorId = String(item.id);
    if (current?.id === item.id) {
      button.classList.add("is-selected");
      button.setAttribute("aria-current", "true");
    }
    const name = document.createElement("span");
    name.className = "operator-item__name";
    name.textContent = item.legal_name;
    const metaRow = document.createElement("span");
    metaRow.className = "operator-item__meta";
    const flag = document.createElement("span");
    flag.className = "operator-flag";
    flag.setAttribute("aria-hidden", "true");
    flag.textContent = countryFlag(item.country_code);
    const countryText = document.createElement("span");
    countryText.textContent = countryLabel(item.country_code);
    metaRow.append(flag, countryText);
    if (item.display_name && item.display_name !== item.legal_name) {
      const alias = document.createElement("span");
      alias.className = "operator-item__alias";
      alias.textContent = item.display_name;
      metaRow.append(alias);
    }
    button.append(name, metaRow);
    row.append(button);
    fragment.append(row);
  }
  list.replaceChildren(fragment);
  const total = typeof meta.total === "number" ? meta.total : null;
  count.textContent = total === null ? "" : `Összesen: ${total} üzemeltető`;
  const totalPages =
    total === null
      ? Math.max(page, 1)
      : Math.max(1, Math.ceil(total / PER_PAGE));
  pageLabel.textContent = `${page} / ${totalPages}`;
  pagination.hidden =
    total === null ? !meta.has_more && page === 1 : total <= PER_PAGE;
  previous.disabled = page <= 1;
  next.disabled = !meta.has_more;
  status.textContent =
    data.length === 0 ? "Nincs a keresésnek megfelelő üzemeltető." : "";
}

async function loadList(): Promise<void> {
  const id = ++requestId;
  activeRequest?.abort();
  const controller = new AbortController();
  activeRequest = controller;
  status.textContent = "Az üzemeltetők betöltése…";
  retry.hidden = true;
  try {
    const result = await client.GET("/api/admin/v1/operators", {
      params: {
        query: {
          page,
          per_page: PER_PAGE,
          ...(query ? { q: query } : {}),
        },
      },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
      signal: controller.signal,
    });
    if (id !== requestId) return;
    if (!result.response.ok || !result.data) {
      showListError(result.response.status);
      return;
    }
    const { data, meta } = result.data;
    if (!meta || !Array.isArray(data)) {
      showListError(0);
      return;
    }
    renderList(data as OperatorSummary[], meta);
  } catch {
    if (id !== requestId) return;
    showListError(0);
  }
}

async function loadCountries(): Promise<void> {
  try {
    const result = await client.GET("/api/v1/countries", {
      params: { query: { page: 1, per_page: 200 } },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (result.response.ok && result.data) countries = result.data.data;
  } catch {
    // Az üres lista is érvényes; a jelenlegi országkód akkor is bekerül a választóba.
  }
}

function updateSearchClear() {
  searchClear.hidden = searchInput.value.trim() === "" && query === "";
}

searchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  query = searchInput.value.trim();
  page = 1;
  updateSearchClear();
  void loadList();
});

searchInput.addEventListener("input", updateSearchClear);

searchClear.addEventListener("click", () => {
  searchInput.value = "";
  query = "";
  page = 1;
  updateSearchClear();
  void loadList();
});

retry.addEventListener("click", () => {
  void loadList();
});

newButton.addEventListener("click", () => {
  if (saving || deleting || detailLoading) return;
  if (
    dirty &&
    !window.confirm(
      "Mentetlen módosítások vannak. Ha új üzemeltetőt kezdesz el, ezek elvesznek. Folytatod?",
    )
  ) {
    return;
  }
  startCreate();
});

previous.addEventListener("click", () => {
  if (page <= 1) return;
  page -= 1;
  void loadList();
});

next.addEventListener("click", () => {
  page += 1;
  void loadList();
});

list.addEventListener("click", (event) => {
  const target =
    event.target instanceof Element
      ? event.target.closest<HTMLButtonElement>("button[data-operator-id]")
      : null;
  if (!target) return;
  const id = Number(target.dataset.operatorId);
  if (!Number.isSafeInteger(id) || id <= 0) return;
  if (current?.id === id) {
    editorPanel.scrollIntoView({ block: "start" });
    return;
  }
  if (
    dirty &&
    !window.confirm(
      "Mentetlen módosítások vannak. Ha másik üzemeltetőt nyitsz meg, ezek elvesznek. Folytatod?",
    )
  ) {
    return;
  }
  void openOperator(id);
});

function handleFormInput(event: Event) {
  const target = event.target;
  if (target instanceof HTMLElement && target.hasAttribute("aria-invalid")) {
    target.removeAttribute("aria-invalid");
  }
  if (target instanceof HTMLTextAreaElement) {
    updateDescriptionCounter(target);
  }
  if (target === legalName) {
    editorName.textContent =
      legalName.value.trim() || (creating ? "Új üzemeltető" : "Üzemeltető");
  }
  updateDirtyState();
}

form.addEventListener("input", handleFormInput);
form.addEventListener("change", handleFormInput);

cancel.addEventListener("click", () => {
  if (saving || deleting || detailLoading) return;
  if (creating) {
    creating = false;
    current = undefined;
    originalState = undefined;
    dirty = false;
    dirtyBadge.hidden = true;
    editorPanel.hidden = true;
    editorMode.textContent = "Szerkesztés";
    editorId.textContent = "";
    editorName.textContent = "Üzemeltető";
    form.reset();
    setMessage("");
    updateDirtyState();
    return;
  }
  if (!originalState || !current) return;
  applyFormState(originalState);
  clearInvalid();
  setMessage("");
  editorName.textContent = current.legal_name;
  updateDirtyState();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if ((!current && !creating) || saving || detailLoading) return;
  clearInvalid();
  const state = readFormState();
  const problem = validate(state);
  if (problem) {
    setMessage(problem.message, "error");
    problem.field.setAttribute("aria-invalid", "true");
    if (problem.lang && problem.lang !== activeLang) {
      activeLang = problem.lang;
      applyActiveLanguage();
    }
    problem.field.focus();
    return;
  }
  const payload = buildPayload(state);
  const creatingNow = creating;
  saving = true;
  setMessage(creatingNow ? "Létrehozás…" : "Mentés…");
  updateDirtyState();
  try {
    const csrf = await readCsrfToken(client);
    if (!csrf.token) {
      setMessage(
        csrf.status === 401
          ? SESSION_MESSAGE
          : "A biztonsági token nem érhető el. Próbáld újra.",
        "error",
      );
      return;
    }
    if (creatingNow) {
      const created = await client.POST("/api/admin/v1/operators", {
        body: payload,
        headers: { "X-CSRF-Token": csrf.token },
        credentials: "include",
        cache: "no-store",
        referrerPolicy: "no-referrer",
      });
      if (created.response.status === 201 && created.data) {
        creating = false;
        await Promise.all([
          openOperator(created.data.id, "Az üzemeltető létrehozva."),
          loadList(),
        ]);
        return;
      }
      const code = created.response.status;
      setMessage(
        code === 401
          ? SESSION_MESSAGE
          : code === 403
            ? "A létrehozás nem engedélyezett (hiányzó vagy lejárt biztonsági token)."
            : code === 422
              ? "A megadott adatok érvénytelenek. Ellenőrizd a mezőket."
              : code === 503
                ? "A szerkesztői felület jelenleg nem elérhető."
                : "A létrehozás nem sikerült. Próbáld újra.",
        "error",
      );
      return;
    }
    if (!current) return;
    const operatorId = current.id;
    const result = await client.PATCH("/api/admin/v1/operators/{operator_id}", {
      params: { path: { operator_id: operatorId } },
      body: payload,
      headers: { "X-CSRF-Token": csrf.token },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (result.response.status === 204) {
      await Promise.all([
        openOperator(operatorId, "A módosítás mentve."),
        loadList(),
      ]);
      return;
    }
    const code = result.response.status;
    setMessage(
      code === 401
        ? SESSION_MESSAGE
        : code === 403
          ? "A mentés nem engedélyezett (hiányzó vagy lejárt biztonsági token)."
          : code === 404
            ? "Az üzemeltető nem található."
            : code === 422
              ? "A megadott adatok érvénytelenek. Ellenőrizd a mezőket."
              : code === 503
                ? "A szerkesztői felület jelenleg nem elérhető."
                : "A mentés nem sikerült. Próbáld újra.",
      "error",
    );
  } catch {
    setMessage(
      creatingNow
        ? "A létrehozás nem sikerült. Próbáld újra."
        : "A mentés nem sikerült. Próbáld újra.",
      "error",
    );
  } finally {
    saving = false;
    updateDirtyState();
  }
});

deleteButton.addEventListener("click", async () => {
  if (!current || saving || deleting || detailLoading) return;
  const operatorId = current.id;
  const name = current.legal_name;
  if (
    !window.confirm(
      `Biztosan törlöd a következő üzemeltetőt: „${name}” (#${operatorId})? ` +
        "A hozzá tartozó hajók megmaradnak, csak az üzemeltető kapcsolat törlődik.",
    )
  ) {
    return;
  }
  deleting = true;
  setMessage("Törlés…");
  updateDirtyState();
  try {
    const csrf = await readCsrfToken(client);
    if (!csrf.token) {
      setMessage(
        csrf.status === 401
          ? SESSION_MESSAGE
          : "A biztonsági token nem érhető el. Próbáld újra.",
        "error",
      );
      return;
    }
    const result = await client.DELETE(
      "/api/admin/v1/operators/{operator_id}",
      {
        params: { path: { operator_id: operatorId } },
        headers: { "X-CSRF-Token": csrf.token },
        credentials: "include",
        cache: "no-store",
        referrerPolicy: "no-referrer",
      },
    );
    if (result.response.status === 204) {
      current = undefined;
      originalState = undefined;
      editorPanel.hidden = true;
      editorId.textContent = "";
      editorName.textContent = "Üzemeltető";
      dirty = false;
      dirtyBadge.hidden = true;
      form.reset();
      await loadList();
      if (retry.hidden) {
        status.textContent = `A(z) „${name}” üzemeltető törölve.`;
      }
      return;
    }
    const code = result.response.status;
    setMessage(
      code === 401
        ? SESSION_MESSAGE
        : code === 403
          ? "A törlés nem engedélyezett (hiányzó vagy lejárt biztonsági token)."
          : code === 404
            ? "Az üzemeltető nem található."
            : code === 503
              ? "A szerkesztői felület jelenleg nem elérhető."
              : "A törlés nem sikerült. Próbáld újra.",
      "error",
    );
  } catch {
    setMessage("A törlés nem sikerült. Próbáld újra.", "error");
  } finally {
    deleting = false;
    updateDirtyState();
  }
});

window.addEventListener("beforeunload", (event) => {
  if (!dirty) return;
  event.preventDefault();
  event.returnValue = "";
});

async function init() {
  updateSearchClear();
  await loadCountries();
  await loadList();
}

void init();
