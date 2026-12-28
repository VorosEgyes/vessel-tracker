import type { Language } from "../lib/catalog";
import { correctionMessages, submitCorrection } from "../lib/feedback";

const root = document.querySelector<HTMLElement>("#feedback-page");
const form = document.querySelector<HTMLFormElement>("#feedback-form");
const body = document.querySelector<HTMLTextAreaElement>("#feedback-body");
const submit = document.querySelector<HTMLButtonElement>("#feedback-submit");
const status = document.querySelector<HTMLElement>("#feedback-status");
if (!root || !form || !body || !submit || !status)
  throw new Error("Feedback page is incomplete");

const lang = root.dataset.lang as Language;
const messages = correctionMessages[lang];

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!form.reportValidity()) return;
  submit.disabled = true;
  status.hidden = false;
  status.textContent = "";
  const submittedBody = body.value;
  try {
    const result = await submitCorrection(
      root.dataset.apiBase || location.origin,
      null,
      submittedBody,
    );
    status.textContent = messages[result];
    if (result === "success" && body.value === submittedBody) body.value = "";
  } catch (error) {
    console.error("Feedback submission failed", error);
    status.textContent = messages.error;
  } finally {
    submit.disabled = false;
  }
});
