import {
  publicAreas,
  languages,
  referenceOptionLabel,
  type Language,
} from "../lib/catalog";
import {
  fetchPortPage,
  parsePortFilters,
  portMessages,
  portPath,
  portTypeLabel,
} from "../lib/ports";
import type { components } from "@vessel-tracker/api-client";

const root = document.querySelector<HTMLElement>("#ports");
const feedback = document.querySelector<HTMLElement>("#ports-feedback");
const retry = document.querySelector<HTMLButtonElement>("#ports-retry");
const results = document.querySelector<HTMLUListElement>("#ports-results");
const pagination = document.querySelector<HTMLElement>("#ports-pagination");
const previous = document.querySelector<HTMLAnchorElement>("#ports-previous");
const next = document.querySelector<HTMLAnchorElement>("#ports-next");
const pageLabel = document.querySelector<HTMLElement>("#ports-page");
const manifest = document.querySelector<HTMLElement>("#built-ports");
const form = document.querySelector<HTMLFormElement>("#ports-filters");
const areaInput = form?.querySelector<HTMLInputElement>('[name="area"]');
const searchInput = form?.querySelector<HTMLInputElement>('[name="q"]');
const typeInput = form?.querySelector<HTMLSelectElement>('[name="port_type"]');
const countryInput = form?.querySelector<HTMLInputElement>(
  '[name="country_code"]',
);
const clear = document.querySelector<HTMLAnchorElement>("#ports-clear");
if (
  !root ||
  !feedback ||
  !retry ||
  !results ||
  !pagination ||
  !previous ||
  !next ||
  !pageLabel ||
  !manifest ||
  !form ||
  !areaInput ||
  !searchInput ||
  !typeInput ||
  !countryInput ||
  !clear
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
const area = publicAreas.find((item) => item === areaParam);
const rawPage = params.get("page") ?? "1";
const page = /^[1-9]\d*$/.test(rawPage) ? Number(rawPage) : NaN;
const filterNames = ["q", "port_type", "country_code"] as const;
const filters = parsePortFilters(params);
areaInput.value = areaParam;
searchInput.value = params.get("q") ?? "";
countryInput.value = params.get("country_code") ?? "";
const type = params.get("port_type") ?? "";
if (
  type &&
  !Array.from(typeInput.options).some((option) => option.value === type)
) {
  typeInput.add(new Option(type, type));
}
typeInput.value = type;

function listParams(targetArea: string, targetPage?: string) {
  const result = new URLSearchParams({ area: targetArea });
  for (const name of filterNames) {
    const value = params.get(name);
    if (value) result.set(name, value);
  }
  if (targetPage && targetPage !== "1") result.set("page", targetPage);
  return result.toString();
}

for (const link of document.querySelectorAll<HTMLAnchorElement>(
  "[data-ports-area]",
)) {
  link.search = listParams(link.dataset.portsArea!);
  if (link.dataset.portsArea === area)
    link.setAttribute("aria-current", "page");
}
for (const link of document.querySelectorAll<HTMLAnchorElement>(
  "[data-ports-language]",
))
  link.search = listParams(areaParam, rawPage);
clear.search = new URLSearchParams({ area: areaParam }).toString();

async function load() {
  retry!.hidden = true;
  results!.replaceChildren();
  pagination!.hidden = true;
  previous!.hidden = true;
  next!.hidden = true;
  if (
    !area ||
    !Number.isSafeInteger(page) ||
    !Number.isSafeInteger((page - 1) * 50) ||
    !Number.isSafeInteger(page + 1)
  ) {
    feedback!.textContent = t.error;
    return;
  }
  if (!filters) {
    countryInput!.setAttribute("aria-invalid", "true");
    countryInput!.setAttribute(
      "aria-describedby",
      "ports-country-help ports-feedback",
    );
    feedback!.textContent = t.invalidCountry;
    return;
  }
  feedback!.textContent = t.loading;
  try {
    const data = await fetchPortPage(
      root!.dataset.apiBase || location.origin,
      area,
      lang,
      page,
      undefined,
      filters,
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
        const context =
          targetLanguage !== lang ||
          page > 1 ||
          filterNames.some((name) => params.get(name))
            ? new URLSearchParams({
                ports_list: listParams(area, String(page)),
                ports_lang: lang,
              })
            : null;
        link.href = `${portPath(targetLanguage, port.id)}${context ? `?${context}` : ""}`;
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
      previous!.href = `?${listParams(area, String(page - 1))}`;
      previous!.hidden = false;
    }
    if (data.meta.has_more) {
      next!.href = `?${listParams(area, String(page + 1))}`;
      next!.hidden = false;
    }
    pagination!.hidden = page === 1 && !data.meta.has_more;
  } catch (error) {
    console.error("Port list request failed", error);
    results!.replaceChildren();
    feedback!.textContent = t.error;
    retry!.hidden = false;
  }
}

retry.addEventListener("click", () => void load());
void load();
