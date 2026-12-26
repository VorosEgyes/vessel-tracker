import { createApiClient, type components } from "@vessel-tracker/api-client";
import { missingVesselLanguages } from "../lib/catalog";

type CardKey = "feedback" | "claims" | "conflicts" | "translations";
type VesselListItem = components["schemas"]["VesselListItem"];
type CountResult = { status: number; total: number | null };

const KEYS: CardKey[] = ["feedback", "claims", "conflicts", "translations"];
const VESSELS_PER_PAGE = 200;
const MAX_VESSEL_PAGES = 100;

const root = document.querySelector<HTMLElement>("#editor-dashboard");
const status = document.querySelector<HTMLElement>("#dashboard-status");
const retry = document.querySelector<HTMLButtonElement>("#dashboard-retry");
const login = document.querySelector<HTMLElement>("#dashboard-login");
if (!root || !status || !retry || !login)
  throw new Error("Editor dashboard page is incomplete");
const pageRoot: HTMLElement = root;
const statusLine: HTMLElement = status;
const retryButton: HTMLButtonElement = retry;
const loginNotice: HTMLElement = login;

const cards = new Map<
  CardKey,
  { card: HTMLElement; count: HTMLElement; chip: HTMLElement | null }
>();
for (const key of KEYS) {
  const card = pageRoot.querySelector<HTMLElement>(
    `[data-dashboard-card="${key}"]`,
  );
  const count = card?.querySelector<HTMLElement>("[data-dashboard-count]");
  const chip =
    card?.querySelector<HTMLElement>("[data-dashboard-chip]") ?? null;
  if (!card || !count) throw new Error("Editor dashboard page is incomplete");
  cards.set(key, { card, count, chip });
}

const client = createApiClient({
  baseUrl: pageRoot.dataset.apiBase || location.origin,
});
const failed = new Set<CardKey>();
let requestId = 0;
let activeRequest: AbortController | undefined;

function validTotal(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

function totalFrom(
  response: Response,
  data: { meta?: { total?: number | null } } | undefined,
): CountResult {
  if (!response.ok || !data || !data.meta)
    return { status: response.status, total: null };
  const total = data.meta.total;
  return {
    status: response.status,
    total: validTotal(total) ? total : null,
  };
}

async function countMissingLanguageVessels(
  signal: AbortSignal,
): Promise<CountResult> {
  const seen = new Set<number>();
  let missing = 0;
  for (let page = 1; page <= MAX_VESSEL_PAGES; page++) {
    const result = await client.GET("/api/v1/vessels", {
      params: {
        query: {
          area: "duna",
          lang: "hu",
          page,
          per_page: VESSELS_PER_PAGE,
        },
      },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
      signal,
    });
    if (!result.response.ok || !result.data)
      return { status: result.response.status, total: null };
    const { data, meta } = result.data;
    if (
      !meta ||
      meta.page !== page ||
      typeof meta.has_more !== "boolean" ||
      !Array.isArray(data)
    )
      return { status: result.response.status, total: null };
    for (const item of data as VesselListItem[]) {
      if (
        !item ||
        typeof item.id !== "number" ||
        !Array.isArray(item.available_languages)
      )
        return { status: result.response.status, total: null };
      if (seen.has(item.id)) continue;
      seen.add(item.id);
      if (missingVesselLanguages(item.available_languages).length > 0)
        missing++;
    }
    if (!meta.has_more)
      return { status: result.response.status, total: missing };
    if (data.length === 0)
      return { status: result.response.status, total: null };
  }
  return { status: 200, total: null };
}

async function readCount(
  key: CardKey,
  signal: AbortSignal,
): Promise<CountResult> {
  const options = {
    credentials: "include" as const,
    cache: "no-store" as const,
    referrerPolicy: "no-referrer" as const,
    signal,
  };
  switch (key) {
    case "feedback": {
      const result = await client.GET("/api/admin/v1/feedback", {
        params: { query: { status: "new", page: 1, per_page: 1 } },
        ...options,
      });
      return totalFrom(result.response, result.data);
    }
    case "claims": {
      const result = await client.GET("/api/admin/v1/claims", {
        params: { query: { page: 1, per_page: 1 } },
        ...options,
      });
      return totalFrom(result.response, result.data);
    }
    case "conflicts": {
      const result = await client.GET("/api/admin/v1/conflicts", {
        params: { query: { page: 1, per_page: 1 } },
        ...options,
      });
      return totalFrom(result.response, result.data);
    }
    case "translations":
      return countMissingLanguageVessels(signal);
  }
}

function errorMessage(errors: number[]): string {
  if (errors.includes(401))
    return "Érvényes szerkesztői munkamenet szükséges; jelentkezz be a szerkesztői felületen.";
  if (errors.includes(403))
    return "A szerkesztői hozzáférés nem engedélyezett; kötelező jelszócsere is szükséges lehet.";
  return "A munkafelület egyes adatai nem érhetők el. Próbáld újra később.";
}

function showCount(key: CardKey, total: number) {
  const entry = cards.get(key)!;
  entry.card.classList.remove("is-unavailable", "is-loading");
  entry.count.textContent = String(total);
  const clear = total === 0 && entry.chip !== null;
  entry.card.classList.toggle("is-clear", clear);
  if (entry.chip) entry.chip.hidden = !clear;
}

function showUnavailable(key: CardKey) {
  const entry = cards.get(key)!;
  entry.card.classList.remove("is-clear", "is-loading");
  entry.card.classList.add("is-unavailable");
  entry.count.textContent = "–";
  if (entry.chip) entry.chip.hidden = true;
}

async function load(keys: CardKey[]) {
  activeRequest?.abort();
  activeRequest = new AbortController();
  const id = ++requestId;
  const signal = activeRequest.signal;
  retryButton.hidden = true;
  loginNotice.hidden = true;
  failed.clear();
  for (const key of keys) {
    const entry = cards.get(key)!;
    entry.card.classList.remove("is-clear", "is-unavailable");
    entry.card.classList.add("is-loading");
    entry.count.textContent = "–";
    if (entry.chip) entry.chip.hidden = true;
  }
  statusLine.textContent = "Munkafelület betöltése…";
  const errors: number[] = [];
  await Promise.all(
    keys.map(async (key) => {
      try {
        const result = await readCount(key, signal);
        if (id !== requestId) return;
        if (result.total === null) {
          failed.add(key);
          showUnavailable(key);
          errors.push(result.status);
          return;
        }
        showCount(key, result.total);
      } catch {
        if (id !== requestId) return;
        failed.add(key);
        showUnavailable(key);
        errors.push(0);
      }
    }),
  );
  if (id !== requestId) return;
  if (failed.size === 0) {
    statusLine.textContent = "";
    return;
  }
  statusLine.textContent = errorMessage(errors);
  loginNotice.hidden = !errors.includes(401);
  retryButton.hidden = false;
}

retryButton.addEventListener("click", () => {
  const keys = KEYS.filter((key) => failed.has(key));
  void load(keys.length ? keys : KEYS);
});
window.addEventListener("pagehide", () => {
  requestId++;
  activeRequest?.abort();
});
window.addEventListener("pageshow", (event) => {
  if (event.persisted) void load(KEYS);
});
void load(KEYS);
