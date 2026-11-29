import { createApiClient } from "@vessel-tracker/api-client";
import { referenceOptionLabel, type Language } from "../lib/catalog";
import { portMessages } from "../lib/ports";
import {
  builtPortVesselLink,
  fetchBuiltVesselPaths,
} from "../lib/port-vessel-links";

function setupConnections(kind: "operators" | "vessels") {
  const prefix = `port-${kind}`;
  const root = document.querySelector<HTMLElement>(`#${prefix}`);
  const status = document.querySelector<HTMLElement>(`#${prefix}-status`);
  const results = document.querySelector<HTMLUListElement>(
    `#${prefix}-results`,
  );
  const pagination = document.querySelector<HTMLElement>(
    `#${prefix}-pagination`,
  );
  const previous = document.querySelector<HTMLButtonElement>(
    `#${prefix}-previous`,
  );
  const next = document.querySelector<HTMLButtonElement>(`#${prefix}-next`);
  const retry = document.querySelector<HTMLButtonElement>(`#${prefix}-retry`);
  const pageLabel = document.querySelector<HTMLElement>(`#${prefix}-page`);
  if (
    !root ||
    !status ||
    !results ||
    !pagination ||
    !previous ||
    !next ||
    !pageLabel ||
    !retry
  )
    throw new Error(`Port ${kind} section is incomplete`);

  const lang = root.dataset.lang as Language;
  const t = portMessages[lang];
  const portId = Number(root.dataset.portId);
  const waterwayId = Number(root.dataset.waterwayId);
  if (
    !Number.isSafeInteger(portId) ||
    portId < 1 ||
    !Number.isSafeInteger(waterwayId)
  )
    throw new Error("Invalid port identity");
  const client = createApiClient({
    baseUrl: root.dataset.apiBase || location.origin,
  });
  let page = 1;
  let retryPage = 1;
  let requestId = 0;
  let invalidPage = false;
  const pageKey = `${kind}_page`;

  function updateLanguageLinks() {
    const params = new URLSearchParams(location.search);
    for (const link of document.querySelectorAll<HTMLAnchorElement>(
      ".languages a",
    )) {
      const url = new URL(link.href);
      url.searchParams.delete(pageKey);
      for (const value of params.getAll(pageKey))
        url.searchParams.append(pageKey, value);
      link.href = url.href;
    }
  }

  function navigate(targetPage: number) {
    const url = new URL(location.href);
    if (targetPage === 1) url.searchParams.delete(pageKey);
    else url.searchParams.set(pageKey, String(targetPage));
    history.pushState(null, "", url);
    loadLocation();
  }

  async function load(targetPage: number) {
    const current = ++requestId;
    previous!.disabled = true;
    next!.disabled = true;
    retry!.hidden = true;
    retryPage = targetPage;
    status!.textContent = t.loading;
    try {
      const params = {
        path: { id: portId },
        query: { lang, page: targetPage, per_page: 50 },
      };
      const [result, vesselPaths] = await Promise.all([
        kind === "operators"
          ? client.GET("/api/v1/ports/{id}/operators", { params })
          : client.GET("/api/v1/ports/{id}/vessels", { params }),
        kind === "vessels"
          ? fetchBuiltVesselPaths().catch((error: unknown) => {
              console.error("Vessel path manifest unavailable", error);
              return null;
            })
          : Promise.resolve(null),
      ]);
      if (current !== requestId) return;
      if (
        !result.response.ok ||
        !result.data ||
        encodeURIComponent(result.data.port_code) !== root!.dataset.portCode ||
        result.data.waterway_id !== waterwayId ||
        result.data.meta.page !== targetPage
      )
        throw new Error(
          `Port ${kind} request failed: HTTP ${result.response.status}`,
        );
      const list = document.createDocumentFragment();
      for (const connection of result.data.data) {
        const item = document.createElement("li");
        const link =
          vesselPaths && "slug" in connection
            ? builtPortVesselLink(connection, vesselPaths)
            : null;
        const name = document.createElement(link ? "a" : "span");
        if (link && name instanceof HTMLAnchorElement) name.href = link.href;
        name.textContent = connection.name ?? t.unknownOperators;
        if (connection.name_language) name.lang = connection.name_language;
        item.append(name);
        if (connection.name)
          item.append(
            document.createTextNode(
              referenceOptionLabel(
                {
                  name: connection.name,
                  name_language: connection.name_language,
                  name_fallback: connection.name_fallback,
                },
                lang,
              ).slice(connection.name.length),
            ),
          );
        item.append(
          document.createTextNode(
            ` · ${connection.relations.map((relation) => (relation === "home" ? t.homeRelation : t.destinationRelation)).join(", ")}`,
          ),
        );
        list.append(item);
      }
      results!.replaceChildren(list);
      page = targetPage;
      status!.textContent = result.data.data.length
        ? kind === "operators"
          ? t.operatorFound(result.data.data.length)
          : t.vesselFound(result.data.data.length)
        : kind === "operators"
          ? t.operatorEmpty
          : t.vesselEmpty;
      if (kind === "vessels" && vesselPaths === null) {
        status!.textContent += ` ${t.vesselLinksError}`;
        retry!.hidden = false;
      }
      pageLabel!.textContent = `${t.page} ${page}`;
      previous!.disabled = page === 1;
      next!.disabled = !result.data.meta.has_more;
      pagination!.hidden = page === 1 && !result.data.meta.has_more;
    } catch (error) {
      if (current !== requestId) return;
      console.error(`Port ${kind} request failed`, error);
      results!.replaceChildren();
      pagination!.hidden = true;
      retry!.hidden = false;
      status!.textContent =
        kind === "operators" ? t.operatorError : t.vesselError;
    }
  }

  previous.addEventListener("click", () => navigate(page - 1));
  next.addEventListener("click", () => navigate(page + 1));
  retry.addEventListener("click", () => {
    if (invalidPage) navigate(1);
    else void load(retryPage);
  });

  function loadLocation() {
    updateLanguageLinks();
    const values = new URLSearchParams(location.search).getAll(pageKey);
    const raw = values.length ? values[0] : "1";
    const target = Number(raw);
    if (
      values.length > 1 ||
      !/^[1-9]\d*$/.test(raw) ||
      !Number.isSafeInteger(target) ||
      !Number.isSafeInteger((target - 1) * 50) ||
      !Number.isSafeInteger(target + 1)
    ) {
      ++requestId;
      invalidPage = true;
      results!.replaceChildren();
      pagination!.hidden = true;
      status!.textContent = t.invalidPage;
      retry!.textContent = t.resetPage;
      retry!.hidden = false;
      return;
    }
    invalidPage = false;
    retry!.textContent = t.retry;
    void load(target);
  }
  window.addEventListener("popstate", loadLocation);
  loadLocation();
}

setupConnections("operators");
setupConnections("vessels");
