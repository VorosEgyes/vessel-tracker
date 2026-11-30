import { createApiClient, type components } from "@vessel-tracker/api-client";

type Conflict = components["schemas"]["VesselConflict"];

const root = document.querySelector<HTMLElement>("#editor-conflicts");
const status = document.querySelector<HTMLElement>("#conflict-status");
const retry = document.querySelector<HTMLButtonElement>("#conflict-retry");
const list = document.querySelector<HTMLUListElement>("#conflict-list");
const pagination = document.querySelector<HTMLElement>("#conflict-pagination");
const previous =
  document.querySelector<HTMLButtonElement>("#conflict-previous");
const next = document.querySelector<HTMLButtonElement>("#conflict-next");
const pageLabel = document.querySelector<HTMLElement>("#conflict-page");
if (
  !root ||
  !status ||
  !retry ||
  !list ||
  !pagination ||
  !previous ||
  !next ||
  !pageLabel
)
  throw new Error("Editor conflict page is incomplete");

const client = createApiClient({
  baseUrl: root.dataset.apiBase || location.origin,
});
const PER_PAGE = 50;
const ORIGIN_LABELS: Record<string, string> = {
  ais: "AIS",
  operator_claimed: "Üzemeltetői állítás",
  official: "Hivatalos",
  editorial: "Szerkesztői",
};
const DECISIONS = [
  { value: "ais", label: "Az AIS értéke az igaz" },
  { value: "operator_claimed", label: "Az üzemeltetői állítás az igaz" },
  { value: "both", label: "Mindkettő igaz" },
] as const;
let page = 1;
let requestId = 0;
let activeRequest: AbortController | undefined;

function showError(code: number) {
  status!.textContent =
    code === 401
      ? "Érvényes szerkesztői munkamenet szükséges; jelentkezz be a szerkesztői felületen."
      : code === 503
        ? "A konfliktusok nem érhetők el. Próbáld újra később."
        : "A konfliktusok nem tölthetők be. Próbáld újra később.";
  retry!.hidden = false;
}

async function csrfToken(): Promise<string | null> {
  const result = await client.GET("/api/admin/v1/csrf", {
    credentials: "include",
    cache: "no-store",
    referrerPolicy: "no-referrer",
  });
  if (!result.response.ok || !result.data) return null;
  const token = result.data.csrf_token;
  return typeof token === "string" && /^[A-Za-z0-9_-]{43}$/.test(token)
    ? token
    : null;
}

async function decide(
  conflict: Conflict,
  decision: (typeof DECISIONS)[number]["value"],
) {
  const token = await csrfToken();
  if (!token) {
    status!.textContent = "A biztonsági token nem érhető el.";
    return;
  }
  status!.textContent = "A döntés rögzítése…";
  try {
    const result = await client.POST(
      "/api/admin/v1/conflicts/{vessel_id}/{field_name}",
      {
        params: {
          path: {
            vessel_id: conflict.vessel_id,
            field_name: conflict.field_name,
          },
          header: { "X-CSRF-Token": token },
        },
        body: { decision },
        credentials: "include",
        cache: "no-store",
        referrerPolicy: "no-referrer",
      },
    );
    if (result.response.status !== 204) {
      status!.textContent =
        result.response.status === 404
          ? "A mezőnek nincs konfliktusa."
          : "A döntés nem sikerült. Próbáld újra.";
      return;
    }
    await loadConflicts(page);
    status!.textContent = "A döntés rögzítve.";
  } catch {
    status!.textContent = "A döntés nem sikerült. Próbáld újra.";
  }
}

async function loadConflicts(target: number) {
  if (!Number.isSafeInteger(target) || target < 1) return;
  page = target;
  activeRequest?.abort();
  activeRequest = new AbortController();
  const id = ++requestId;
  list!.replaceChildren();
  retry!.hidden = true;
  pagination!.hidden = true;
  status!.textContent = "A konfliktusok betöltése…";
  try {
    const result = await client.GET("/api/admin/v1/conflicts", {
      params: { query: { page: target, per_page: PER_PAGE } },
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
    if (!meta || meta.page !== target || !Array.isArray(data))
      throw new Error("Invalid conflict response");
    const rows = document.createDocumentFragment();
    for (const conflict of data as Conflict[]) {
      const row = document.createElement("li");
      const title = document.createElement("strong");
      title.textContent = `Hajó #${conflict.vessel_id} · ${conflict.field_name}`;
      const values = document.createElement("ul");
      for (const origin of conflict.origins) {
        const item = document.createElement("li");
        item.textContent = `${ORIGIN_LABELS[origin.origin] ?? origin.origin}: ${
          origin.value_snapshot ?? "nincs érték"
        } (${origin.observed_at})`;
        values.append(item);
      }
      const actions = document.createElement("div");
      for (const decision of DECISIONS) {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = decision.label;
        button.addEventListener(
          "click",
          () => void decide(conflict, decision.value),
        );
        actions.append(button);
      }
      row.append(title, values, actions);
      rows.append(row);
    }
    list!.append(rows);
    status!.textContent = data.length ? "" : "Nincs konfliktus.";
    pageLabel!.textContent = `Oldal ${target}`;
    previous!.disabled = target <= 1;
    next!.disabled = !meta.has_more || !Number.isSafeInteger(target + 1);
    pagination!.hidden = target === 1 && !meta.has_more;
  } catch {
    if (id === requestId) showError(0);
  }
}

retry.addEventListener("click", () => void loadConflicts(page));
previous.addEventListener("click", () => {
  if (page > 1) void loadConflicts(page - 1);
});
next.addEventListener("click", () => {
  if (Number.isSafeInteger(page + 1)) void loadConflicts(page + 1);
});
window.addEventListener("pagehide", () => {
  requestId++;
  activeRequest?.abort();
});
void loadConflicts(1);
