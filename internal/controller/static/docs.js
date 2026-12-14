(() => {
  "use strict";

  const root = document.body.dataset.rootPath || "";
  const byId = (id) => document.getElementById(id);
  const form = byId("auth-form");
  const message = byId("auth-message");
  let mode = "login";
  let token = null;
  let profile = null;
  const credentials = createSession(root, () => leaveSession(true));
  let generation = 0;
  let schema;

  function showMessage(text, error = false) {
    message.textContent = text;
    message.classList.toggle("error", error);
  }

  function resetFields() {
    form.reset();
    for (const input of form.querySelectorAll("input")) input.value = "";
  }

  function setMode(next) {
    mode = next;
    resetFields();
    showMessage("");
    const registering = mode === "register";
    byId("auth-title").textContent = registering ? "Регистрация" : "Вход в аккаунт";
    byId("name-field").hidden = !registering;
    byId("full-name").required = registering;
    byId("password").minLength = registering ? 8 : 1;
    byId("submit-auth").textContent = registering ? "Зарегистрироваться и войти" : "Войти";
    byId("login-tab").setAttribute("aria-pressed", String(!registering));
    byId("register-tab").setAttribute("aria-pressed", String(registering));
  }

  async function leaveSession(expired = false) {
    ++generation;
    token = null;
    profile = null;
    await credentials.close();
    resetFields();
    // Drop the entire Swagger/React state, including editors, responses and in-flight views.
    byId("swagger-ui").replaceChildren();
    byId("account-name").textContent = "";
    byId("account").hidden = true;
    history.replaceState(null, "", root + "/docs" + (expired ? "#expired" : "#login"));
    location.reload();
  }

  function visibleSchema() {
    const result = JSON.parse(JSON.stringify(schema));
    for (const [path, item] of Object.entries(result.paths)) {
      if (path.startsWith("/api/v1/auth/") && !path.endsWith("/me")) {
        delete result.paths[path];
        continue;
      }
      for (const [method, operation] of Object.entries(item)) {
        if (!["get", "post", "put", "patch", "delete", "head", "options", "trace"].includes(method)) continue;
        const security = operation.security ?? result.security ?? [];
        if ((!profile && security.length) ||
            (operation["x-required-role"] && operation["x-required-role"] !== profile?.role)) {
          delete item[method];
        }
      }
      if (!Object.keys(item).some((key) => /^(get|post|put|patch|delete|head|options|trace)$/.test(key))) {
        delete result.paths[path];
      }
    }
    return result;
  }

  function renderApi() {
    if (!schema) return;
    if (!window.SwaggerUIBundle) {
      byId("api-message").textContent = "Не удалось загрузить Swagger UI. Проверьте соединение и обновите страницу.";
      return;
    }
    const currentGeneration = generation;
    const mount = document.createElement("div");
    byId("swagger-ui").replaceChildren(mount);
    SwaggerUIBundle({
      spec: visibleSchema(),
      domNode: mount,
      deepLinking: true,
      persistAuthorization: false,
      validatorUrl: null,
      defaultModelsExpandDepth: -1,
      displayRequestDuration: true,
      // The generated curl example must not expose the injected bearer token.
      showMutatedRequest: false,
      supportedSubmitMethods: ["get", "post", "put", "patch", "delete"],
      async requestInterceptor(request) {
        if (currentGeneration !== generation) throw new Error("Сеанс завершён");
        const url = new URL(request.url, location.href);
        if (url.origin !== location.origin || !url.pathname.startsWith(root + "/api/v1/")) {
          throw new Error("Запрос разрешён только к API текущего сервера");
        }
        request.headers = request.headers || {};
        if (token) {
          request.headers.Authorization = "Bearer " + await credentials.get();
        }
        return request;
      },
      responseInterceptor(response) {
        if (currentGeneration !== generation) throw new Error("Сеанс завершён");
        if (response.status === 401) leaveSession(true);
        return response;
      },
    });
  }

  async function api(path, body, bearer) {
    const response = await fetch(root + "/api/v1/auth/" + path, {
      method: body ? "POST" : "GET",
      headers: {
        ...(body ? {"Content-Type": "application/json"} : {}),
        ...(bearer ? {Authorization: "Bearer " + bearer} : {}),
      },
      ...(body ? {body: JSON.stringify(body)} : {}),
      cache: "no-store",
      credentials: "omit",
    });
    const data = await response.json();
    if (!response.ok) {
      const translations = {
        "invalid email or password": "Неверная почта или пароль.",
        "email is already registered": "Эта почта уже зарегистрирована. Перейдите ко входу.",
        "invalid or expired token": "Сеанс завершён. Войдите заново.",
      };
      const error = data.error || {};
      const details = (error.details || []).map((item) => item.field + ": " + item.issue).join("; ");
      throw new Error(translations[error.message] || details || error.message || "Не удалось выполнить запрос.");
    }
    return data;
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    const attempt = ++generation;
    const email = byId("email").value.trim();
    let password = byId("password").value;
    const fullName = byId("full-name").value.trim();
    const buttons = [...document.querySelectorAll(".auth-tabs button, #submit-auth")];
    buttons.forEach((button) => { button.disabled = true; });
    showMessage("Выполняется вход…");
    try {
      if (mode === "register") {
        await api("register", {email, password, full_name: fullName});
      }
      const session = await api("login", {email, password});
      const current = await api("me", null, session.access_token);
      if (attempt !== generation) return;
      token = session.access_token;
      profile = current;
      credentials.save(session);
      resetFields();
      showMessage("");
      byId("auth-panel").hidden = true;
      byId("account").hidden = false;
      byId("session-note").hidden = false;
      byId("account-name").textContent = current.full_name + " · " + current.email;
      byId("account-role").textContent = current.role === "admin" ? "Администратор" : "Пользователь";

      history.replaceState(null, "", root + "/docs");
      renderApi();
    } catch (error) {
      if (attempt === generation) {
        showMessage(error.message || "Нет соединения с сервером.", true);
        renderApi();
      }
    } finally {
      password = "";
      byId("password").value = "";
      buttons.forEach((button) => { button.disabled = false; });
    }
  });

  byId("login-tab").addEventListener("click", () => setMode("login"));
  byId("register-tab").addEventListener("click", () => setMode("register"));
  byId("logout").addEventListener("click", () => leaveSession());
  window.addEventListener("pageshow", (event) => {
    // Returning via browser history must not restore a signed-out page from BFCache.
    if (event.persisted) leaveSession();
  });

  setMode(location.hash === "#register" ? "register" : "login");
  if (location.hash === "#expired") showMessage("Сеанс завершён. Войдите в аккаунт заново.");
  fetch(root + "/openapi.json", {cache: "no-store"})
    .then((response) => {
      if (!response.ok) throw new Error("Не удалось загрузить описание API.");
      return response.json();
    })
    .then((data) => { schema = data; renderApi(); })
    .catch(() => { byId("api-message").textContent = "Не удалось загрузить описание API. Обновите страницу."; });
})();
