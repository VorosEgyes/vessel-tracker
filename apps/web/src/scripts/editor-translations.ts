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
const editor = document.querySelector<HTMLElement>("#translation-editor");
const editorTitle = document.querySelector<HTMLElement>(
  "#translation-editor-title",
);
const editorForm = document.querySelector<HTMLFormElement>(
  "#translation-editor-form",
);
const editorText = document.querySelector<HTMLTextAreaElement>(
  "#translation-editor-text",
);
const editorStatus = document.querySelector<HTMLSelectElement>(
  "#translation-editor-status",
);
const editorSave = document.querySelector<HTMLButtonElement>(
  "#translation-editor-save",
);
const editorPublish = document.querySelector<HTMLButtonElement>(
  "#translation-editor-publish",
);
const editorMessage = document.querySelector<HTMLElement>(
  "#translation-editor-message",
);
if (
  !root ||
  !status ||
  !list ||
  !refresh ||
  !retry ||
  !pagination ||
  !previous ||
  !next ||
  !pageLabel ||
  !editor ||
  !editorTitle ||
  !editorForm ||
  !editorText ||
  !editorStatus ||
  !editorSave ||
  !editorPublish ||
  !editorMessage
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
      const summary = document.createElement("span");
      summary.textContent = `Kulcs: ${item.key} · Domain: ${item.domain} · Forrásnyelv: ${item.source_lang} · Célnyelv: ${item.lang} · Státusz: ${labels[item.status]} · Placeholder: ${item.is_placeholder ? "Igen" : "Nem"} · Lektor jelölve: ${item.has_reviewer ? "Igen" : "Nem"} · Üres: ${empty} · Forrás újabb: ${newer}`;
      const edit = document.createElement("button");
      edit.type = "button";
      edit.textContent = "Szerkesztés";
      edit.addEventListener(
        "click",
        () => void openEditor(item.key, item.lang),
      );
      row.append(summary, edit);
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

let editing: { key: string; lang: string } | undefined;

async function openEditor(key: string, lang: string) {
  editing = { key, lang };
  editor!.hidden = false;
  editorTitle!.textContent = `${key} · ${lang}`;
  editorMessage!.textContent = "A fordítás betöltése…";
  editorSave!.disabled = true;
  editorPublish!.disabled = true;
  editorText!.disabled = true;
  try {
    const result = await client.GET("/api/admin/v1/translations/{key}/{lang}", {
      params: { path: { key, lang } },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (!result.response.ok || !result.data) {
      editorMessage!.textContent =
        result.response.status === 404
          ? "A tartalomkulcs nem található."
          : "A fordítás nem érhető el. Próbáld újra később.";
      editorText!.disabled = false;
      return;
    }
    if (
      result.data.content_key !== key ||
      result.data.lang !== lang ||
      (result.data.text !== null && typeof result.data.text !== "string")
    )
      throw new Error("Invalid translation response");
    editorText!.value = result.data.text ?? "";
    editorStatus!.value = result.data.status === "review" ? "review" : "draft";
    editorMessage!.textContent = "";
    editorText!.disabled = false;
    editorSave!.disabled = false;
    editorPublish!.disabled = result.data.status === "missing";
  } catch {
    editorMessage!.textContent =
      "A fordítás nem érhető el. Próbáld újra később.";
    editorText!.disabled = false;
  }
}

async function saveTranslation() {
  if (!editing) return;
  const value = editorText!.value;
  if (!value.trim()) {
    editorMessage!.textContent = "A fordítás szövege nem lehet üres.";
    return;
  }
  editorSave!.disabled = true;
  editorPublish!.disabled = true;
  editorMessage!.textContent = "A fordítás mentése…";
  try {
    const csrf = await client.GET("/api/admin/v1/csrf", {
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (!csrf.response.ok || !csrf.data) {
      editorMessage!.textContent = "A biztonsági token nem érhető el.";
      return;
    }
    const result = await client.PATCH(
      "/api/admin/v1/translations/{key}/{lang}",
      {
        params: {
          path: { key: editing.key, lang: editing.lang },
          header: { "X-CSRF-Token": csrf.data.csrf_token },
        },
        body: {
          text: value,
          status: editorStatus!.value === "review" ? "review" : "draft",
        },
        credentials: "include",
        cache: "no-store",
        referrerPolicy: "no-referrer",
      },
    );
    if (result.response.status !== 204) {
      editorMessage!.textContent =
        result.response.status === 422
          ? "A fordítás szövege nem megfelelő."
          : "A fordítás mentése nem sikerült. Próbáld újra.";
      return;
    }
    editorMessage!.textContent = "A fordítás elmentve.";
    await loadPage(page);
  } catch {
    editorMessage!.textContent =
      "A fordítás mentése nem sikerült. Próbáld újra.";
  } finally {
    editorSave!.disabled = false;
    editorPublish!.disabled = false;
  }
}

async function publishTranslation() {
  if (!editing) return;
  editorSave!.disabled = true;
  editorPublish!.disabled = true;
  editorMessage!.textContent = "A fordítás publikálása…";
  try {
    const csrf = await client.GET("/api/admin/v1/csrf", {
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (!csrf.response.ok || !csrf.data) {
      editorMessage!.textContent = "A biztonsági token nem érhető el.";
      return;
    }
    const result = await client.POST(
      "/api/admin/v1/translations/{key}/{lang}/review",
      {
        params: {
          path: { key: editing.key, lang: editing.lang },
          header: { "X-CSRF-Token": csrf.data.csrf_token },
        },
        credentials: "include",
        cache: "no-store",
        referrerPolicy: "no-referrer",
      },
    );
    if (result.response.status !== 204) {
      editorMessage!.textContent =
        result.response.status === 404
          ? "A fordítás nem található."
          : "A fordítás publikálása nem sikerült. Próbáld újra.";
      return;
    }
    editorMessage!.textContent = "A fordítás publikálva.";
    await loadPage(page);
  } catch {
    editorMessage!.textContent =
      "A fordítás publikálása nem sikerült. Próbáld újra.";
  } finally {
    editorSave!.disabled = false;
    editorPublish!.disabled = false;
  }
}

editorForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void saveTranslation();
});
editorPublish.addEventListener("click", () => void publishTranslation());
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
