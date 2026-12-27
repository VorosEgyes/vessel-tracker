import { createApiClient, type components } from "@vessel-tracker/api-client";
import { countryName } from "../lib/catalog";
import { readCsrfToken } from "../lib/editor-session";

type OperatorSummary = components["schemas"]["OperatorSummary"];
type OperatorDetail = components["schemas"]["OperatorDetail"];
type OperatorUpdate = components["schemas"]["OperatorUpdate"];
type Country = components["schemas"]["Country"];

function required<T extends HTMLElement>(selector: string): T {
  const element = document.querySelector<T>(selector);
  if (!element) throw new Error(`Missing element: ${selector}`);
  return element;
}

const root = required<HTMLElement>("#editor-operators");
const searchForm = required<HTMLFormElement>("#operator-search");
const searchInput = required<HTMLInputElement>("#operator-search-input");
const status = required<HTMLElement>("#operator-status");
const retry = required<HTMLButtonElement>("#operator-retry");
const count = required<HTMLElement>("#operator-count");
const list = required<HTMLUListElement>("#operator-list");
const pagination = required<HTMLElement>("#operator-pagination");
const previous = required<HTMLButtonElement>("#operator-previous");
const next = required<HTMLButtonElement>("#operator-next");
const pageLabel = required<HTMLElement>("#operator-page");
const editor = required<HTMLElement>("#operator-editor");
const editorId = required<HTMLElement>("#operator-editor-id");
const form = required<HTMLFormElement>("#operator-form");
const legalName = required<HTMLInputElement>("#operator-legal-name");
const country = required<HTMLSelectElement>("#operator-country");
const website = required<HTMLInputElement>("#operator-website");
const founded = required<HTMLInputElement>("#operator-founded");
const translations = required<HTMLElement>("#operator-translations");
const save = required<HTMLButtonElement>("#operator-save");
const cancel = required<HTMLButtonElement>("#operator-cancel");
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

let page = 1;
let query = "";
let requestId = 0;
let activeRequest: AbortController | undefined;
let detailRequestId = 0;
let current: OperatorDetail | undefined;
let countries: Country[] = [];
let saving = false;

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

function fillCountryOptions(selected: string) {
  const fragment = document.createDocumentFragment();
  const known = new Set<string>();
  for (const item of countries) {
    if (known.has(item.code)) continue;
    known.add(item.code);
    const option = document.createElement("option");
    option.value = item.code;
    option.textContent = `${item.name_local} (${item.code})`;
    fragment.append(option);
  }
  if (!known.has(selected)) {
    const option = document.createElement("option");
    option.value = selected;
    option.textContent = `${countryName(selected, "hu")} (${selected})`;
    fragment.prepend(option);
  }
  country.replaceChildren(fragment);
  country.value = selected;
}

function renderTranslations(detail: OperatorDetail) {
  const items = [...detail.translations].sort(
    (left, right) => languageRank(left.lang) - languageRank(right.lang),
  );
  const fragment = document.createDocumentFragment();
  for (const item of items) {
    const fieldset = document.createElement("fieldset");
    fieldset.className = "operator-language";
    fieldset.dataset.operatorLang = item.lang;
    const legend = document.createElement("legend");
    legend.textContent = `${LANGUAGE_LABELS[item.lang] ?? item.lang} (${item.lang})`;
    const nameLabel = document.createElement("label");
    nameLabel.htmlFor = `operator-display-name-${item.lang}`;
    nameLabel.textContent = "Megjelenített név";
    const nameInput = document.createElement("input");
    nameInput.id = nameLabel.htmlFor;
    nameInput.type = "text";
    nameInput.maxLength = 300;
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
    fieldset.append(
      legend,
      nameLabel,
      nameInput,
      descriptionLabel,
      descriptionInput,
    );
    fragment.append(fieldset);
  }
  translations.replaceChildren(fragment);
}

function renderDetail(detail: OperatorDetail) {
  current = detail;
  editor.hidden = false;
  editorId.textContent = `#${detail.id}`;
  legalName.value = detail.legal_name;
  fillCountryOptions(detail.country_code);
  website.value = detail.website ?? "";
  founded.value =
    detail.founded === null || detail.founded === undefined
      ? ""
      : String(detail.founded);
  renderTranslations(detail);
}

async function openOperator(id: number, successMessage = ""): Promise<void> {
  const request = ++detailRequestId;
  editorMessage.textContent = "Az üzemeltető betöltése…";
  try {
    const result = await client.GET("/api/admin/v1/operators/{operator_id}", {
      params: { path: { operator_id: id } },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (request !== detailRequestId) return;
    if (!result.response.ok || !result.data) {
      const code = result.response.status;
      editorMessage.textContent =
        code === 401
          ? SESSION_MESSAGE
          : code === 404
            ? "Az üzemeltető nem található."
            : "Az üzemeltető nem tölthető be. Próbáld újra később.";
      return;
    }
    renderDetail(result.data as OperatorDetail);
    editorMessage.textContent = successMessage;
  } catch {
    if (request !== detailRequestId) return;
    editorMessage.textContent =
      "Az üzemeltető nem tölthető be. Próbáld újra később.";
  }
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
    button.dataset.operatorId = String(item.id);
    const secondary =
      item.display_name && item.display_name !== item.legal_name
        ? ` · ${item.display_name}`
        : "";
    button.textContent = `${item.legal_name}${secondary} · ${item.country_code}`;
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

function translationPayload() {
  return [
    ...translations.querySelectorAll<HTMLElement>("[data-operator-lang]"),
  ].map((fieldset) => {
    const nameField = fieldset.querySelector<HTMLInputElement>(
      '[data-operator-field="display_name"]',
    );
    const descriptionField = fieldset.querySelector<HTMLTextAreaElement>(
      '[data-operator-field="description"]',
    );
    const nameValue = nameField?.value.trim() ?? "";
    const descriptionValue = descriptionField?.value.trim() ?? "";
    return {
      lang: fieldset.dataset.operatorLang ?? "",
      display_name: nameValue === "" ? null : nameValue,
      description: descriptionValue === "" ? null : descriptionValue,
    };
  });
}

searchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  query = searchInput.value.trim();
  page = 1;
  void loadList();
});

retry.addEventListener("click", () => {
  void loadList();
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
  if (Number.isSafeInteger(id) && id > 0) void openOperator(id);
});

cancel.addEventListener("click", () => {
  if (current) void openOperator(current.id);
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!current || saving) return;
  const operatorId = current.id;
  const nameValue = legalName.value.trim();
  if (!nameValue) {
    editorMessage.textContent = "A jogi név kötelező.";
    return;
  }
  const foundedRaw = founded.value.trim();
  const foundedValue = foundedRaw === "" ? null : Number(foundedRaw);
  if (foundedValue !== null && !Number.isInteger(foundedValue)) {
    editorMessage.textContent = "Az alapítás éve egész szám legyen.";
    return;
  }
  const payload: OperatorUpdate = {
    legal_name: nameValue,
    country_code: country.value,
    website: website.value.trim() || null,
    founded: foundedValue,
    translations: translationPayload(),
  };
  saving = true;
  save.disabled = true;
  editorMessage.textContent = "Mentés…";
  try {
    const csrf = await readCsrfToken(client);
    if (!csrf.token) {
      editorMessage.textContent =
        csrf.status === 401
          ? SESSION_MESSAGE
          : "A biztonsági token nem érhető el. Próbáld újra.";
      return;
    }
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
    editorMessage.textContent =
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
                : "A mentés nem sikerült. Próbáld újra.";
  } catch {
    editorMessage.textContent = "A mentés nem sikerült. Próbáld újra.";
  } finally {
    saving = false;
    save.disabled = false;
  }
});

async function init() {
  await loadCountries();
  await loadList();
}

void init();
