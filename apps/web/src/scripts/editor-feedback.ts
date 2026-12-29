import { createApiClient, type components } from "@vessel-tracker/api-client";
import { readCsrfToken } from "../lib/editor-session";

type Feedback = components["schemas"]["EditorFeedback"];
type FeedbackStatus = Feedback["status"];

const root = document.querySelector<HTMLElement>("#editor-feedback");
const form = document.querySelector<HTMLFormElement>("#feedback-filter");
const status = document.querySelector<HTMLElement>("#editor-feedback-status");
const list = document.querySelector<HTMLUListElement>("#editor-feedback-list");
const detail = document.querySelector<HTMLElement>("#editor-feedback-detail");
const title = document.querySelector<HTMLElement>("#editor-feedback-title");
const meta = document.querySelector<HTMLElement>("#editor-feedback-meta");
const body = document.querySelector<HTMLElement>("#editor-feedback-body");
const vessel = document.querySelector<HTMLElement>("#editor-feedback-vessel");
const claimLink = document.querySelector<HTMLElement>(
  "#editor-feedback-claim-link",
);
const note = document.querySelector<HTMLElement>("#editor-feedback-note");
const actions = document.querySelector<HTMLElement>("#editor-feedback-actions");
const accept = document.querySelector<HTMLButtonElement>(
  "#editor-feedback-accept",
);
const reject = document.querySelector<HTMLButtonElement>(
  "#editor-feedback-reject",
);
const back = document.querySelector<HTMLButtonElement>("#editor-feedback-back");
const retry = document.querySelector<HTMLButtonElement>(
  "#editor-feedback-retry",
);
const pagination = document.querySelector<HTMLElement>(
  "#editor-feedback-pagination",
);
const previous = document.querySelector<HTMLButtonElement>(
  "#editor-feedback-previous",
);
const next = document.querySelector<HTMLButtonElement>("#editor-feedback-next");
const pageLabel = document.querySelector<HTMLElement>("#editor-feedback-page");
if (
  !root ||
  !form ||
  !status ||
  !list ||
  !detail ||
  !title ||
  !meta ||
  !body ||
  !vessel ||
  !claimLink ||
  !note ||
  !actions ||
  !accept ||
  !reject ||
  !back ||
  !retry ||
  !pagination ||
  !previous ||
  !next ||
  !pageLabel
)
  throw new Error("Editor feedback page is incomplete");

const client = createApiClient({
  baseUrl: root.dataset.apiBase || location.origin,
});
const labels: Record<FeedbackStatus, string> = {
  new: "Új",
  accepted: "Elfogadott",
  rejected: "Elutasított",
};
let page = 1;
let lastLoadedPage: number | undefined;
let filter: FeedbackStatus | undefined;
let requestId = 0;
let activeRequest: AbortController | undefined;
let retryAction: (() => void) | undefined;
let currentDetail: string | undefined;
const pendingDecisions = new Set<string>();

function clear() {
  list!.replaceChildren();
  title!.textContent = "";
  meta!.textContent = "";
  body!.textContent = "";
  vessel!.replaceChildren();
  vessel!.hidden = true;
  claimLink!.replaceChildren();
  claimLink!.hidden = true;
  note!.textContent = "";
  actions!.hidden = true;
  accept!.disabled = false;
  reject!.disabled = false;
  currentDetail = undefined;
  detail!.hidden = true;
  pagination!.hidden = true;
  back!.hidden = true;
  retry!.hidden = true;
  retryAction = undefined;
}

function beginRequest() {
  activeRequest?.abort();
  activeRequest = new AbortController();
  const id = ++requestId;
  clear();
  status!.textContent = "Visszajelzések betöltése…";
  return { id, signal: activeRequest.signal };
}

function validId(id: string): boolean {
  return (
    typeof id === "string" &&
    /^[1-9][0-9]{0,18}$/.test(id) &&
    (id.length < 19 || id <= "9223372036854775807")
  );
}

function validFeedback(item: Feedback): boolean {
  return (
    validId(item.id_text) &&
    item.id === Number(item.id_text) &&
    ((item.vessel_id === null && item.vessel_id_text === null) ||
      (item.vessel_id_text !== null &&
        validId(item.vessel_id_text) &&
        item.vessel_id === Number(item.vessel_id_text))) &&
    (item.status === "new" ||
      item.status === "accepted" ||
      item.status === "rejected") &&
    typeof item.body === "string" &&
    typeof item.subject === "string" &&
    typeof item.category === "string" &&
    typeof item.created_at === "string" &&
    (item.handled_at === null || typeof item.handled_at === "string")
  );
}

function isOpenClaim(item: Feedback): boolean {
  return (
    item.status === "new" &&
    item.vessel_id_text !== null &&
    item.category === "data_correction"
  );
}

function showError(code: number, action: () => void, showBack = false) {
  status!.textContent = errorMessage(code);
  retryAction = action;
  retry!.hidden = false;
  back!.hidden = !showBack;
}

function errorMessage(code: number): string {
  if (code === 401)
    return "Érvényes szerkesztői munkamenet szükséges; jelentkezz be a szerkesztői felületen.";
  if (code === 403) return "A szerkesztői hozzáférés nem engedélyezett.";
  return "A visszajelzések nem érhetők el. Próbáld újra később.";
}

async function loadList() {
  const request = beginRequest();
  try {
    const result = await client.GET("/api/admin/v1/feedback", {
      params: { query: { status: filter, page, per_page: 50 } },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
      signal: request.signal,
    });
    if (request.id !== requestId) return;
    if (!result.response.ok || !result.data) {
      showError(
        result.response.status,
        () => void loadList(),
        lastLoadedPage !== undefined && lastLoadedPage !== page,
      );
      return;
    }
    if (
      result.data.meta.page !== page ||
      result.data.data.some((item) => !validFeedback(item))
    )
      throw new Error("Invalid feedback list");
    for (const item of result.data.data) {
      const row = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = `#${item.id_text} · ${labels[item.status]}${isOpenClaim(item) ? " · Kérelem" : ""}`;
      button.addEventListener("click", () => void loadDetail(item.id_text));
      row.append(button);
      list!.append(row);
    }
    status!.textContent = result.data.data.length ? "" : "Nincs visszajelzés.";
    lastLoadedPage = page;
    pageLabel!.textContent = `Oldal ${page}`;
    previous!.disabled = page <= 1;
    next!.disabled = !result.data.meta.has_more;
    pagination!.hidden = page === 1 && !result.data.meta.has_more;
  } catch {
    if (request.id !== requestId) return;
    showError(
      0,
      () => void loadList(),
      lastLoadedPage !== undefined && lastLoadedPage !== page,
    );
  }
}

async function loadDetail(
  id: string,
  outcome?: { status: 204 | 409; decision: "accepted" | "rejected" },
) {
  const request = beginRequest();
  try {
    const result = await client.GET("/api/admin/v1/feedback/{feedback_id}", {
      params: { path: { feedback_id: id } },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
      signal: request.signal,
    });
    if (request.id !== requestId) return;
    if (!result.response.ok || !result.data) {
      showError(result.response.status, () => void loadDetail(id), true);
      return;
    }
    const item = result.data.data;
    if (!validFeedback(item) || item.id_text !== id)
      throw new Error("Invalid feedback detail");
    title!.textContent = `Visszajelzés #${item.id_text}`;
    meta!.textContent = `${labels[item.status]} · Hajóazonosító: ${item.vessel_id_text ?? "nincs"} · Tárgy: ${item.subject} · Kategória: ${item.category} · Beküldve: ${item.created_at} · Kezelve: ${item.handled_at ?? "nem"}`;
    body!.textContent = item.body;
    const openClaim = isOpenClaim(item);
    claimLink!.hidden = !openClaim;
    if (openClaim) {
      claimLink!.append("Hajóhoz kötött kérelem. A döntés a ");
      const link = document.createElement("a");
      link.href = "/szerkeszto/keresek/";
      link.textContent = "Kérelmek oldalon";
      claimLink!.append(
        link,
        " hozható meg, ahol a hajó adatai is frissülnek.",
      );
    }
    note!.textContent = openClaim
      ? "Az itteni elfogadás vagy elutasítás csak az üzenet állapotát módosítaná, a hajó adatát nem."
      : item.status === "new"
        ? "Az elfogadás vagy elutasítás csak az üzenet állapotát zárja le; a hajó adatait nem módosítja."
        : "Az üzenet már le van zárva.";
    if (item.vessel_id_text !== null) {
      vessel!.hidden = false;
      if (Number.isSafeInteger(item.vessel_id)) {
        const link = document.createElement("a");
        link.href = `/szerkeszto/adatlap/?id=${item.vessel_id_text}`;
        link.textContent = "Hajó adatlapjának szerkesztése";
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        vessel!.append(link);
      } else {
        vessel!.textContent =
          "A hajó adatlapja ezzel az azonosítóval nem nyitható meg.";
      }
    }
    detail!.hidden = false;
    back!.hidden = false;
    currentDetail = id;
    if (pendingDecisions.has(id)) {
      status!.textContent =
        "A korábbi döntés még folyamatban van. A befejezése után frissítsd az adatokat.";
      retryAction = () => void loadDetail(id);
      retry!.hidden = false;
    } else if (
      outcome &&
      (item.status === "new" ||
        (outcome.status === 204 && item.status !== outcome.decision))
    ) {
      status!.textContent =
        "A döntés és a lekért állapot nem egyezik. Új döntés előtt frissítsd a visszajelzést.";
      retryAction = () => void loadDetail(id);
      retry!.hidden = false;
    } else {
      actions!.hidden = openClaim || item.status !== "new";
      status!.textContent =
        outcome?.status === 409
          ? "A visszajelzést időközben már kezelték; az aktuális állapot látható."
          : outcome
            ? "A döntés feldolgozása megtörtént; az aktuális állapot látható."
            : "";
    }
  } catch {
    if (request.id !== requestId) return;
    showError(0, () => void loadDetail(id), true);
  }
}

async function decide(decision: "accepted" | "rejected") {
  const id = currentDetail;
  if (!id || actions!.hidden || accept!.disabled || pendingDecisions.has(id))
    return;
  const viewId = requestId;
  const signal = activeRequest!.signal;
  accept!.disabled = true;
  reject!.disabled = true;
  status!.textContent = "A döntés feldolgozása…";
  let sent = false;
  try {
    const csrf = await readCsrfToken(client, signal);
    if (viewId !== requestId) return;
    if (!csrf.token) {
      decisionError(id, csrf.status, false);
      return;
    }
    pendingDecisions.add(id);
    sent = true;
    const result = await client.PATCH("/api/admin/v1/feedback/{feedback_id}", {
      params: {
        path: { feedback_id: id },
        header: { "X-CSRF-Token": csrf.token },
      },
      body: { decision },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    pendingDecisions.delete(id);
    if (viewId !== requestId) return;
    if (result.response.status === 204 || result.response.status === 409) {
      await loadDetail(id, { status: result.response.status, decision });
      return;
    }
    decisionError(id, result.response.status, true);
  } catch {
    if (sent) pendingDecisions.delete(id);
    if (viewId !== requestId) return;
    decisionError(id, 0, sent);
  }
}

function decisionError(id: string, code: number, sent: boolean) {
  actions!.hidden = true;
  if (code === 401) status!.textContent = errorMessage(401);
  else if (code === 403)
    status!.textContent =
      "A döntés nem engedélyezett vagy a CSRF-token érvénytelen.";
  else if (code === 404)
    status!.textContent = "A visszajelzés már nem található.";
  else if (code === 503)
    status!.textContent = sent
      ? "A kezelés nem érhető el; a döntés eredménye bizonytalan. Frissítsd a visszajelzést."
      : "A visszajelzés kezelése jelenleg nem érhető el.";
  else if (sent)
    status!.textContent =
      "A döntés eredménye bizonytalan. Új döntés előtt frissítsd a visszajelzést.";
  else
    status!.textContent =
      "A biztonsági token nem érhető el. Frissítsd a visszajelzést.";
  retryAction = () => void loadDetail(id);
  retry!.hidden = false;
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const value = new FormData(form).get("status");
  if (
    value !== "" &&
    value !== "new" &&
    value !== "accepted" &&
    value !== "rejected"
  )
    throw new Error("Invalid feedback status");
  filter = value || undefined;
  page = 1;
  lastLoadedPage = undefined;
  void loadList();
});
back.addEventListener("click", () => {
  page = lastLoadedPage ?? page;
  void loadList();
});
retry.addEventListener("click", () => retryAction?.());
accept.addEventListener("click", () => void decide("accepted"));
reject.addEventListener("click", () => void decide("rejected"));
previous.addEventListener("click", () => {
  if (page > 1) {
    page--;
    void loadList();
  }
});
next.addEventListener("click", () => {
  if (Number.isSafeInteger(page + 1)) {
    page++;
    void loadList();
  }
});
window.addEventListener("pagehide", () => {
  requestId++;
  activeRequest?.abort();
  clear();
});
window.addEventListener("pageshow", (event) => {
  if (event.persisted) void loadList();
});
void loadList();
