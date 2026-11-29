import {
  areas,
  languages,
  referenceOptionLabel,
  type Language,
} from "../lib/catalog";
import {
  fetchPortPage,
  portMessages,
  portPath,
  portTypeLabel,
} from "../lib/ports";
import type { components } from "@vessel-tracker/api-client";

const root = document.querySelector<HTMLElement>("#ports");
const feedback = document.querySelector<HTMLElement>("#ports-feedback");
const results = document.querySelector<HTMLUListElement>("#ports-results");
const pagination = document.querySelector<HTMLElement>("#ports-pagination");
const previous = document.querySelector<HTMLAnchorElement>("#ports-previous");
const next = document.querySelector<HTMLAnchorElement>("#ports-next");
const pageLabel = document.querySelector<HTMLElement>("#ports-page");
const manifest = document.querySelector<HTMLElement>("#built-ports");
if (
  !root ||
  !feedback ||
  !results ||
  !pagination ||
  !previous ||
  !next ||
  !pageLabel ||
  !manifest
)
  throw new Error("Port page is incomplete");

type BuiltPort = Pick<
  components["schemas"]["Port"],
  "id" | "code" | "waterway_id" | "available_languages"
>;
const builtPorts = new Map(
  (JSON.parse(manifest.textContent ?? "") as BuiltPort[]).map((port) => [
    port.id,
    port,
  ]),
);
const lang = root.dataset.lang as Language;
const t = portMessages[lang];
const params = new URLSearchParams(location.search);
const areaParam = params.get("area") ?? "duna";
const area = areas.find((item) => item === areaParam);
const rawPage = params.get("page") ?? "1";
const page = /^[1-9]\d*$/.test(rawPage) ? Number(rawPage) : NaN;

async function load() {
  if (
    !area ||
    !Number.isSafeInteger(page) ||
    !Number.isSafeInteger((page - 1) * 50) ||
    !Number.isSafeInteger(page + 1)
  ) {
    feedback!.textContent = t.error;
    return;
  }
  for (const link of document.querySelectorAll<HTMLAnchorElement>(
    "[data-ports-area]",
  )) {
    if (link.dataset.portsArea === area)
      link.setAttribute("aria-current", "page");
  }
  for (const link of document.querySelectorAll<HTMLAnchorElement>(
    "[data-ports-language]",
  ))
    link.search = new URLSearchParams({
      area,
      ...(page > 1 ? { page: String(page) } : {}),
    }).toString();
  feedback!.textContent = t.loading;
  try {
    const data = await fetchPortPage(
      root!.dataset.apiBase || location.origin,
      area,
      lang,
      page,
    );
    for (const port of data.data) {
      const item = document.createElement("li");
      const title = document.createElement("strong");
      const name = document.createElement("span");
      name.textContent = port.name;
      if (port.name_language) name.lang = port.name_language;
      const built = builtPorts.get(port.id);
      const targetLanguage =
        built?.code === port.code && built.waterway_id === port.waterway_id
          ? languages.find(
              (language) =>
                language === port.name_language &&
                port.available_languages.includes(language) &&
                built.available_languages.includes(language),
            )
          : undefined;
      const label = referenceOptionLabel(port, lang).slice(port.name.length);
      if (targetLanguage) {
        const link = document.createElement("a");
        link.href = portPath(targetLanguage, port.id);
        link.hreflang = targetLanguage;
        link.append(name);
        title.append(link, document.createTextNode(label));
      } else {
        title.append(
          name,
          document.createTextNode(`${label} · ${t.unavailable}`),
        );
      }
      const details = document.createElement("p");
      details.textContent = `${portTypeLabel(lang, port.port_type)} · ${t.country}: ${port.country_code} · ${port.is_active ? t.active : t.inactive}`;
      item.append(title, details);
      results!.append(item);
    }
    feedback!.textContent = data.data.length
      ? t.found(data.data.length)
      : t.empty;
    pageLabel!.textContent = `${t.page} ${page}`;
    if (page > 1) {
      previous!.href = `?${new URLSearchParams({ area, page: String(page - 1) })}`;
      previous!.hidden = false;
    }
    if (data.meta.has_more) {
      next!.href = `?${new URLSearchParams({ area, page: String(page + 1) })}`;
      next!.hidden = false;
    }
    pagination!.hidden = page === 1 && !data.meta.has_more;
  } catch (error) {
    console.error("Port list request failed", error);
    feedback!.textContent = t.error;
  }
}

void load();
