import { createApiClient, type components } from "@vessel-tracker/api-client";

type ListItem = components["schemas"]["VesselListItem"];
type EditingView = components["schemas"]["VesselEditingView"];
type Certificate = components["schemas"]["VesselCertDetail"];

const root = document.querySelector<HTMLElement>("#editor-vessels");
const filter = document.querySelector<HTMLFormElement>("#vessel-filter");
const query = document.querySelector<HTMLInputElement>('[name="q"]');
const status = document.querySelector<HTMLElement>("#vessel-status");
const retry = document.querySelector<HTMLButtonElement>("#vessel-retry");
const list = document.querySelector<HTMLUListElement>("#vessel-list");
const pagination = document.querySelector<HTMLElement>("#vessel-pagination");
const previous = document.querySelector<HTMLButtonElement>("#vessel-previous");
const next = document.querySelector<HTMLButtonElement>("#vessel-next");
const pageLabel = document.querySelector<HTMLElement>("#vessel-page");
const editor = document.querySelector<HTMLElement>("#vessel-editor");
const editorTitle = document.querySelector<HTMLElement>("#vessel-editor-title");
const photoForm = document.querySelector<HTMLFormElement>("#vessel-photo-form");
const photoSlots = document.querySelector<HTMLUListElement>(
  "#vessel-photo-slots",
);
const photoPosition = document.querySelector<HTMLSelectElement>(
  "#vessel-photo-position",
);
const photoMessage = document.querySelector<HTMLElement>(
  "#vessel-photo-message",
);
const fieldsForm = document.querySelector<HTMLFormElement>(
  "#vessel-fields-form",
);
const fieldsMessage = document.querySelector<HTMLElement>(
  "#vessel-fields-message",
);
const categorySelect =
  document.querySelector<HTMLSelectElement>("#vessel-category");
const namesForm = document.querySelector<HTMLFormElement>("#vessel-names-form");
const namesMessage = document.querySelector<HTMLElement>(
  "#vessel-names-message",
);
const nameLang = document.querySelector<HTMLSelectElement>("#vessel-name-lang");
const nameInput = document.querySelector<HTMLInputElement>("#vessel-name");
const descriptionInput = document.querySelector<HTMLTextAreaElement>(
  "#vessel-description",
);
const certificates = document.querySelector<HTMLUListElement>(
  "#vessel-certificates",
);
const certificateForm = document.querySelector<HTMLFormElement>(
  "#vessel-certificate-form",
);
const certificateMessage = document.querySelector<HTMLElement>(
  "#vessel-cert-message",
);
const origins = document.querySelector<HTMLUListElement>("#vessel-origins");
const changes = document.querySelector<HTMLUListElement>("#vessel-changes");
const changesEmpty = document.querySelector<HTMLElement>(
  "#vessel-changes-empty",
);
if (
  !root ||
  !filter ||
  !query ||
  !status ||
  !retry ||
  !list ||
  !pagination ||
  !previous ||
  !next ||
  !pageLabel ||
  !editor ||
  !editorTitle ||
  !photoForm ||
  !photoSlots ||
  !photoPosition ||
  !photoMessage ||
  !fieldsForm ||
  !fieldsMessage ||
  !categorySelect ||
  !namesForm ||
  !namesMessage ||
  !nameLang ||
  !nameInput ||
  !descriptionInput ||
  !certificates ||
  !certificateForm ||
  !certificateMessage ||
  !origins ||
  !changes ||
  !changesEmpty
)
  throw new Error("Editor vessel page is incomplete");

const client = createApiClient({
  baseUrl: root.dataset.apiBase || location.origin,
});
const PER_PAGE = 50;
const TEXT_FIELDS = [
  "length_m",
  "beam_m",
  "draught_max_m",
  "engine_description",
] as const;
const NUMBER_FIELDS = ["power_kw", "passenger_capacity", "build_year"] as const;
/** **A SZERKESZTŐI HAJÓFAJTA** -> **a megjelenítési kategória** ->
 * **az üres érték = a típusból számított kategória**. */
const CATEGORY_FIELD = "category_code";
let categoriesReady: Promise<void> | undefined;
function loadCategories(): Promise<void> {
  if (!categoriesReady) {
    categoriesReady = (async () => {
      try {
        const result = await client.GET("/api/v1/vessel-categories", {
          params: { query: { lang: "hu", per_page: 200 } },
          credentials: "include",
          cache: "no-store",
          referrerPolicy: "no-referrer",
        });
        if (!result.response.ok || !result.data) return;
        const options = document.createDocumentFragment();
        for (const item of result.data.data) {
          const option = document.createElement("option");
          option.value = item.code;
          option.textContent = item.name;
          options.append(option);
        }
        categorySelect!.append(options);
      } catch {
        // **Az üres lista is érvényes** -> **ilyenkor csak a típusból
        // számított kategória választható**.
      }
    })();
  }
  return categoriesReady;
}
void loadCategories();
let page = 1;
let hasMore = false;
let requestId = 0;
let activeRequest: AbortController | undefined;
let editing: EditingView | undefined;
let editorRequestId = 0;

function fieldValue(name: string): string | null {
  const input = fieldsForm!.querySelector<HTMLInputElement | HTMLSelectElement>(
    `[name="${name}"]`,
  );
  if (!input) return null;
  const value = input.value.trim();
  return value === "" ? null : value;
}

function setField(name: string, value: string | null) {
  const input = fieldsForm!.querySelector<HTMLInputElement | HTMLSelectElement>(
    `[name="${name}"]`,
  );
  if (input) input.value = value ?? "";
}

function showError(code: number) {
  status!.textContent =
    code === 401
      ? "Érvényes szerkesztői munkamenet szükséges; jelentkezz be a szerkesztői felületen."
      : code === 503
        ? "A katalógus nem érhető el. Próbáld újra később."
        : "A hajólista nem tölthető be. Próbáld újra később.";
  retry!.hidden = false;
}

async function loadList(target: number) {
  if (!Number.isSafeInteger(target) || target < 1) return;
  page = target;
  activeRequest?.abort();
  activeRequest = new AbortController();
  const id = ++requestId;
  list!.replaceChildren();
  retry!.hidden = true;
  pagination!.hidden = true;
  status!.textContent = "A hajólista betöltése…";
  try {
    const result = await client.GET("/api/v1/vessels", {
      params: {
        query: {
          // **AZ R1-BEN CSAK A DUNA PUBLIKÁLÓDIK** (a
          // `funkcio-leiras` §1) -> **a szerkesztő a nyilvános
          // katalógust böngészi** -> **nincs terület-választó** ->
          // **a terület fixen a `duna`**.
          area: "duna",
          lang: "hu",
          q: query!.value.trim() || undefined,
          page: target,
          per_page: PER_PAGE,
        },
      },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
      signal: activeRequest.signal,
    });
    if (id !== requestId) return;
    if (!result.response.ok || !result.data) {
      showError(result.response.status);
      return;
    }
    const { data, meta } = result.data;
    if (!meta || meta.page !== target || !Array.isArray(data))
      throw new Error("Invalid vessel list response");
    const rows = document.createDocumentFragment();
    for (const item of data as ListItem[]) {
      const row = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = `${item.name} · ${item.vessel_type_name}${
        item.identifier ? ` · ${item.identifier}` : ""
      }`;
      button.addEventListener("click", () => void openEditor(item.id));
      row.append(button);
      rows.append(row);
    }
    list!.append(rows);
    hasMore = meta.has_more;
    status!.textContent = data.length ? "" : "Nincs találat.";
    pageLabel!.textContent = `Oldal ${target}`;
    previous!.disabled = target <= 1;
    next!.disabled = !hasMore || !Number.isSafeInteger(target + 1);
    pagination!.hidden = target === 1 && !hasMore;
  } catch {
    if (id === requestId) showError(0);
  }
}

async function csrfToken(): Promise<string | null> {
  const result = await client.GET("/api/admin/v1/csrf", {
    credentials: "include",
    cache: "no-store",
    referrerPolicy: "no-referrer",
  });
  if (!result.response.ok || !result.data) return null;
  const token = result.data.csrf_token;
  return typeof token === "string" && /^[A-Za-z0-9_-]{43}$/.test(token)
    ? token
    : null;
}

function renderCertificates(items: Certificate[]) {
  certificates!.replaceChildren();
  for (const item of items) {
    const row = document.createElement("li");
    const label = document.createElement("span");
    label.textContent = `${item.cert_type}${
      item.authority ? ` · ${item.authority}` : ""
    }${item.expires_at ? ` · érvényes: ${item.expires_at}` : ""}`;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "Törlés";
    remove.addEventListener("click", () => void removeCertificate(item.id));
    row.append(label, remove);
    certificates!.append(row);
  }
}

function renderOrigins(items: EditingView["origins"]) {
  origins!.replaceChildren();
  for (const item of items ?? []) {
    const row = document.createElement("li");
    row.textContent = `${item.field_name}: ${item.value_snapshot ?? "nincs érték"} (${item.origin}, ${item.observed_at})`;
    origins!.append(row);
  }
}

function renderNameFields() {
  const translation = editing?.translations[nameLang!.value];
  nameInput!.value = translation?.name ?? "";
  descriptionInput!.value = translation?.description ?? "";
}

async function openEditor(vesselId: number, message?: string) {
  const current = ++editorRequestId;
  editing = undefined;
  renderNameFields();
  editor!.hidden = false;
  editorTitle!.textContent = `Hajó #${vesselId}`;
  fieldsMessage!.textContent = message ?? "A hajó betöltése…";
  namesMessage!.textContent = "";
  certificateMessage!.textContent = "";
  photoForm!.reset();
  photoMessage!.textContent = "";
  renderPhotoSlots([]);
  try {
    const result = await client.GET("/api/admin/v1/vessels/{vessel_id}", {
      params: { path: { vessel_id: vesselId } },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (current !== editorRequestId) return;
    if (!result.response.ok || !result.data) {
      fieldsMessage!.textContent =
        result.response.status === 401
          ? "Érvényes szerkesztői munkamenet szükséges; jelentkezz be."
          : "A hajó nem érhető el. Próbáld újra később.";
      return;
    }

    const view = result.data as EditingView;
    editing = view;
    await loadCategories();
    if (current !== editorRequestId) return;
    for (const name of TEXT_FIELDS) setField(name, view.fields[name] ?? null);
    for (const name of NUMBER_FIELDS) setField(name, view.fields[name] ?? null);
    setField(CATEGORY_FIELD, view.fields[CATEGORY_FIELD] ?? null);
    renderNameFields();
    renderCertificates(view.certificates ?? []);
    renderPhotoSlots(view.photos ?? []);
    renderOrigins(view.origins);
    renderChanges();
    fieldsMessage!.textContent = message ?? "";
  } catch {
    if (current === editorRequestId)
      fieldsMessage!.textContent = "A hajó nem érhető el. Próbáld újra később.";
  }
}

function readPhoto(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Cannot read photo"));
    reader.onload = () => {
      if (typeof reader.result !== "string" || !reader.result.includes(","))
        reject(new Error("Invalid photo"));
      else resolve(reader.result.slice(reader.result.indexOf(",") + 1));
    };
    reader.readAsDataURL(file);
  });
}

/** **A HÁROM HELY** (a `0039` bővítés) -> **a fő kép és a két galéria
 * helye** -> **a szerkesztő lássa, melyik helyek vannak betöltve**. */
const PHOTO_POSITION_LABELS: Record<number, string> = {
  1: "Fő kép",
  2: "Galéria kép 1",
  3: "Galéria kép 2",
};

type EditingPhoto = components["schemas"]["VesselPhotoInfo"];

function renderPhotoSlots(photos: readonly EditingPhoto[]): void {
  const rows = document.createDocumentFragment();
  for (const position of [1, 2, 3]) {
    const item = document.createElement("li");
    const label = document.createElement("span");
    label.textContent = PHOTO_POSITION_LABELS[position] ?? `${position}. hely`;
    const photo = photos.find((entry) => entry.position === position);
    if (photo) {
      const source = document.createElement("span");
      source.textContent = ` — ${photo.source}`;
      item.append(label, source);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.dataset.photoRemove = String(position);
      remove.textContent = "Törlés";
      item.append(remove);
    } else {
      const empty = document.createElement("span");
      empty.textContent = " — üres hely";
      item.append(label, empty);
    }
    rows.append(item);
  }
  photoSlots!.replaceChildren(rows);
}

async function removePhoto(position: number): Promise<void> {
  if (!editing) return;
  const vesselId = editing.id;
  photoMessage!.textContent = "A kép eltávolítása…";
  try {
    const token = await csrfToken();
    if (!token) throw new Error("Missing CSRF token");
    const result = await client.DELETE(
      "/api/admin/v1/vessels/{vessel_id}/photos/{position}",
      {
        params: { path: { vessel_id: vesselId, position } },
        headers: { "X-CSRF-Token": token },
        credentials: "include",
        cache: "no-store",
        referrerPolicy: "no-referrer",
      },
    );
    if (editing?.id !== vesselId) return;
    photoMessage!.textContent = result.response.ok
      ? "A képet eltávolítottuk."
      : result.response.status === 404
        ? "Ehhez a helyhez nincs kép."
        : "A kép nem távolítható el. Ellenőrizd a munkamenetet, majd próbáld újra.";
    if (result.response.ok) await refreshPhotos(vesselId);
  } catch (error) {
    console.error("Photo removal failed", error);
    if (editing?.id === vesselId)
      photoMessage!.textContent =
        "A kép nem távolítható el. Próbáld újra később.";
  }
}

/** **A HELYEK FRISSITESE** -> **a feltöltés után a lista aktualis**. */
async function refreshPhotos(vesselId: number): Promise<void> {
  const result = await client.GET("/api/admin/v1/vessels/{vessel_id}", {
    params: { path: { vessel_id: vesselId } },
    credentials: "include",
    cache: "no-store",
    referrerPolicy: "no-referrer",
  });
  if (!result.response.ok || !result.data || editing?.id !== vesselId) return;
  const view = result.data as EditingView;
  renderPhotoSlots(view.photos ?? []);
}

photoSlots.addEventListener("click", (event) => {
  const button = (event.target as Element | null)?.closest<HTMLElement>(
    "[data-photo-remove]",
  );
  if (!button) return;
  const position = Number(button.dataset.photoRemove);
  if (!Number.isInteger(position)) return;
  event.preventDefault();
  void removePhoto(position);
});

photoForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!editing) return;
  const vesselId = editing.id;
  const form = new FormData(photoForm!);
  const file = form.get("photo");
  const source = form.get("source");
  const rights = form.get("rights");
  const position = Number(photoPosition!.value);
  if (
    !(file instanceof File) ||
    !file.size ||
    file.size > 5_000_000 ||
    typeof source !== "string" ||
    !source.trim() ||
    typeof rights !== "string" ||
    !rights.trim() ||
    !Number.isInteger(position) ||
    position < 1 ||
    position > 3
  ) {
    photoMessage!.textContent =
      "Adj meg egy legfeljebb 5 MB-os képet, forrást és felhasználási jogot.";
    return;
  }
  photoMessage!.textContent = "A kép feltöltése…";
  try {
    const token = await csrfToken();
    if (!token) throw new Error("Missing CSRF token");
    const content = await readPhoto(file);
    const result = await client.PUT(
      "/api/admin/v1/vessels/{vessel_id}/photos/{position}",
      {
        params: { path: { vessel_id: vesselId, position } },
        body: { content, source, rights },
        headers: { "X-CSRF-Token": token },
        credentials: "include",
        cache: "no-store",
        referrerPolicy: "no-referrer",
      },
    );
    if (editing?.id !== vesselId) return;
    if (!result.response.ok) {
      photoMessage!.textContent =
        result.response.status === 422
          ? "A kép formátuma vagy a megadott adatok érvénytelenek."
          : "A kép nem tölthető fel. Ellenőrizd a munkamenetet, majd próbáld újra.";
      return;
    }
    photoForm!.reset();
    photoMessage!.textContent = "A kép mentése sikerült.";
    await refreshPhotos(vesselId);
  } catch (error) {
    console.error("Photo upload failed", error);
    if (editing?.id === vesselId)
      photoMessage!.textContent =
        "A kép nem tölthető fel. Próbáld újra később.";
  }
});

/** A mentés előtti változások listája (a panel előnézete). */
function renderChanges() {
  if (!editing) return;
  const rows = document.createDocumentFragment();
  let count = 0;
  for (const name of [...TEXT_FIELDS, CATEGORY_FIELD, ...NUMBER_FIELDS]) {
    const current = currentValue(name);
    const original = editing.fields[name] ?? null;
    const before = original === null ? "nincs érték" : String(original);
    const after = current === null ? "nincs érték" : String(current);
    if (before === after) continue;
    count++;
    const row = document.createElement("li");
    row.textContent = `${name}: ${before} → ${after}`;
    rows.append(row);
  }
  changes!.replaceChildren(rows);
  changesEmpty!.hidden = count > 0;
}

/** A mezok aktualis erteke a formbol (a tipus szerint). */
function currentValue(name: string): string | null {
  return fieldValue(name);
}

async function saveFields() {
  if (!editing) return;
  // **AZ ELVALT KIJELOLES** -> **a hajot a token-keres ELOTT rogzitjuk**
  // -> **a mezoertek a kivalasztott hajora mennek** (nem a token-keres
  // alatt megnyitott masik hajora) -> **a `removePhoto` mintaja**.
  const vesselId = editing.id;
  const body: Record<string, string | number | boolean | null> = {};
  for (const name of TEXT_FIELDS) body[name] = fieldValue(name);
  body[CATEGORY_FIELD] = fieldValue(CATEGORY_FIELD);
  for (const name of NUMBER_FIELDS) {
    const value = fieldValue(name);
    body[name] = value === null ? null : Number(value);
  }
  // **A MENTES ALLAPOT A TOKEN-KERES ELOTT** -> **a masik hajo
  // megnyitasa atirja** -> **nem marad felulozott allapot a panelen**.
  fieldsMessage!.textContent = "A mezők mentése…";
  const token = await csrfToken();
  if (!token) {
    fieldsMessage!.textContent = "A biztonsági token nem érhető el.";
    return;
  }
  try {
    const result = await client.PATCH("/api/admin/v1/vessels/{vessel_id}", {
      params: {
        path: { vessel_id: vesselId },
        header: { "X-CSRF-Token": token },
      },
      body: body as never,
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    // **A MASIK HAJO NYITVA MARADT** -> **a panelt nem frissitjuk**
    // (de a mentes a kivalasztott hajora ment).
    if (editing?.id !== vesselId) return;
    if (result.response.status !== 204) {
      fieldsMessage!.textContent =
        result.response.status === 422
          ? "A mező értéke nem megfelelő."
          : "A mezők mentése nem sikerült. Próbáld újra.";
      return;
    }
    await openEditor(vesselId, "A mezők elmentve.");
  } catch {
    fieldsMessage!.textContent = "A mezők mentése nem sikerült. Próbáld újra.";
  }
}

async function saveNames() {
  if (!editing) return;
  const vesselId = editing.id;
  const current = editorRequestId;
  const lang = nameLang!.value;
  const original = editing.translations[lang];
  const name = nameInput!.value.trim();
  const description = descriptionInput!.value.trim() || null;
  const body: components["schemas"]["VesselTranslationUpdate"] = { lang };
  if (name && name !== original?.name) body.name = name;
  if (description !== (original?.description ?? null))
    body.description = description;
  if (body.name === undefined && body.description === undefined) {
    namesMessage!.textContent = "Nincs menthető változás.";
    return;
  }
  namesMessage!.textContent = "Mentés…";
  try {
    const token = await csrfToken();
    if (current !== editorRequestId) return;
    if (!token) {
      namesMessage!.textContent = "A biztonsági token nem érhető el.";
      return;
    }
    const result = await client.PATCH(
      "/api/admin/v1/vessels/{vessel_id}/i18n",
      {
        params: {
          path: { vessel_id: vesselId },
        },
        body,
        headers: { "X-CSRF-Token": token },
        credentials: "include",
        cache: "no-store",
        referrerPolicy: "no-referrer",
      },
    );
    if (current !== editorRequestId) return;
    if (result.response.status !== 204) {
      namesMessage!.textContent =
        result.response.status === 422
          ? "A fordítás nem megfelelő."
          : "A mentés nem sikerült. Próbáld újra.";
      return;
    }
    await openEditor(vesselId);
    if (current + 1 === editorRequestId)
      namesMessage!.textContent = "A módosítás elmentve.";
  } catch (error) {
    console.error("Vessel translation save failed", error);
    if (current === editorRequestId)
      namesMessage!.textContent = "A mentés nem sikerült. Próbáld újra.";
  }
}

async function addCertificate() {
  if (!editing) return;
  // **AZ ELVALT KIJELOLES** -> **a hajot a token-keres ELOTT rogzitjuk**
  // -> **az engedely a kivalasztott hajora kerul** (nem a token-keres
  // alatt megnyitott masik hajora) -> **a `removePhoto` mintaja**.
  const vesselId = editing.id;
  const typeInput =
    certificateForm!.querySelector<HTMLInputElement>('[name="cert_type"]');
  const authorityInput =
    certificateForm!.querySelector<HTMLInputElement>('[name="authority"]');
  const certType = typeInput!.value.trim();
  const authority = authorityInput!.value.trim() || null;
  if (!certType) {
    certificateMessage!.textContent = "Az engedély típusa hiányzik.";
    return;
  }
  // **A MENTES ALLAPOT A TOKEN-KERES ELOTT** -> **a masik hajo
  // megnyitasa atirja** -> **nem marad felulozott allapot a panelen**.
  certificateMessage!.textContent = "Az engedély mentése…";
  const token = await csrfToken();
  if (!token) {
    certificateMessage!.textContent = "A biztonsági token nem érhető el.";
    return;
  }
  try {
    const result = await client.POST(
      "/api/admin/v1/vessels/{vessel_id}/certificates",
      {
        params: {
          path: { vessel_id: vesselId },
          header: { "X-CSRF-Token": token },
        },
        body: {
          cert_type: certType,
          authority,
        },
        credentials: "include",
        cache: "no-store",
        referrerPolicy: "no-referrer",
      },
    );
    // **A MASIK HAJO NYITVA MARADT** -> **a panelt nem frissitjuk**.
    if (editing?.id !== vesselId) return;
    if (result.response.status !== 204) {
      certificateMessage!.textContent = "Az engedély mentése nem sikerült.";
      return;
    }
    typeInput!.value = "";
    await openEditor(vesselId);
    certificateMessage!.textContent = "Az engedély elmentve.";
  } catch {
    certificateMessage!.textContent = "Az engedély mentése nem sikerült.";
  }
}

async function removeCertificate(certId: number) {
  if (!editing) return;
  // **AZ ELVALT KIJELOLES** -> **a hajot a token-keres ELOTT rogzitjuk**
  // -> **a torles a kivalasztott hajrol megy**.
  const vesselId = editing.id;
  const token = await csrfToken();
  if (!token) {
    certificateMessage!.textContent = "A biztonsági token nem érhető el.";
    return;
  }
  certificateMessage!.textContent = "Az engedély törlése…";
  try {
    const result = await client.DELETE(
      "/api/admin/v1/vessels/{vessel_id}/certificates/{cert_id}",
      {
        params: {
          path: { vessel_id: vesselId, cert_id: certId },
          header: { "X-CSRF-Token": token },
        },
        credentials: "include",
        cache: "no-store",
        referrerPolicy: "no-referrer",
      },
    );
    // **A MASIK HAJO NYITVA MARADT** -> **a panelt nem frissitjuk**.
    if (editing?.id !== vesselId) return;
    if (result.response.status !== 204) {
      certificateMessage!.textContent = "Az engedély törlése nem sikerült.";
      return;
    }
    await openEditor(vesselId);
    certificateMessage!.textContent = "Az engedély törölve.";
  } catch {
    certificateMessage!.textContent = "Az engedély törlése nem sikerült.";
  }
}

filter.addEventListener("submit", (event) => {
  event.preventDefault();
  void loadList(1);
});
retry.addEventListener("click", () => void loadList(page));
previous.addEventListener("click", () => {
  if (page > 1) void loadList(page - 1);
});
next.addEventListener("click", () => {
  if (hasMore && Number.isSafeInteger(page + 1)) void loadList(page + 1);
});
fieldsForm.addEventListener("input", () => renderChanges());
fieldsForm.addEventListener("change", () => renderChanges());
fieldsForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void saveFields();
});
nameLang.addEventListener("change", renderNameFields);
namesForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void saveNames();
});
certificateForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void addCertificate();
});
window.addEventListener("pagehide", () => {
  requestId++;
  activeRequest?.abort();
});
void loadList(1);
