import {
  editorApi,
  editorErrorMessage,
  postLogin,
  readEditorSession,
} from "../lib/editor-session";

const root = document.querySelector<HTMLElement>("#editor-login");
const form = document.querySelector<HTMLFormElement>("#editor-login-form");
const email = document.querySelector<HTMLInputElement>("#editor-login-email");
const password = document.querySelector<HTMLInputElement>(
  "#editor-login-password",
);
const status = document.querySelector<HTMLElement>("#editor-login-status");
const submit = document.querySelector<HTMLButtonElement>(
  "#editor-login-submit",
);
if (!root || !form || !email || !password || !status || !submit)
  throw new Error("Editor login page is incomplete");

const client = editorApi(root.dataset.apiBase || "");
if (new URLSearchParams(location.search).get("allapot") === "megvaltozott")
  status.textContent = "A jelszó megváltozott. Jelentkezz be újra.";

// **A GOMB A SCRIPt BETOLTESE UTAN EGYENKENT EGYEDUL** ->
// **a HTML `disabled` attribute miatt a natív bekuldés nem tortenhat
// meg** (a `method="post"` miatt a jelszo nem a URL-be menne).
submit.disabled = false;

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!form.reportValidity()) return;
  submit.disabled = true;
  status.textContent = "Bejelentkezés folyamatban…";
  try {
    const code = await postLogin(
      root.dataset.apiBase || "",
      email.value,
      password.value,
    );
    if (code !== 204) {
      status.textContent = editorErrorMessage(code);
      return;
    }
    const session = await readEditorSession(client);
    if (!session) {
      status.textContent =
        "A szerkesztői munkamenet nem állítható be. Próbáld újra.";
      return;
    }
    location.href = session.passwordChangeRequired
      ? "/szerkeszto/jelszocsere/"
      : "/szerkeszto/visszajelzesek/";
  } catch {
    status.textContent = editorErrorMessage(0);
  } finally {
    submit.disabled = false;
  }
});
