import { expect, test, type Page } from "@playwright/test";

const csrfToken = "A".repeat(43);

type State = {
  loginStatus: number;
  csrfStatus: number;
  changeStatus: number;
  passwordChangeRequired: boolean;
  logins: number;
  changes: number;
  csrfHeaders: string;
  currentPassword: string;
  newPassword: string;
};

async function mockApi(page: Page, state: State) {
  await page.route(
    /\/api\/admin\/v1\/(?:login|csrf|password-change)$/,
    async (route) => {
      const request = route.request();
      const headers = {
        "Access-Control-Allow-Origin": new URL(page.url()).origin,
        "Access-Control-Allow-Credentials": "true",
        "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
        "Access-Control-Allow-Headers": "content-type, x-csrf-token",
      };
      if (request.method() === "OPTIONS") {
        await route.fulfill({ status: 204, headers });
        return;
      }
      const path = new URL(request.url()).pathname;
      if (path.endsWith("/login")) {
        state.logins++;
        await route.fulfill({ status: state.loginStatus, headers });
        return;
      }
      if (path.endsWith("/csrf")) {
        await route.fulfill({
          status: state.csrfStatus,
          headers,
          json: {
            csrf_token: csrfToken,
            password_change_required: state.passwordChangeRequired,
            email: "szerkeszto@example.test",
            role: "editor",
          },
        });
        return;
      }
      state.changes++;
      state.csrfHeaders = request.headers()["x-csrf-token"] || "";
      const body = request.postDataJSON();
      state.currentPassword = body.current_password;
      state.newPassword = body.new_password;
      await route.fulfill({ status: state.changeStatus, headers });
    },
  );
}

function state(): State {
  return {
    loginStatus: 204,
    csrfStatus: 200,
    changeStatus: 204,
    passwordChangeRequired: false,
    logins: 0,
    changes: 0,
    csrfHeaders: "",
    currentPassword: "",
    newPassword: "",
  };
}

async function signIn(page: Page) {
  await page.goto("/szerkeszto/bejelentkezes/");
  await page.locator("#editor-login-email").fill("szerkeszto@example.test");
  await page.locator("#editor-login-password").fill("a test-only password 123");
  await page.locator("#editor-login-submit").click();
}

test("a successful login opens the editor session", async ({ page }) => {
  const api = state();
  await mockApi(page, api);
  await signIn(page);
  await expect(page).toHaveURL(/\/szerkeszto\/$/);
  expect(api.logins).toBe(1);
});

test("an account that still owes a password change is routed to the change page", async ({
  page,
}) => {
  const api = state();
  api.passwordChangeRequired = true;
  await mockApi(page, api);
  await signIn(page);
  await expect(page).toHaveURL(/\/szerkeszto\/jelszocsere\/$/);
  expect(api.logins).toBe(1);
});

test("a rejected login reports the invalid credentials", async ({ page }) => {
  const api = state();
  api.loginStatus = 401;
  await mockApi(page, api);
  await signIn(page);
  await expect(page.locator("#editor-login-status")).toContainText(
    "nem helyes",
  );
  expect(api.logins).toBe(1);
  await expect(page).toHaveURL(/\/szerkeszto\/bejelentkezes\/$/);
});

test("an unavailable login is reported without a session", async ({ page }) => {
  const api = state();
  api.loginStatus = 503;
  await mockApi(page, api);
  await signIn(page);
  await expect(page.locator("#editor-login-status")).toContainText(
    "nem érhető el",
  );
  expect(api.logins).toBe(1);
});

test("the password change sends the CSRF token and returns to the login", async ({
  page,
}) => {
  const api = state();
  await mockApi(page, api);
  await page.goto("/szerkeszto/jelszocsere/");
  await page
    .locator("#editor-password-current")
    .fill("a test-only password 123");
  await page
    .locator("#editor-password-new")
    .fill("a new test-only password 456");
  await page
    .locator("#editor-password-confirm")
    .fill("a new test-only password 456");
  await page.locator("#editor-password-submit").click();
  await expect(page).toHaveURL(
    /\/szerkeszto\/bejelentkezes\/\?allapot=megvaltozott$/,
  );
  expect(api.changes).toBe(1);
  expect(api.csrfHeaders).toBe(csrfToken);
  expect(api.currentPassword).toBe("a test-only password 123");
  expect(api.newPassword).toBe("a new test-only password 456");
});

test("a mismatching confirmation is rejected before the request", async ({
  page,
}) => {
  const api = state();
  await mockApi(page, api);
  await page.goto("/szerkeszto/jelszocsere/");
  await page
    .locator("#editor-password-current")
    .fill("a test-only password 123");
  await page
    .locator("#editor-password-new")
    .fill("a new test-only password 456");
  await page
    .locator("#editor-password-confirm")
    .fill("another test-only password 789");
  await page.locator("#editor-password-submit").click();
  await expect(page.locator("#editor-password-status")).toContainText(
    "kétszer nem egyezik",
  );
  expect(api.changes).toBe(0);
});

test("a wrong current password keeps the session and reports the failure", async ({
  page,
}) => {
  const api = state();
  api.changeStatus = 401;
  await mockApi(page, api);
  await page.goto("/szerkeszto/jelszocsere/");
  await page.locator("#editor-password-current").fill("a wrong password 123");
  await page
    .locator("#editor-password-new")
    .fill("a new test-only password 456");
  await page
    .locator("#editor-password-confirm")
    .fill("a new test-only password 456");
  await page.locator("#editor-password-submit").click();
  await expect(page.locator("#editor-password-status")).toContainText(
    "nem helyes",
  );
  expect(api.changes).toBe(1);
});

test("a missing session is reported on the password page", async ({ page }) => {
  const api = state();
  api.csrfStatus = 401;
  await mockApi(page, api);
  await page.goto("/szerkeszto/jelszocsere/");
  await page
    .locator("#editor-password-current")
    .fill("a test-only password 123");
  await page
    .locator("#editor-password-new")
    .fill("a new test-only password 456");
  await page
    .locator("#editor-password-confirm")
    .fill("a new test-only password 456");
  await page.locator("#editor-password-submit").click();
  await expect(page.locator("#editor-password-status")).toContainText(
    "munkamenet",
  );
  expect(api.changes).toBe(0);
});
