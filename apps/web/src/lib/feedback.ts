import type { Language } from "./catalog";

export const correctionMessages: Record<
  Language,
  { success: string; error: string; rateLimit: string }
> = {
  hu: {
    success: "Köszönjük, az észrevételt rögzítettük.",
    error: "Az észrevételt nem sikerült elküldeni. Próbáld újra később.",
    rateLimit: "Túl sok észrevétel érkezett. Próbáld újra később.",
  },
  en: {
    success: "Thank you. Your suggestion has been recorded.",
    error: "The suggestion could not be sent. Please try again later.",
    rateLimit: "Too many suggestions. Please try again later.",
  },
  de: {
    success: "Danke. Ihr Hinweis wurde gespeichert.",
    error:
      "Der Hinweis konnte nicht gesendet werden. Bitte versuchen Sie es später erneut.",
    rateLimit: "Zu viele Hinweise. Bitte versuchen Sie es später erneut.",
  },
};

export async function submitCorrection(
  baseUrl: string,
  vesselId: number | null,
  body: string,
  claimedValues?: Record<string, string | number | boolean | null>,
): Promise<"success" | "rateLimit" | "error"> {
  const response = await fetch(
    `${baseUrl.replace(/\/+$/, "")}/api/v1/feedback`,
    {
      method: "POST",
      referrerPolicy: "no-referrer",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        vessel_id: vesselId,
        subject: "data_correction",
        category: "data_correction",
        body,
        ...(claimedValues && Object.keys(claimedValues).length
          ? { claimed_values: claimedValues }
          : {}),
      }),
    },
  );
  if (response.status === 429) return "rateLimit";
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
