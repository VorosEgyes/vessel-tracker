import { createApiClient, type components } from "@vessel-tracker/api-client";

type Gap = components["schemas"]["TranslationGap"];
const root = document.querySelector<HTMLElement>("#editor-translations");
const status = document.querySelector<HTMLElement>("#translation-status");
const list = document.querySelector<HTMLUListElement>("#translation-list");
const refresh = document.querySelector<HTMLButtonElement>(
  "#translation-refresh",
);
const retry = document.querySelector<HTMLButtonElement>("#translation-retry");
const pagination = document.querySelector<HTMLElement>(
  "#translation-pagination",
);
const previous = document.querySelector<HTMLButtonElement>(
  "#translation-previous",
);
const next = document.querySelector<HTMLButtonElement>("#translation-next");
const pageLabel = document.querySelector<HTMLElement>("#translation-page");
if (
  !root ||
  !status ||
  !list ||
  !refresh ||
  !retry ||
  !pagination ||
  !previous ||
  !next ||
  !pageLabel
)
  throw new Error("Editor translation page is incomplete");

const client = createApiClient({
  baseUrl: root.dataset.apiBase || location.origin,
});
const labels: Record<Gap["status"], string> = {
  missing: "Hiányzó sor",
  draft: "Piszkozat",
  review: "Ellenőrzés alatt",
  published: "Publikált",
};
const perPage = 50;
let page = 1;
let requestId = 0;
let activeRequest: AbortController | undefined;
let hasMore = false;
let loading = false;

function validGap(item: Gap): boolean {
  return (
    item !== null &&
    typeof item === "object" &&
    typeof item.key === "string" &&
    typeof item.domain === "string" &&
    typeof item.source_lang === "string" &&
    typeof item.lang === "string" &&
    (item.status === "missing" ||
      item.status === "draft" ||
      item.status === "review" ||
      item.status === "published") &&
    typeof item.is_placeholder === "boolean" &&
    typeof item.has_reviewer === "boolean" &&
    (item.is_empty === null || typeof item.is_empty === "boolean") &&
    (item.source_newer === null || typeof item.source_newer === "boolean") &&
    (item.status !== "missing" ||
      (item.is_empty === null && item.source_newer === null))
  );
}

function resetView() {
  list!.replaceChildren();
  retry!.hidden = true;
  pagination!.hidden = true;
  previous!.disabled = true;
  next!.disabled = true;
}

function showError(code: number) {
  status!.textContent =
    code === 401
      ? "Érvényes szerkesztői munkamenet szükséges; jelentkezz be a szerkesztői felületen."
      : code === 403
        ? "A hozzáférés nem engedélyezett; kötelező jelszócsere is szükséges lehet."
        : code === 503
          ? "A fordítási hiánylista nincs konfigurálva vagy jelenleg nem érhető el."
          : "A fordítási hiánylista nem tölthető be. Próbáld újra később.";
  retry!.hidden = false;
}

async function loadPage(target: number) {
  if (!Number.isSafeInteger(target) || target < 1) return;
  page = target;
  activeRequest?.abort();
  activeRequest = new AbortController();
  const id = ++requestId;
  loading = true;
  resetView();
  status!.textContent = "Fordítási hiánylista betöltése…";
  try {
    const result = await client.GET("/api/admin/v1/translation-gaps", {
      params: { query: { page: target, per_page: perPage } },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
      signal: activeRequest.signal,
    });
    if (id !== requestId) return;
    if (!result.response.ok || !result.data) {
      showError(result.response.status);
      return;
    }
    const { data, meta } = result.data;
    if (
      !meta ||
      meta.page !== target ||
      meta.per_page !== perPage ||
      typeof meta.has_more !== "boolean" ||
      !Array.isArray(data) ||
      data.length > perPage ||
      !data.every(validGap)
    )
      throw new Error("Invalid translation gap response");
    const rows = document.createDocumentFragment();
    for (const item of data) {
      const row = document.createElement("li");
      const empty =
        item.status === "missing"
          ? "Hiányzó sor"
          : item.is_empty === null
            ? "Ismeretlen"
            : item.is_empty
              ? "Igen"
              : "Nem";
      const newer =
        item.source_newer === null
          ? "Ismeretlen / nem alkalmazható"
          : item.source_newer
            ? "Igen (időbélyeg alapján)"
            : "Nem (időbélyeg alapján)";
      row.textContent = `Kulcs: ${item.key} · Domain: ${item.domain} · Forrásnyelv: ${item.source_lang} · Célnyelv: ${item.lang} · Státusz: ${labels[item.status]} · Placeholder: ${item.is_placeholder ? "Igen" : "Nem"} · Lektor jelölve: ${item.has_reviewer ? "Igen" : "Nem"} · Üres: ${empty} · Forrás újabb: ${newer}`;
      rows.append(row);
    }
    list!.append(rows);
    hasMore = meta.has_more;
    status!.textContent = data.length
      ? ""
      : "Ezen az oldalon nincs fordítási hiány.";
    pageLabel!.textContent = `Oldal ${target}`;
    previous!.disabled = target <= 1;
    next!.disabled = !hasMore || !Number.isSafeInteger(target + 1);
    pagination!.hidden = target === 1 && !hasMore;
  } catch {
    if (id === requestId) showError(0);
  } finally {
    if (id === requestId) loading = false;
  }
}

refresh.addEventListener("click", () => void loadPage(1));
retry.addEventListener("click", () => void loadPage(page));
previous.addEventListener("click", () => {
  if (!loading && page > 1) void loadPage(page - 1);
});
next.addEventListener("click", () => {
  if (!loading && hasMore && Number.isSafeInteger(page + 1))
    void loadPage(page + 1);
});
window.addEventListener("pagehide", () => {
  requestId++;
  activeRequest?.abort();
  resetView();
  status!.textContent = "";
});
window.addEventListener("pageshow", (event) => {
  if (event.persisted) void loadPage(1);
});
void loadPage(1);
