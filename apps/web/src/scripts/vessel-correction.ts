import type { Language } from "../lib/catalog";
import { correctionMessages, submitCorrection } from "../lib/feedback";

export function setupVesselCorrection(
  root: HTMLElement,
  lang: Language,
  apiBase: string,
  vesselId: number,
): void {
  const form = root.querySelector<HTMLFormElement>("#correction-form");
  const body = form?.querySelector<HTMLTextAreaElement>('[name="body"]');
  const button = root.querySelector<HTMLButtonElement>("#send-correction");
  const status = root.querySelector<HTMLElement>("#correction-status");
  if (!form || !body || !button || !status)
    throw new Error("Vessel page is missing correction elements");

  button.addEventListener("click", async () => {
    if (!form.reportValidity()) return;
    const values: Record<string, string | number> = {};
    for (const input of form.querySelectorAll<HTMLInputElement>(
      "[data-original]",
    )) {
      const value = input.value.trim();
      if (!value || value === (input.dataset.original ?? "")) continue;
      values[input.name] = input.type === "number" ? Number(value) : value;
    }
    button.disabled = true;
    status.hidden = false;
    status.textContent = "";
    const submittedBody = body.value;
    try {
      const result = await submitCorrection(
        apiBase,
        vesselId,
        submittedBody,
        values,
      );
      status.textContent = correctionMessages[lang][result];
      if (result === "success" && body.value === submittedBody) body.value = "";
    } catch (error) {
      console.error("Feedback submission failed", error);
      status.textContent = correctionMessages[lang].error;
    } finally {
      button.disabled = false;
    }
  });
}
