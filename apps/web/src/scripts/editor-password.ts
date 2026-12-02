import {
  editorApi,
  editorErrorMessage,
  readEditorSession,
} from "../lib/editor-session";

const root = document.querySelector<HTMLElement>("#editor-password");
const form = document.querySelector<HTMLFormElement>("#editor-password-form");
const current = document.querySelector<HTMLInputElement>(
  "#editor-password-current",
);
const next = document.querySelector<HTMLInputElement>("#editor-password-new");
const confirm = document.querySelector<HTMLInputElement>(
  "#editor-password-confirm",
);
const status = document.querySelector<HTMLElement>("#editor-password-status");
const submit = document.querySelector<HTMLButtonElement>(
  "#editor-password-submit",
);
if (!root || !form || !current || !next || !confirm || !status || !submit)
  throw new Error("Editor password page is incomplete");

const client = editorApi(root.dataset.apiBase || "");

// **A GOMB A SCRIPt BETOLTESE UTAN EGYENKENT EGYEDUL** ->
// **a HTML `disabled` attribute miatt a natív bekuldés nem tortenhat
// meg** (a `method="post"` miatt a jelszo nem a URL-be menne).
submit.disabled = false;

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!form.reportValidity()) return;
  if (next.value !== confirm.value) {
    status.textContent = "Az új jelszó kétszer nem egyezik.";
    return;
  }
  submit.disabled = true;
  status.textContent = "A jelszócsere folyamatban…";
  try {
    const session = await readEditorSession(client);
    if (!session) {
      status.textContent =
        "Nincs érvényes szerkesztői munkamenet. Jelentkezz be újra.";
      return;
    }
    const result = await client.POST("/api/admin/v1/password-change", {
      params: { header: { "X-CSRF-Token": session.csrfToken } },
      body: { current_password: current.value, new_password: next.value },
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (result.response.status === 204) {
      // The change revokes the session, so the editor has to sign in again.
      location.href = "/szerkeszto/bejelentkezes/?allapot=megvaltozott";
      return;
    }
    status.textContent = editorErrorMessage(result.response.status);
  } catch {
    status.textContent = editorErrorMessage(0);
  } finally {
    submit.disabled = false;
  }
});
