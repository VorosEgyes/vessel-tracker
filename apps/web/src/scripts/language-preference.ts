const supported = ["hu", "en", "de"] as const;
type Language = (typeof supported)[number];
const messages: Record<Language, string> = {
  hu: "Ajánlott nyelv: magyar",
  en: "Suggested language: English",
  de: "Empfohlene Sprache: Deutsch",
};

function isLanguage(value: string): value is Language {
  return supported.some((language) => language === value);
}

function savedLanguage(): Language | undefined {
  try {
    const cookie = document.cookie
      .split(";")
      .map((part) => part.trim())
      .find((part) => part.startsWith("site_lang="))
      ?.slice("site_lang=".length);
    return cookie && isLanguage(cookie) ? cookie : undefined;
  } catch (error) {
    console.error("Language preference could not be read", error);
    return undefined;
  }
}

function saveLanguage(language: Language) {
  try {
    const secure = location.protocol === "https:" ? "; Secure" : "";
    document.cookie = `site_lang=${language}; Path=/; Max-Age=31536000; SameSite=Lax${secure}`;
    if (savedLanguage() !== language)
      console.warn("Language preference could not be saved");
  } catch (error) {
    console.error("Language preference could not be saved", error);
  }
}

function recommendLanguage() {
  const notice = document.querySelector<HTMLElement>("#language-preference");
  const list = document.querySelector<HTMLElement>("[data-language-choices]");
  if (!notice || !list) return;
  const browserLanguage = navigator.languages
    .map((value) => value.split("-")[0]!.toLowerCase())
    .find(isLanguage);
  const language = savedLanguage() ?? browserLanguage ?? "hu";
  notice.lang = language;
  notice.textContent = messages[language];
  notice.hidden = false;
  const choice = list.querySelector<HTMLElement>(
    `[data-language="${language}"]`,
  );
  if (choice) list.prepend(choice);
}

function handleChoice(event: MouseEvent) {
  if (event.type === "auxclick" && event.button !== 1) return;
  if (!(event.target instanceof Element)) return;
  const link = event.target.closest<HTMLAnchorElement>(
    "nav.languages a, [data-language-choices] a",
  );
  if (!link) return;
  const url = new URL(link.href, location.href);
  if (url.origin !== location.origin) return;
  const language = url.pathname.split("/")[1];
  if (language && isLanguage(language)) saveLanguage(language);
}

document.addEventListener("click", handleChoice);
document.addEventListener("auxclick", handleChoice);
window.addEventListener("pageshow", recommendLanguage);
