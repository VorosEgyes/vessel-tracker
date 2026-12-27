import { createApiClient } from "@vessel-tracker/api-client";

const CSRF_TOKEN = /^[A-Za-z0-9_-]{43}$/;

export type EditorRole = "editor" | "admin";

export type EditorSession = {
  csrfToken: string;
  passwordChangeRequired: boolean;
  email: string | null;
  role: EditorRole;
};

export type EditorSessionState = {
  session: EditorSession | null;
  status: number;
};

export function editorApi(baseUrl: string) {
  return createApiClient({
    baseUrl: baseUrl || location.origin,
  });
}

/**
 * Read the session-bound CSRF token for an editor write request. The status is
 * returned so callers can distinguish an unavailable session from an invalid
 * token.
 */
export async function readCsrfToken(
  client: ReturnType<typeof editorApi>,
  signal?: AbortSignal,
): Promise<{ token: string | null; status: number }> {
  const result = await readCsrfResponse(client, signal);
  if (!result.response.ok || !result.data)
    return { token: null, status: result.response.status };
  const token = result.data.csrf_token;
  return {
    token: validCsrfToken(token) ? token : null,
    status: result.response.status,
  };
}

function readCsrfResponse(
  client: ReturnType<typeof editorApi>,
  signal?: AbortSignal,
) {
  return client.GET("/api/admin/v1/csrf", {
    credentials: "include",
    cache: "no-store",
    referrerPolicy: "no-referrer",
    signal,
  });
}

function validCsrfToken(token: unknown): token is string {
  return typeof token === "string" && CSRF_TOKEN.test(token);
}

const ORIGIN_LABELS: Record<string, string> = {
  ais: "AIS",
  operator_claimed: "Üzemeltetői állítás",
  official: "Hivatalos",
  editorial: "Szerkesztői",
};

export function editorOriginLabel(origin: string): string {
  return Object.hasOwn(ORIGIN_LABELS, origin) ? ORIGIN_LABELS[origin]! : origin;
}

function validRole(role: unknown): role is EditorRole {
  return role === "editor" || role === "admin";
}

function parseSession(
  data: Awaited<ReturnType<typeof readCsrfResponse>>["data"],
): EditorSession | null {
  if (!data) return null;
  const token = data.csrf_token;
  if (!validCsrfToken(token)) return null;
  if (!validRole(data.role)) return null;
  return {
    csrfToken: token,
    passwordChangeRequired: data.password_change_required === true,
    email: typeof data.email === "string" ? data.email : null,
    role: data.role,
  };
}

/**
 * Read the session-bound CSRF token. The endpoint also reports whether the
 * account still owes the mandatory password change and which account is
 * signed in.
 */
export async function readEditorSessionState(
  client: ReturnType<typeof editorApi>,
  signal?: AbortSignal,
): Promise<EditorSessionState> {
  const result = await readCsrfResponse(client, signal);
  if (!result.response.ok || !result.data)
    return { session: null, status: result.response.status };
  return { session: parseSession(result.data), status: result.response.status };
}

export async function readEditorSession(
  client: ReturnType<typeof editorApi>,
  signal?: AbortSignal,
): Promise<EditorSession | null> {
  return (await readEditorSessionState(client, signal)).session;
}

/**
 * The login endpoint reads its own request body, so it has no request schema
 * in the OpenAPI contract and is called directly.
 */
export async function postLogin(
  baseUrl: string,
  email: string,
  password: string,
): Promise<number> {
  const response = await fetch(
    `${(baseUrl || location.origin).replace(/\/+$/, "")}/api/admin/v1/login`,
    {
      method: "POST",
      credentials: "include",
      cache: "no-store",
      referrerPolicy: "no-referrer",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    },
  );
  return response.status;
}

export function editorErrorMessage(code: number): string {
  if (code === 401) return "Az e-mail-cím vagy a jelszó nem helyes.";
  if (code === 403) return "A művelet nincs engedélyezve.";
  if (code === 413) return "A megadott adatok túl hosszúak.";
  if (code === 422) return "A megadott adatok formátuma nem helyes.";
  if (code === 429) return "Túl sok próbálkozás érkezett. Próbáld újra később.";
  if (code === 503) return "A szerkesztői felület jelenleg nem érhető el.";
  return "A művelet nem sikerült. Próbáld újra később.";
}
