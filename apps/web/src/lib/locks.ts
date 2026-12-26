import { createApiClient, type components } from "@vessel-tracker/api-client";
import { collectReferencePages, languages, type Language } from "./catalog";
import { listPortsForBuild } from "./ports";

type Lock = components["schemas"]["Lock"];
type LockDetail = components["schemas"]["LockDetail"];

export const lockMessages = {
  hu: {
    title: "Zsilip",
    listTitle: "Zsilipek",
    back: "Vissza a zsilipekhez",
    empty: "Nincs nyilvántartott zsilip.",
    listNotice:
      "Buildkori zsiliplista. Nem mutat aktuális zsilipállapotot, és nem igazol hajóáthaladást.",
    port: "Kapcsolódó kikötő",
    chambers: "Kamrák száma",
    length: "Kamra hossza",
    width: "Kamra szélessége",
    draught: "Legnagyobb merülés",
    transit: "Átlagos áthaladási idő",
    notice: "A zsilip aktuális állapota ezen az oldalon nem szerepel.",
  },
  en: {
    title: "Lock",
    listTitle: "Locks",
    back: "Back to locks",
    empty: "No locks are registered.",
    listNotice:
      "Lock list from the build. It does not show current lock status or confirm vessel passage.",
    port: "Associated port",
    chambers: "Number of chambers",
    length: "Chamber length",
    width: "Chamber width",
    draught: "Maximum draught",
    transit: "Average transit time",
    notice: "The current lock status is not shown on this page.",
  },
  de: {
    title: "Schleuse",
    listTitle: "Schleusen",
    back: "Zurück zu den Schleusen",
    empty: "Es sind keine Schleusen verzeichnet.",
    listNotice:
      "Schleusenliste vom Build. Sie zeigt keinen aktuellen Schleusenstatus und bestätigt keine Schiffsdurchfahrt.",
    port: "Zugeordneter Hafen",
    chambers: "Anzahl der Kammern",
    length: "Kammerlänge",
    width: "Kammerbreite",
    draught: "Maximaler Tiefgang",
    transit: "Durchschnittliche Durchfahrtszeit",
    notice:
      "Der aktuelle Schleusenstatus wird auf dieser Seite nicht angezeigt.",
  },
} as const;

export function lockPath(lang: Language, id: number): string {
  if (!Number.isSafeInteger(id) || id < 1)
    throw new Error(`Invalid lock ID: ${id}`);
  return `/${lang}/zsilipek/z-${id}/`;
}

const snapshots = new Map<string, Promise<Lock[]>>();
const details = new Map<string, Promise<LockDetail>>();

export function listLocksForBuild(
  baseUrl: string,
  fetcher?: typeof fetch,
): Promise<Lock[]> {
  if (fetcher) return collectLocks(baseUrl, fetcher);
  let snapshot = snapshots.get(baseUrl);
  if (!snapshot) {
    snapshot = collectLocks(baseUrl);
    snapshots.set(baseUrl, snapshot);
  }
  return snapshot;
}

async function collectLocks(
  baseUrl: string,
  fetcher?: typeof fetch,
): Promise<Lock[]> {
  const client = createApiClient({
    baseUrl,
    ...(fetcher ? { fetch: fetcher } : {}),
  });
  const [locks, ports] = await Promise.all([
    collectReferencePages(
      "locks",
      (lock: Lock) => lock.id,
      (page) =>
        client.GET("/api/v1/locks", {
          params: { query: { lang: "hu", page, per_page: 200 } },
        }),
    ),
    listPortsForBuild(baseUrl, fetcher),
  ]);
  for (const lock of locks) {
    lockPath("hu", lock.id);
    if (!Number.isSafeInteger(lock.port_id) || lock.port_id < 1)
      throw new Error(`Invalid lock port: ${lock.port_id}`);
  }
  const publicPortIds = new Set(ports.map(({ port }) => port.id));
  return locks.filter((lock) => publicPortIds.has(lock.port_id));
}

export async function lockStaticPaths(baseUrl: string) {
  return (await listLocksForBuild(baseUrl)).flatMap((lock) =>
    languages
      .filter((lang) => lock.available_languages.includes(lang))
      .map((lang) => ({
        params: { lang, code: `z-${lock.id}` },
        props: {
          lockId: lock.id,
          lockCode: lock.code,
          portId: lock.port_id,
          availableLanguages: lock.available_languages,
        },
      })),
  );
}

export function fetchLockDetail(baseUrl: string, id: number, lang: Language) {
  const key = JSON.stringify([baseUrl, id, lang]);
  let detail = details.get(key);
  if (!detail) {
    detail = requestLockDetail(baseUrl, id, lang);
    details.set(key, detail);
  }
  return detail;
}

async function requestLockDetail(baseUrl: string, id: number, lang: Language) {
  const result = await createApiClient({ baseUrl }).GET("/api/v1/locks/{id}", {
    params: { path: { id }, query: { lang } },
  });
  if (!result.response.ok || !result.data)
    throw new Error(
      `Lock ${id} request failed: HTTP ${result.response.status}`,
    );
  return result.data.data;
}

export async function resolveLockLink(
  baseUrl: string,
  lock: Lock,
  snapshot: Lock[],
  preferredLanguage?: Language,
) {
  const built = snapshot.find(
    (item) =>
      item.id === lock.id &&
      item.port_id === lock.port_id &&
      item.code === lock.code,
  );
  if (!built) return null;
  if (
    built.available_languages.join(",") !== lock.available_languages.join(",")
  )
    throw new Error(`Inconsistent lock translations for ${lock.id}`);
  const selected = languages.find(
    (language) =>
      language === lock.name_language &&
      built.available_languages.includes(language),
  );
  if (selected && !preferredLanguage)
    return { id: lock.id, name: lock.name, language: selected };
  const language =
    preferredLanguage && built.available_languages.includes(preferredLanguage)
      ? preferredLanguage
      : languages.find((candidate) =>
          built.available_languages.includes(candidate),
        );
  if (!language) return null;
  const detail = await fetchLockDetail(baseUrl, lock.id, language);
  if (
    detail.id !== built.id ||
    detail.port_id !== built.port_id ||
    detail.code !== built.code ||
    detail.name_language !== language ||
    detail.name_fallback ||
    !detail.name.trim() ||
    detail.available_languages.join(",") !== built.available_languages.join(",")
  )
    throw new Error(`Inconsistent lock data for ${lock.id}`);
  return { id: lock.id, name: detail.name, language };
}

export async function lockListForBuild(baseUrl: string, lang: Language) {
  const snapshot = await listLocksForBuild(baseUrl);
  return Promise.all(
    snapshot.map(async (lock) => ({
      id: lock.id,
      code: lock.code,
      link: await resolveLockLink(baseUrl, lock, snapshot, lang),
    })),
  );
}
