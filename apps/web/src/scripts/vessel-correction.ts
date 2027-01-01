import type { Language } from "../lib/catalog";
import { correctionMessages, submitCorrection } from "../lib/feedback";

const MAX_PHOTO_BYTES = 5_000_000;
const PHOTO_TYPES = ["image/jpeg", "image/png", "image/webp"];

function readPhotoContent(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () =>
      reject(reader.error ?? new Error("File read failed"));
    reader.onload = () => {
      const result = reader.result;
      if (typeof result !== "string") {
        reject(new Error("Invalid file result"));
        return;
      }
      const comma = result.indexOf(",");
      if (comma < 0) {
        reject(new Error("Invalid file result"));
        return;
      }
      resolve(result.slice(comma + 1));
    };
    reader.readAsDataURL(file);
  });
}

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
  const photo = root.querySelector<HTMLInputElement>("#correction-photo");
  const photoFields = root.querySelector<HTMLElement>(
    "#correction-photo-fields",
  );
  const photoSource = root.querySelector<HTMLInputElement>(
    "#correction-photo-source",
  );
  const photoConsent = root.querySelector<HTMLInputElement>(
    "#correction-photo-consent",
  );
  if (
    !form ||
    !body ||
    !button ||
    !toggle ||
    !panel ||
    !status ||
    !photo ||
    !photoFields ||
    !photoSource ||
    !photoConsent
  )
    throw new Error("Vessel page is missing correction elements");

  function syncPhotoFields(): void {
    const hasPhoto = Boolean(photo!.files?.length);
    photoFields!.hidden = !hasPhoto;
    body!.required = !hasPhoto;
    photoSource!.required = hasPhoto;
    photoConsent!.required = hasPhoto;
  }

  photo.addEventListener("change", syncPhotoFields);
  syncPhotoFields();

  toggle.hidden = false;
  toggle.addEventListener("click", () => {
    panel.hidden = !panel.hidden;
    toggle.setAttribute("aria-expanded", String(!panel.hidden));
    if (!panel.hidden) body.focus();
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (button.disabled) return;
    const file = photo.files?.[0] ?? null;
    if (file) {
      photoSource.value = photoSource.value.trim();
      if (!PHOTO_TYPES.includes(file.type)) {
        status.hidden = false;
        status.textContent = correctionMessages[lang].invalidPhoto;
        return;
      }
      if (file.size > MAX_PHOTO_BYTES) {
        status.hidden = false;
        status.textContent = correctionMessages[lang].tooLarge;
        return;
      }
    }
    if (!form.reportValidity()) return;
    button.disabled = true;
    status.hidden = false;
    status.textContent = "";
    const submittedBody = body.value;
    try {
      const content = file ? await readPhotoContent(file) : undefined;
      const result = await submitCorrection(
        apiBase,
        vesselId,
        submittedBody,
        file && content ? { content, source: photoSource.value } : undefined,
      );
      status.textContent = correctionMessages[lang][result];
      if (result === "success") {
        if (file) {
          form.reset();
          syncPhotoFields();
        } else if (body.value === submittedBody) {
          body.value = "";
        }
      }
    } catch (error) {
      console.error("Feedback submission failed", error);
      status.textContent = correctionMessages[lang].error;
    } finally {
      button.disabled = false;
    }
  });
}
