import { createApiClient } from "@vessel-tracker/api-client";

type ImportIssue = {
  record_index: number | null;
  field: string | null;
  code: string;
};
type ImportResult = {
  written: number;
  skipped: number;
  records: number;
  errors: ImportIssue[];
};

const root = document.querySelector<HTMLElement>("#editor-import");
const form = document.querySelector<HTMLFormElement>("#import-form");
const file = document.querySelector<HTMLInputElement>("#import-file");
const submit = document.querySelector<HTMLButtonElement>("#import-submit");
const status = document.querySelector<HTMLElement>("#import-status");
const result = document.querySelector<HTMLElement>("#import-result");
const summary = document.querySelector<HTMLElement>("#import-summary");
const errors = document.querySelector<HTMLUListElement>("#import-errors");
if (
  !root ||
  !form ||
  !file ||
  !submit ||
  !status ||
  !result ||
  !summary ||
  !errors
)
  throw new Error("Editor import page is incomplete");

const client = createApiClient({
  baseUrl: root.dataset.apiBase || location.origin,
});
// **A jelzes: a gomb csak a script betoltesa utan mukodik.**
root!.dataset.importReady = "true";
// **A gomb a HTML-ben `disabled`** -> **a natív bekuldés (a
// `method="post"` miatt a fajl a URL-be menne) nem tortenhat meg** ->
// **a script bekapcsolja**.
submit!.disabled = false;

async function csrfToken(): Promise<string | null> {
  const response = await client.GET("/api/admin/v1/csrf", {
    credentials: "include",
    cache: "no-store",
    referrerPolicy: "no-referrer",
  });
  if (!response.response.ok || !response.data) return null;
  const token = response.data.csrf_token;
  return typeof token === "string" && /^[A-Za-z0-9_-]{43}$/.test(token)
    ? token
    : null;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const chosen = file!.files?.[0];
  if (!chosen) return;
  submit!.disabled = true;
  status!.textContent = "Az import folyamatban…";
  result!.hidden = true;
  errors!.replaceChildren();
  try {
    const token = await csrfToken();
    if (!token) {
      status!.textContent = "A biztonsági token nem érhető el.";
      return;
    }
    // **A CSV nyers tartalom** -> **a generalt kliens nem ismeri a
    // `text/csv` tBody-ot** -> **a kérés kozvetlen.**
    const uploaded = await fetch(
      `${(root!.dataset.apiBase || location.origin).replace(/\/+$/, "")}/api/admin/v1/imports`,
      {
        method: "POST",
        credentials: "include",
        cache: "no-store",
        referrerPolicy: "no-referrer",
        headers: { "Content-Type": "text/csv", "X-CSRF-Token": token },
        body: await chosen.text(),
      },
    );
    if (uploaded.status !== 200) {
      status!.textContent =
        uploaded.status === 413
          ? "A fájl túl nagy."
          : "Az import nem sikerült. Próbáld újra.";
      return;
    }
    const payload = (await uploaded.json()) as ImportResult;
    status!.textContent = "";
    summary!.textContent = `Beírt hajók: ${payload.written} · kihagyott sorok: ${payload.skipped} · ellenőrzött sorok: ${payload.records}`;
    const rows = document.createDocumentFragment();
    for (const issue of payload.errors) {
      const item = document.createElement("li");
      const row =
        issue.record_index === null ? "" : `Sor ${issue.record_index}: `;
      const field = issue.field === null ? "" : `${issue.field} – `;
      item.textContent = `${row}${field}${issue.code}`;
      rows.append(item);
    }
    errors!.replaceChildren(rows);
    result!.hidden = false;
  } catch {
    status!.textContent = "Az import nem sikerült. Próbáld újra.";
  } finally {
    submit!.disabled = false;
  }
});
