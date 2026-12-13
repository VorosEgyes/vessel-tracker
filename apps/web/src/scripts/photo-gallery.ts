import { type Language } from "../lib/catalog";
import { vesselMessages } from "../lib/vessel";

/**
 * **A KÉP-NÉZŐ** (a lightbox) -> **a képekre kattintva nyílik meg** ->
 * **a három kép lapozással nézhető** (a `0039` bővítés).
 *
 * **A `data-photos` JSON** a konténerben -> **a fő kép és a galéria
 * ugyanazt a listát használja** -> **a lapozás a listán belül megy**.
 *
 * **A KATTINTÁSOK A DOKUMENTUMON** -> **a dinamikus nézet a hero-t
 * újrarajzolja** -> **a gyökérelem nem lehet állandó**.
 */

const dialog = document.querySelector<HTMLDialogElement>(
  "[data-photo-lightbox]",
);
const image = dialog?.querySelector<HTMLImageElement>("[data-lightbox-image]");
const caption = dialog?.querySelector<HTMLElement>("[data-lightbox-caption]");
const counter = dialog?.querySelector<HTMLElement>("[data-lightbox-counter]");
const previous = dialog?.querySelector<HTMLButtonElement>(
  "[data-lightbox-prev]",
);
const next = dialog?.querySelector<HTMLButtonElement>("[data-lightbox-next]");
const close = dialog?.querySelector<HTMLButtonElement>("[data-lightbox-close]");
if (!dialog || !image || !caption || !counter || !previous || !next || !close)
  throw new Error("Photo lightbox is incomplete");

interface PhotoEntry {
  id: number;
  position: number;
  src: string;
  sourceLabel: string;
  sourceUrl: string | null;
  rights: string;
}

let photos: PhotoEntry[] = [];
let index = 0;
let name = "";

function readPhotos(container: HTMLElement): PhotoEntry[] {
  const raw = container.dataset.photos;
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as PhotoEntry[]) : [];
  } catch {
    return [];
  }
}

function show(target: number): void {
  if (!photos.length) return;
  index = (target + photos.length) % photos.length;
  const photo = photos[index]!;
  image!.src = photo.src;
  image!.alt = name;
  counter!.textContent = `${index + 1} / ${photos.length}`;
  const lang = (dialog!.dataset.photoLang ?? "hu") as Language;
  const labels = vesselMessages[lang];
  caption!.replaceChildren();
  const source = document.createElement("span");
  source.append(`${labels.source}: `);
  if (photo.sourceUrl) {
    const link = document.createElement("a");
    link.textContent = photo.sourceLabel;
    link.href = photo.sourceUrl;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    source.append(link);
  } else {
    source.append(photo.sourceLabel);
  }
  const rights = document.createElement("span");
  rights.textContent = `${labels.photoRights}: ${photo.rights}`;
  caption!.append(source, rights);
}

function open(container: HTMLElement, target: number): void {
  photos = readPhotos(container);
  name = container.dataset.photoName ?? "";
  if (!photos.length) return;
  show(target);
  if (!dialog!.open) dialog!.showModal();
}

document.addEventListener("click", (event) => {
  const trigger = (event.target as Element | null)?.closest<HTMLElement>(
    "[data-photo-open]",
  );
  if (!trigger) return;
  const container = trigger.closest<HTMLElement>("[data-photo-gallery]");
  if (!container) return;
  const target = Number(trigger.dataset.photoOpen);
  if (!Number.isInteger(target)) return;
  event.preventDefault();
  open(container, target);
});

previous.addEventListener("click", () => show(index - 1));
next.addEventListener("click", () => show(index + 1));
close.addEventListener("click", () => dialog!.close());
// **A HÁTTÉRRE KATTINTVA** -> **a dialógus bezárul** (a natív
// `<dialog>` a tartalomra kattintva nem zár).
dialog.addEventListener("click", (event) => {
  if (event.target === dialog) dialog!.close();
});
dialog.addEventListener("keydown", (event) => {
  if (event.key === "ArrowLeft") show(index - 1);
  if (event.key === "ArrowRight") show(index + 1);
});
