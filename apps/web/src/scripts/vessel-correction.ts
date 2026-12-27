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
  const toggle = root.querySelector<HTMLButtonElement>("#open-correction");
  const panel = root.querySelector<HTMLElement>("#correction-panel");
  const status = root.querySelector<HTMLElement>("#correction-status");
  if (!form || !body || !button || !toggle || !panel || !status)
    throw new Error("Vessel page is missing correction elements");

  toggle.hidden = false;
  toggle.addEventListener("click", () => {
    panel.hidden = !panel.hidden;
    toggle.setAttribute("aria-expanded", String(!panel.hidden));
    if (!panel.hidden) body.focus();
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (button.disabled) return;
    if (!form.reportValidity()) return;
    button.disabled = true;
    status.hidden = false;
    status.textContent = "";
    const submittedBody = body.value;
    try {
      const result = await submitCorrection(apiBase, vesselId, submittedBody);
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
