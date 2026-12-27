import {
  editorApi,
  readEditorSessionState,
  type EditorSession,
} from "../lib/editor-session";

const ROLE_LABELS: Record<string, string> = {
  editor: "Szerkesztő",
  admin: "Admin",
};

const container = document.querySelector<HTMLElement>("[data-editor-session]");

if (container) {
  const identity = container.querySelector<HTMLElement>(
    "[data-editor-session-identity]",
  );
  const email = container.querySelector<HTMLElement>(
    "[data-editor-session-email]",
  );
  const role = container.querySelector<HTMLElement>(
    "[data-editor-session-role]",
  );
  const loginLink = container.querySelector<HTMLAnchorElement>(
    "[data-editor-login-link]",
  );
  const root = document.querySelector<HTMLElement>("main[data-api-base]");
  const client = editorApi(root?.dataset.apiBase || "");

  function showLogin() {
    if (identity) identity.hidden = true;
    if (loginLink) loginLink.hidden = false;
  }

  function showIdentity(session: EditorSession) {
    if (identity && email && role) {
      const label = ROLE_LABELS[session.role] ?? session.role;
      if (session.email) {
        email.textContent = session.email;
        role.textContent = label;
        role.hidden = false;
      } else {
        email.textContent = label;
        role.textContent = "";
        role.hidden = true;
      }
      identity.hidden = false;
    }
    if (loginLink) loginLink.hidden = true;
  }

  void (async () => {
    try {
      const state = await readEditorSessionState(client);
      if (state.session) {
        showIdentity(state.session);
        return;
      }
      if (state.status === 401 || state.status === 403) showLogin();
    } catch {
      // A munkamenet ellenőrzése hálózati hiba miatt nem sikerült: nem
      // mutatunk bejelentkezési linket, nehogy bejelentkezett állapotban
      // tűnjön fel.
    }
  })();
}
