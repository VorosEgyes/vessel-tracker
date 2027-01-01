import { createApiClient, type components } from "@vessel-tracker/api-client";
import { editorOriginLabel, readCsrfToken } from "../lib/editor-session";

type Claim = components["schemas"]["ClaimSummary"];
type ClaimDetail = components["schemas"]["ClaimDetail"];

const root = document.querySelector<HTMLElement>("#editor-claims");
const status = document.querySelector<HTMLElement>("#claim-status");
const retry = document.querySelector<HTMLButtonElement>("#claim-retry");
const list = document.querySelector<HTMLUListElement>("#claim-list");
const pagination = document.querySelector<HTMLElement>("#claim-pagination");
const previous = document.querySelector<HTMLButtonElement>("#claim-previous");
const next = document.querySelector<HTMLButtonElement>("#claim-next");
const pageLabel = document.querySelector<HTMLElement>("#claim-page");
const editor = document.querySelector<HTMLElement>("#claim-editor");
const editorTitle = document.querySelector<HTMLElement>("#claim-editor-title");
const editorBody = document.querySelector<HTMLElement>("#claim-editor-body");
const approveForm = document.querySelector<HTMLFormElement>(
  "#claim-approve-form",
);
const reason = document.querySelector<HTMLTextAreaElement>("#claim-reason");
const approve = document.querySelector<HTMLButtonElement>("#claim-approve");
const reject = document.querySelector<HTMLButtonElement>("#claim-reject");
const editorMessage = document.querySelector<HTMLElement>(
  "#claim-editor-message",
);
const values = document.querySelector<HTMLUListElement>("#claim-values");
const photoSection = document.querySelector<HTMLElement>("#claim-photo");
const photoImage =
  document.querySelector<HTMLImageElement>("#claim-photo-image");
const photoMeta = document.querySelector<HTMLElement>("#claim-photo-meta");
const photoPosition = document.querySelector<HTMLSelectElement>(
  "#claim-photo-position",
);
const photoHint = document.querySelector<HTMLElement>("#claim-photo-hint");
if (
  !root ||
  !status ||
  !retry ||
  !list ||
  !pagination ||
  !previous ||
  !next ||
  !pageLabel ||
  !editor ||
  !editorTitle ||
  !editorBody ||
  !approveForm ||
  !reason ||
  !approve ||
  !reject ||
  !editorMessage ||
  !values ||
  !photoSection ||
  !photoImage ||
  !photoMeta ||
  !photoPosition ||
  !photoHint
)
  throw new Error("Editor claim page is incomplete");

const apiBase = root.dataset.apiBase || "";
const client = createApiClient({
  baseUrl: apiBase || location.origin,
});
const PER_PAGE = 50;
const VALUE_FIELDS = [
  "length_m",
  "beam_m",
  "draught_max_m",
  "passenger_capacity",
] as const;
let page = 1;
let requestId = 0;
let activeRequest: AbortController | undefined;
let current: Claim | undefined;
let currentHasPhoto = false;
let photoPreviewUrl: string | undefined;

function clearClaimPhoto() {
  currentHasPhoto = false;
  if (photoPreviewUrl) {
    URL.revokeObjectURL(photoPreviewUrl);
    photoPreviewUrl = undefined;
  }
  photoImage!.onload = null;
  photoImage!.onerror = null;
  photoImage!.removeAttribute("src");
  photoImage!.hidden = true;
  photoMeta!.textContent = "";
  photoHint!.hidden = true;
  photoHint!.textContent = "";
  photoPosition!.value = "";
  photoSection!.hidden = true;
}

async function loadClaimPhoto(claimId: number) {
  try {
    const response = await fetch(
      `${apiBase}/api/admin/v1/claims/${claimId}/photo`,
      {
        credentials: "include",
        cache: "no-store",
        referrerPolicy: "no-referrer",
      },
    );
    if (current?.id !== claimId || !currentHasPhoto) return;
    if (!response.ok) {
      photoImage!.hidden = true;
      photoMeta!.textContent = `${photoMeta!.textContent} · A kép előnézete nem érhető el.`;
      return;
    }
    const blob = await response.blob();
    if (current?.id !== claimId || !currentHasPhoto) return;
    if (photoPreviewUrl) URL.revokeObjectURL(photoPreviewUrl);
    photoPreviewUrl = URL.createObjectURL(blob);
    photoImage!.src = photoPreviewUrl;
    photoImage!.hidden = false;
  } catch {
    if (current?.id === claimId && currentHasPhoto) photoImage!.hidden = true;
  }
}

function showError(code: number) {
  status!.textContent =
    code === 401
      ? "Érvényes szerkesztői munkamenet szükséges; jelentkezz be a szerkesztői felületen."
      : code === 503
        ? "A kérelmek nem érhetők el. Próbáld újra később."
        : "A kérelmek nem tölthetők be. Próbáld újra később.";
  retry!.hidden = false;
}

async function openClaim(claim: Claim) {
  // **Minden kérelem tiszta űrlappal indul** -> **az előző kérelem
  // értékei és indoklása nem kerülhetnek át az új kérelembe.**
  approveForm!.reset();
  reason!.value = "";
  clearClaimPhoto();
  current = claim;
  editor!.hidden = false;
  editorTitle!.textContent = `${claim.sort_name} · kérelem #${claim.id}`;
  editorBody!.textContent = claim.body;
  editorMessage!.textContent = "A kérelem betöltése…";
  values!.replaceChildren();
  try {
    const result = await client.GET("/api/admin/v1/claims/{claim_id}", {
      params: { path: { claim_id: claim.id } },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    // **Csak a még kiválasztott kérelem** -> **a lassú válasz nem írja
    // felül a közben megnyitott másik kérelmet.**
    if (current?.id !== claim.id) return;
    if (!result.response.ok || !result.data) {
      editorMessage!.textContent = "A kérelem nem érhető el. Próbáld újra.";
      return;
    }
    const detail = result.data as ClaimDetail;
    const vessel = detail.vessel as Record<string, unknown>;
    const claimRecord = detail.claim as Record<string, unknown>;
    const claimed = (claimRecord.claimed_values ?? {}) as Record<
      string,
      unknown
    >;
    const hasPhoto = claimRecord.has_photo === true;
    currentHasPhoto = hasPhoto;
    if (hasPhoto) {
      photoSection!.hidden = false;
      const positions = Array.isArray(detail.photo_positions)
        ? detail.photo_positions.filter(
            (value): value is number =>
              typeof value === "number" && Number.isInteger(value),
          )
        : [];
      const free = [1, 2, 3].filter(
        (position) => !positions.includes(position),
      );
      if (free.length) {
        photoPosition!.value = String(free[0]);
        photoHint!.hidden = true;
        photoHint!.textContent = "";
      } else {
        photoPosition!.value = "";
        photoHint!.hidden = false;
        photoHint!.textContent =
          "A hajón már mindhárom képi hely foglalt; a jóváhagyás a kiválasztott helyen lévő képet lecseréli.";
      }
      const meta: string[] = [];
      if (
        typeof claimRecord.photo_source === "string" &&
        claimRecord.photo_source.trim()
      )
        meta.push(`Forrás: ${claimRecord.photo_source}`);
      if (
        typeof claimRecord.photo_rights === "string" &&
        claimRecord.photo_rights.trim()
      )
        meta.push(`Jogok: ${claimRecord.photo_rights}`);
      photoMeta!.textContent = meta.join(" · ");
      void loadClaimPhoto(claim.id);
    }
    // **Csak az ismert mezők** -> **az ismeretlen kulcs nem kerül a
    // szelektorba / az űrlapba** (a nyilvános kérelem nem tudja
    // megakadályozni a megnyitást).
    const claimedEntries = Object.entries(claimed).filter(([name]) =>
      (VALUE_FIELDS as readonly string[]).includes(name),
    );
    // **A kérelmekben megadott értékek előtöltik a jóváhagyási űrlapot.**
    for (const [name, value] of claimedEntries) {
      const input = approveForm!.querySelector<HTMLInputElement>(
        `[name="${name}"]`,
      );
      if (input && value !== null && value !== undefined)
        input.value = String(value);
    }
    const rows = document.createDocumentFragment();
    for (const field of VALUE_FIELDS) {
      const row = document.createElement("li");
      row.textContent = `${field}: ${String(vessel[field] ?? "nincs érték")}`;
      rows.append(row);
    }
    for (const [name, value] of claimedEntries) {
      const row = document.createElement("li");
      row.textContent = `Kérelem szerinti ${name}: ${String(value)}`;
      rows.append(row);
    }
    for (const origin of detail.origins) {
      const row = document.createElement("li");
      const label = editorOriginLabel(origin.origin);
      row.textContent = `${origin.field_name}: ${label}: ${origin.value_snapshot ?? "nincs érték"}`;
      rows.append(row);
    }
    values!.append(rows);
    editorMessage!.textContent = "";
  } catch {
    if (current?.id === claim.id) {
      editorMessage!.textContent = "A kérelem nem érhető el. Próbáld újra.";
    }
  }
}

async function decide(approveClaim: boolean) {
  if (!current) return;
  // **A kiválasztott kérelmet és a beküldendő adatokat a token-kérés
  // előtt rögzítjük** -> **a token-kérés közben megnyitott másik kérelem
  // nem kapja meg az elavult döntést.**
  const claimId = current.id;
  const hasPhoto = currentHasPhoto;
  const positionValue = hasPhoto ? photoPosition!.value : "";
  const decisionReason = reason!.value.trim();
  if (!decisionReason) {
    editorMessage!.textContent = "Az indoklás hiányzik.";
    return;
  }
  const body: {
    reason: string;
    values?: Record<string, string | number>;
    photo_position?: 1 | 2 | 3;
  } = {
    reason: decisionReason,
  };
  if (approveClaim) {
    const values: Record<string, string | number> = {};
    for (const field of VALUE_FIELDS) {
      const input = approveForm!.querySelector<HTMLInputElement>(
        `[name="${field}"]`,
      );
      const value = input?.value.trim() ?? "";
      if (!value) continue;
      values[field] = field === "passenger_capacity" ? Number(value) : value;
    }
    if (hasPhoto) {
      if (
        positionValue !== "1" &&
        positionValue !== "2" &&
        positionValue !== "3"
      ) {
        editorMessage!.textContent = "Válaszd ki a kép helyét.";
        return;
      }
      body.photo_position =
        positionValue === "1" ? 1 : positionValue === "2" ? 2 : 3;
      if (Object.keys(values).length) body.values = values;
    } else {
      if (!Object.keys(values).length) {
        editorMessage!.textContent = "Adj meg legalább egy mezőértéket.";
        return;
      }
      body.values = values;
    }
  }
  editorMessage!.textContent = approveClaim
    ? "A kérelem jóváhagyása…"
    : "A kérelem elutasítása…";
  try {
    const { token } = await readCsrfToken(client);
    if (current?.id !== claimId) return;
    if (!token) {
      editorMessage!.textContent = "A biztonsági token nem érhető el.";
      return;
    }
    const result = approveClaim
      ? await client.POST("/api/admin/v1/claims/{claim_id}/approve", {
          params: {
            path: { claim_id: claimId },
            header: { "X-CSRF-Token": token },
          },
          body,
          credentials: "include",
          cache: "no-store",
          referrerPolicy: "no-referrer",
        })
      : await client.POST("/api/admin/v1/claims/{claim_id}/reject", {
          params: {
            path: { claim_id: claimId },
            header: { "X-CSRF-Token": token },
          },
          body,
          credentials: "include",
          cache: "no-store",
          referrerPolicy: "no-referrer",
        });
    if (current?.id !== claimId) return;
    if (result.response.status !== 204) {
      editorMessage!.textContent =
        result.response.status === 404
          ? "A kérelem nem található."
          : result.response.status === 409
            ? "A kérelmet időközben már kezelték. Frissítsd a listát."
            : "A döntés nem sikerült. Próbáld újra.";
      return;
    }
    await loadClaims(page);
    if (current?.id === claimId) {
      if (hasPhoto) {
        clearClaimPhoto();
        photoSection!.hidden = true;
      }
      editorMessage!.textContent = approveClaim
        ? "A kérelem jóváhagyva."
        : "A kérelem elutasítva.";
    }
  } catch {
    if (current?.id === claimId) {
      editorMessage!.textContent = "A döntés nem sikerült. Próbáld újra.";
    }
  }
}

async function loadClaims(target: number) {
  if (!Number.isSafeInteger(target) || target < 1) return;
  page = target;
  activeRequest?.abort();
  activeRequest = new AbortController();
  const id = ++requestId;
  list!.replaceChildren();
  retry!.hidden = true;
  pagination!.hidden = true;
  status!.textContent = "A kérelmek betöltése…";
  try {
    const result = await client.GET("/api/admin/v1/claims", {
      params: { query: { page: target, per_page: PER_PAGE } },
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
      throw new Error("Invalid claim response");
    const rows = document.createDocumentFragment();
    for (const claim of data as Claim[]) {
      const row = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      const label =
        claim.has_photo === true
          ? claim.body
            ? `Képfeltöltés: ${claim.body}`
            : "Képfeltöltés"
          : claim.body;
      button.textContent = `#${claim.id} · ${claim.sort_name} · ${label}`;
      button.addEventListener("click", () => void openClaim(claim));
      row.append(button);
      rows.append(row);
    }
    list!.append(rows);
    status!.textContent = data.length ? "" : "Nincs nyitott kérelem.";
    pageLabel!.textContent = `Oldal ${target}`;
    previous!.disabled = target <= 1;
    next!.disabled = !meta.has_more || !Number.isSafeInteger(target + 1);
    pagination!.hidden = target === 1 && !meta.has_more;
  } catch {
    if (id === requestId) showError(0);
  }
}

approveForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void decide(true);
});
reject.addEventListener("click", () => void decide(false));
retry.addEventListener("click", () => void loadClaims(page));
previous.addEventListener("click", () => {
  if (page > 1) void loadClaims(page - 1);
});
next.addEventListener("click", () => {
  if (Number.isSafeInteger(page + 1)) void loadClaims(page + 1);
});
window.addEventListener("pagehide", () => {
  requestId++;
  activeRequest?.abort();
  clearClaimPhoto();
});
void loadClaims(1);
