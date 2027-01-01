import type { Language } from "./catalog";

export type CorrectionResult =
  | "success"
  | "rateLimit"
  | "invalidPhoto"
  | "tooLarge"
  | "error";

export const correctionMessages: Record<
  Language,
  Record<CorrectionResult, string>
> = {
  hu: {
    success: "Köszönjük, az észrevételt rögzítettük.",
    error: "Az észrevételt nem sikerült elküldeni. Próbáld újra később.",
    rateLimit: "Túl sok észrevétel érkezett. Próbáld újra később.",
    invalidPhoto:
      "A csatolt kép nem megfelelő. JPEG, PNG vagy WebP formátumot tölts fel, legfeljebb 5 MB méretben.",
    tooLarge:
      "A csatolt kép túl nagy. Legfeljebb 5 MB méretű kép tölthető fel.",
  },
  en: {
    success: "Thank you. Your suggestion has been recorded.",
    error: "The suggestion could not be sent. Please try again later.",
    rateLimit: "Too many suggestions. Please try again later.",
    invalidPhoto:
      "The attached photo is not valid. Upload a JPEG, PNG or WebP image up to 5 MB.",
    tooLarge: "The attached photo is too large. The maximum size is 5 MB.",
  },
  de: {
    success: "Danke. Ihr Hinweis wurde gespeichert.",
    error:
      "Der Hinweis konnte nicht gesendet werden. Bitte versuchen Sie es später erneut.",
    rateLimit: "Zu viele Hinweise. Bitte versuchen Sie es später erneut.",
    invalidPhoto:
      "Das angehängte Foto ist ungültig. Laden Sie ein JPEG-, PNG- oder WebP-Bild mit höchstens 5 MB hoch.",
    tooLarge:
      "Das angehängte Foto ist zu groß. Die maximale Größe beträgt 5 MB.",
  },
};

export const feedbackPageMessages = {
  hu: {
    title: "Észrevétel",
    notice:
      "Ha hibás adatot találsz, vagy hiányzó hajót szeretnél bejelenteni, írd le alább. A javaslatról szerkesztő dönt.",
    label: "Észrevétel szövege",
    help: "Írd le a hajó nevét vagy azonosítóját és a javasolt módosítást. Forrást is megadhatsz. Ne adj meg személyes vagy bizalmas adatot.",
    submit: "Észrevétel beküldése",
    nojs: "Az észrevétel beküldéséhez JavaScript szükséges.",
    catalogueLink: "Vissza a katalógushoz",
  },
  en: {
    title: "Feedback",
    notice:
      "If you find incorrect data or want to report a missing vessel, describe it below. An editor decides on each suggestion.",
    label: "Feedback text",
    help: "Describe the vessel name or identifier and the suggested change. You may add a source. Do not include personal or confidential information.",
    submit: "Send feedback",
    nojs: "JavaScript is required to send feedback.",
    catalogueLink: "Back to the catalogue",
  },
  de: {
    title: "Hinweis",
    notice:
      "Wenn Sie fehlerhafte Daten finden oder ein fehlendes Schiff melden möchten, beschreiben Sie es unten. Über jeden Vorschlag entscheidet eine Redaktion.",
    label: "Hinweistext",
    help: "Geben Sie Schiffsnamen oder Kennung und die vorgeschlagene Änderung an. Eine Quelle können Sie ebenfalls nennen. Bitte keine persönlichen oder vertraulichen Daten angeben.",
    submit: "Hinweis senden",
    nojs: "Für das Senden eines Hinweises ist JavaScript erforderlich.",
    catalogueLink: "Zurück zum Katalog",
  },
} as const;

export async function submitCorrection(
  baseUrl: string,
  vesselId: number | null,
  body: string,
  photo?: { content: string; source: string },
): Promise<CorrectionResult> {
  const payload: Record<string, unknown> = {
    vessel_id: vesselId,
    subject: "data_correction",
    category: "data_correction",
    body,
  };
  if (photo) {
    payload.photo = {
      content: photo.content,
      source: photo.source,
      consent: true,
    };
  }
  const response = await fetch(
    `${baseUrl.replace(/\/+$/, "")}/api/v1/feedback`,
    {
      method: "POST",
      referrerPolicy: "no-referrer",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (response.status === 429) return "rateLimit";
  if (response.status === 413) return "tooLarge";
  if (response.status === 422) return photo ? "invalidPhoto" : "error";
  if (response.status !== 201) return "error";
  const result: unknown = await response.json();
  if (
    typeof result !== "object" ||
    result === null ||
    !("id" in result) ||
    typeof result.id !== "number" ||
    !Number.isSafeInteger(result.id) ||
    result.id < 1 ||
    !("status" in result) ||
    result.status !== "new"
  ) {
    throw new Error("Invalid feedback response");
  }
  return "success";
}
