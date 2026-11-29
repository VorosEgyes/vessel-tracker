import { languages } from "../lib/catalog";
import { portListContext } from "../lib/ports";

const root = document.querySelector<HTMLElement>("[data-port-detail-lang]");
const back = document.querySelector<HTMLAnchorElement>(".back-link");
if (!root || !back) throw new Error("Port navigation is incomplete");
const lang = languages.find((item) => item === root.dataset.portDetailLang);
if (!lang) throw new Error("Port page has invalid language");

const input = new URLSearchParams(location.search);
const context = portListContext(input.get("ports_list") ?? "");
const sourceLanguage = languages.find(
  (item) => item === input.get("ports_lang"),
);
if (context && sourceLanguage) {
  back.href = `/${sourceLanguage}/kikotok/?${context}`;
  for (const link of document.querySelectorAll<HTMLAnchorElement>(
    ".languages a",
  )) {
    const target = languages.find((item) => item === link.lang);
    if (target)
      link.search = new URLSearchParams({
        ports_list: context.toString(),
        ports_lang: target,
      }).toString();
    for (const key of ["operators_page", "vessels_page"]) {
      const url = new URL(link.href);
      for (const value of input.getAll(key))
        url.searchParams.append(key, value);
      link.href = url.href;
    }
  }
}
