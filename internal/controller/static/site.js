(() => {
  "use strict";
  const root = new URL(document.currentScript.src).pathname.replace(/\/assets\/site\.js$/, "");
  const $ = (id) => document.getElementById(id);
  const icons = {
    calendar: '<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M16 3v4M8 3v4M3 11h18M8 15h2m4 0h2m-8 3h2"/>',
    pin: '<path d="M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/>',
    settings: '<path d="m9 3-1 3-3 1-2 4 2 2v4l4 2 3-1 3 1 4-2v-4l2-2-2-4-3-1-1-3Z"/><circle cx="12" cy="11" r="3"/>',
    logout: '<path d="M10 5H5v14h5m5-4 4-3-4-3m-7 3h11"/>',
    search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    close: '<path d="m6 6 12 12M6 18 18 6"/>',
    refresh: '<path d="M20 7v5h-5M4 17v-5h5m-4-4a8 8 0 0 1 13-3l2 3M4 16l2 3a8 8 0 0 0 13-3"/>',
    building: '<path d="M3 21h18M5 21V7l7-4 7 4v14M9 10h1m4 0h1m-6 4h1m4 0h1m-5 7v-4h4v4"/>',
    trash: '<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/>',
    edit: '<path d="m14 5 5 5M4 20l5-1L21 7a2 2 0 0 0-5-5L4 14v6Z"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    alert: '<path d="m10 4-8 14a2 2 0 0 0 2 3h16a2 2 0 0 0 2-3L14 4a2 2 0 0 0-4 0Z"/><path d="M12 9v4m0 4h.01"/>',
  };
  const icon = (name) => '<svg viewBox="0 0 24 24" aria-hidden="true">' + (icons[name] || icons.calendar) + '</svg>';
  const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[char]));
  document.querySelectorAll("[data-icon]").forEach((el) => { el.innerHTML = icon(el.dataset.icon); });
  const statuses = {draft: "Черновик", published: "Опубликовано", cancelled: "Отменено", finished: "Завершено"};
  const fields = {email: "Почта", password: "Пароль", full_name: "Имя", title: "Название", name: "Название", address: "Адрес", starts_at: "Начало", ends_at: "Окончание", price: "Цена", venue_id: "Площадка"};
  const pageSize = 12;
  const credentials = createSession(root, () => signOut(true));
  let cursors = [null];
  let user = null, generation = 0, mode = "login";
  let view = "events", page = 0, items = [], hasMore = false, listRevision = 0;
  let venuesCache = null, editorContext = null, saving = false, confirmContext = null, confirming = false, toastTimer;
  const admin = () => user?.role === "admin";

  function messageFor(data, status) {
    const error = data?.error || {};
    if (status === 429) return "Слишком много запросов. Повторите через минуту.";
    if (status === 403) return "Это действие недоступно вашему аккаунту.";
    if (status >= 500) return "Сервис временно недоступен. Попробуйте ещё раз немного позже.";
    const translations = {
      "invalid email or password": "Неверная почта или пароль.",
      "email is already registered": "Эта почта уже зарегистрирована. Перейдите ко входу.",
      "already exists": "Запись с такими данными уже существует.",
      "resource already exists": "Запись с такими данными уже существует.",
      "venue not found": "Площадка не найдена. Обновите список и выберите другую.",
      "event not found": "Мероприятие не найдено. Возможно, оно уже удалено.",
      "record already exists": "Запись с такими данными уже существует.",
      "unique value already exists": "Запись уже существует. Если место занято, выберите другое.",
      "operation conflicts with related data": "Нельзя удалить запись: с ней связаны другие данные.",
      "input violates a database constraint": "Проверьте введённые данные: они нарушают ограничения базы.",
    };
    if (error.details?.length) return error.details.map((item) => (fields[item.field] || item.field) + ": " + ({
      "Field required": "обязательное поле", "must not be blank": "поле не должно быть пустым",
      "must be later than starts_at": "окончание должно быть позже начала",
    }[item.issue] || item.issue)).join("\n");
    return translations[error.message] || error.message || "Не удалось выполнить действие.";
  }

  async function api(path, {method = "GET", body, authenticated = true, bearer, headers} = {}) {
    const currentGeneration = generation;
    const key = bearer || (authenticated ? await credentials.get() : null);
    let response;
    try {
      response = await fetch(root + "/api/v1" + path, {
        method, cache: "no-store", credentials: "omit",
        headers: {...(body ? {"Content-Type":"application/json"} : {}), ...(key ? {Authorization:"Bearer " + key} : {})},
        ...(body ? {body:JSON.stringify(body)} : {}),
      });
    } catch { throw new Error("Нет соединения с сервером. Проверьте подключение и повторите попытку."); }
    if (currentGeneration !== generation) throw new Error("Сеанс завершён.");
    if (response.status === 401 && authenticated && !bearer) {
      signOut(true);
      throw new Error("Войдите в аккаунт заново.");
    }
    const data = response.status === 204 ? null : await response.json();
    if (!response.ok) throw new Error(messageFor(data, response.status));
    if (headers) headers.next = response.headers.get("X-Next-Cursor");
    return data;
  }

  function resetAuth() {
    $("session-form").reset();
    for (const input of $("session-form").querySelectorAll("input")) input.value = "";
    $("session-error").textContent = "";
  }
  function setMode(next) {
    mode = next;
    resetAuth();
    const signup = mode === "register";
    $("signup-name-field").hidden = !signup;
    $("signup-name").required = signup;
    $("session-password").minLength = signup ? 8 : 1;
    $("password-help").hidden = !signup;
    $("auth-heading").textContent = signup ? "Начнём с знакомства" : "С возвращением";
    $("auth-description").textContent = signup ? "Создайте аккаунт и запланируйте первое событие." : "Войдите, чтобы продолжить работу с мероприятиями.";
    $("session-submit").textContent = signup ? "Создать аккаунт" : "Войти в кабинет";
    $("signin-tab").setAttribute("aria-pressed", String(!signup));
    $("signup-tab").setAttribute("aria-pressed", String(signup));
  }
  async function signOut(expired = false) {
    ++generation;
    user = null; venuesCache = null; items = [];

    resetAuth();
    $("items").replaceChildren();
    $("editor-fields").replaceChildren();
    $("profile-name").textContent = "";
    $("workspace").hidden = true;
    history.replaceState(null, "", root + "/" + (expired ? "#/expired" : "#/login"));
    await credentials.close();
    location.reload();
  }
  function toast(text) {
    clearTimeout(toastTimer);
    $("toast").textContent = text;
    $("toast").hidden = false;
    toastTimer = setTimeout(() => { $("toast").hidden = true; }, 4500);
  }
  function alertPage(text = "") {
    $("page-alert").textContent = text;
    $("page-alert").hidden = !text;
  }

  $("session-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!$("session-form").reportValidity()) return;
    const currentGeneration = ++generation;
    const email = $("session-email").value.trim();
    let password = $("session-password").value;
    const buttons = [$("session-submit"), $("signin-tab"), $("signup-tab")];
    buttons.forEach((button) => { button.disabled = true; });
    $("session-error").textContent = "";
    try {
      if (mode === "register") await api("/auth/register", {method:"POST", authenticated:false, body:{email, password, full_name:$("signup-name").value.trim()}});
      const session = await api("/auth/login", {method:"POST", authenticated:false, body:{email, password}});
      const profile = await api("/auth/me", {authenticated:false, bearer:session.access_token});
      if (currentGeneration !== generation) return;
      credentials.save(session); user = profile;
      resetAuth();
      $("welcome").hidden = true;
      $("workspace").hidden = false;
      $("profile-name").textContent = user.full_name;
      $("profile-name").title = user.email;
      $("profile-role").textContent = admin() ? "Администратор" : "Личный аккаунт";
      $("profile-avatar").textContent = user.full_name.split(/\s+/).slice(0, 2).map((part) => part[0] || "").join("").toUpperCase();
      $("admin-navigation").hidden = !admin();
      $("events-nav-label").textContent = admin() ? "Все мероприятия" : "Мои мероприятия";

      history.replaceState(null, "", root + "/#/events");
      route();
    } catch (error) {
      if (currentGeneration === generation) $("session-error").textContent = error.message;
    } finally {
      password = "";
      $("session-password").value = "";
      buttons.forEach((button) => { button.disabled = false; });
    }
  });

  async function allVenues() {
    if (venuesCache) return venuesCache;
    const result = [];
    const headers = {};
    do {
      const batch = await api("/venues?limit=100" + (headers.next ? "&cursor=" + encodeURIComponent(headers.next) : ""), {headers});
      result.push(...batch);
    } while (headers.next);
    venuesCache = result;
    return result;
  }
  const venueName = (id) => venuesCache?.find((venue) => venue.id === id)?.name || "Площадка";
  const date = (value, options = {}) => new Date(value).toLocaleDateString("ru-RU", options);
  const time = (value) => new Date(value).toLocaleTimeString("ru-RU", {hour:"2-digit", minute:"2-digit"});
  const money = (value) => new Intl.NumberFormat("ru-RU", {style:"currency", currency:"RUB", maximumFractionDigits:2}).format(value);

  const sections = {
    catalog: ["Афиша", "Выберите событие и свободное место. Покупка учебная, деньги не списываются."],
    tickets: ["Мои билеты", "Здесь хранятся ваши билеты и сведения об отменах."],
    "admin/audit": ["Журнал действий", "Изменения площадок, мест, мероприятий и билетов администраторами."]
  };
  function ticketCard(item) {
    return `<article class="item-card"><div class="item-body">
      <span class="status-badge status-${item.status === "paid" ? "published" : "cancelled"}">${esc(({paid:"Оформлен", cancelled:"Отменён", reserved:"Бронь"})[item.status])}</span>
      <h2>${esc(item.title)}</h2><p>${date(item.starts_at)} · ${time(item.starts_at)}</p>
      <p>${esc(item.venue)}</p><strong>Ряд ${esc(item.row_label)} · Место ${item.seat_number}</strong>
      <p>${money(item.price_paid)}</p><small>№ ${esc(item.id)}</small></div></article>`;
  }
  function auditCard(item) {
    const action = {INSERT:"Создание", UPDATE:"Изменение", DELETE:"Удаление"}[item.action];
    const what = {venues:"площадки", events:"мероприятия", seats:"места", tickets:"билета"}[item.resource];
    const data = item.after_data || item.before_data;
    return `<article class="item-card"><div class="item-body">
      <span class="card-time">${date(item.created_at)} · ${time(item.created_at)}</span>
      <h2>${esc(action)} ${esc(what)}</h2><p>${esc(data.name || data.title || item.resource_id)}</p>
      <small>Администратор · ${esc(item.actor_id)}</small>
      <details><summary>Что изменилось</summary>
      <p>Запрос · ${esc(item.request_id)}</p>
      <pre>${esc(JSON.stringify({"До":item.before_data, "После":item.after_data}, null, 2))}</pre></details>
      </div></article>`;
  }
  function eventCard(item, index) {
    const future = new Date(item.starts_at).getTime() > Date.now();
    const cancelable = view === "events" && future && ["draft", "published"].includes(item.status);
    const deletable = future && ["draft", "cancelled"].includes(item.status);
    return `<article class="item-card event-card" data-item="${esc(item.id)}"><div class="event-cover cover-${index % 4}"><div class="date-block"><strong>${date(item.starts_at, {day:"2-digit"})}</strong><span>${date(item.starts_at, {month:"long", year:"numeric"})}</span></div><span class="cover-symbol">${icon("calendar")}</span></div><div class="item-body"><div class="card-topline"><span class="status-badge status-${esc(item.status)}">${esc(statuses[item.status] || item.status)}</span><span class="card-time">${time(item.starts_at)}</span></div><h2>${esc(item.title)}</h2><p class="card-meta">${icon("pin")}${esc(venueName(item.venue_id))}</p><div class="card-price">${money(item.price)}<span>стоимость</span></div><div class="card-actions"><button class="button quiet" type="button" data-action="details" data-id="${esc(item.id)}">Подробнее</button>${view === "catalog" ? `<button class="button primary" data-action="buy" data-id="${esc(item.id)}">Выбрать место</button>` : ""}${future && item.status === "draft" ? `<button class="button primary" data-action="publish" data-id="${esc(item.id)}">Опубликовать</button>` : ""}${cancelable ? `<button class="button quiet" type="button" data-action="cancel-event" data-id="${esc(item.id)}">Отменить</button>` : ""}${deletable ? `<button class="icon-button delete-button" type="button" data-action="delete-event" data-id="${esc(item.id)}" aria-label="Удалить мероприятие «${esc(item.title)}»">${icon("trash")}</button>` : ""}</div></div></article>`;
  }
  function venueCard(item) {
    const manage = view === "admin/venues" && admin();
    return `<article class="item-card venue-card" data-item="${esc(item.id)}"><div class="venue-cover"><span class="venue-symbol">${icon("building")}</span></div><div class="item-body"><div class="venue-label">Площадка для мероприятий</div><h2>${esc(item.name)}</h2><p class="card-meta">${icon("pin")}${esc(item.address)}</p><div class="card-actions">${manage ? `<button class="button quiet" data-action="row" data-id="${esc(item.id)}">Добавить ряд</button><button class="button quiet" type="button" data-action="edit-venue" data-id="${esc(item.id)}">${icon("edit")}Изменить</button><button class="icon-button delete-button" type="button" data-action="delete-venue" data-id="${esc(item.id)}" aria-label="Удалить площадку «${esc(item.name)}»">${icon("trash")}</button>` : `<button class="button quiet" type="button" data-action="create-here" data-id="${esc(item.id)}">Создать мероприятие</button>`}</div></div></article>`;
  }

  function renderItems() {
    const query = $("search").value.trim().toLocaleLowerCase("ru-RU");
    const visible = items.filter((item) => [item.name, item.title, item.address, item.venue, item.actor_id, item.resource, item.request_id, ["events","catalog"].includes(view) ? venueName(item.venue_id) : ""].join(" ").toLocaleLowerCase("ru-RU").includes(query));
    $("items").innerHTML = visible.map(({events:eventCard, catalog:eventCard, tickets:ticketCard, "admin/audit":auditCard})[view] || venueCard).join("");
    $("result-count").textContent = "На странице: " + visible.length;
    $("empty-state").hidden = visible.length > 0;
    $("empty-title").textContent = query ? "Ничего не найдено" : view === "events" ? "Здесь начнётся ваша история" : "Площадки скоро появятся";
    $("empty-description").textContent = query ? "Попробуйте другое название или перейдите на следующую страницу." : view === "events" ? "Создайте первое мероприятие — выберите площадку, дату и название." : admin() ? "Добавьте площадку, чтобы пользователи могли проводить на ней мероприятия." : "Администратор ещё не добавил площадки. Загляните немного позже.";
    if (!query && sections[view]) {
      $("empty-title").textContent = {catalog:"Пока нет опубликованных событий", tickets:"У вас пока нет билетов", "admin/audit":"Журнал пока пуст"}[view];
      $("empty-description").textContent = view === "tickets" ? "Выберите мероприятие в разделе «Афиша»." : sections[view][1];
    }
    $("empty-action").hidden = !!query || (view !== "events" && view !== "admin/venues");
    $("empty-action").textContent = view === "events" ? "Создать мероприятие" : "Добавить площадку";
    $("pagination").hidden = page === 0 && !hasMore;
    $("page-number").textContent = "Страница " + (page + 1);
    $("previous-page").disabled = page === 0;
    $("next-page").disabled = !hasMore;
  }
  async function loadItems() {
    const revision = ++listRevision, currentGeneration = generation;
    $("loading").hidden = false;
    $("items").replaceChildren();
    $("empty-state").hidden = true;
    $("pagination").hidden = true;
    alertPage();
    try {
      const path = view === "admin/venues" ? "venues" : view;
      const key = view === "admin/audit" ? "before" : "cursor";
      const next = page ? "&" + key + "=" + encodeURIComponent(cursors[page]) : "";
      const [batch] = await Promise.all([api("/" + path + "?limit=" + (pageSize + 1) + next),
        ...(["events","catalog"].includes(view) ? [allVenues()] : [])]);
      if (revision !== listRevision || currentGeneration !== generation) return;
      items = batch.slice(0, pageSize); hasMore = batch.length > pageSize;
      if (hasMore) {
        const last = items[items.length - 1];
        cursors[page + 1] = view === "admin/audit" ? last.id : last.created_at + "|" + last.id;
      }
      if (!items.length && page > 0) { --page; return loadItems(); }
      renderItems();
    } catch (error) {
      if (revision === listRevision && currentGeneration === generation) alertPage(error.message);
    } finally {
      if (revision === listRevision && currentGeneration === generation) $("loading").hidden = true;
    }
  }
  function route() {
    const requested = location.hash.replace(/^#\/?/, "") || (user ? "events" : "login");
    if (!user) {
      setMode(requested === "register" ? "register" : "login");
      if (requested === "expired") $("session-error").textContent = "Сеанс завершён. Войдите в аккаунт заново.";
      return;
    }
    closeEditor();
    if ($("confirmation").open) $("confirmation").close();
    ++listRevision;
    view = ["events", "venues", "admin/venues", ...Object.keys(sections)].includes(requested) ? requested : "events";
    cursors = [null]; page = 0; items = []; $("search").value = "";
    document.querySelectorAll("[data-nav]").forEach((link) => {
      link.classList.toggle("active", link.dataset.nav === view);
      if (link.dataset.nav === view) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    const events = view === "events", manage = view === "admin/venues";
    $("page-title").textContent = events ? (admin() ? "Все мероприятия" : "Мои мероприятия") : manage ? "Управление площадками" : "Площадки";
    $("page-eyebrow").textContent = events ? "ВАШИ ПЛАНЫ" : manage ? "ПАНЕЛЬ АДМИНИСТРАТОРА" : "НАЙДИТЕ СВОЁ ПРОСТРАНСТВО";
    $("page-description").textContent = events ? "Каждая идея заслуживает своего события." : manage ? "Добавляйте пространства и поддерживайте информацию в актуальном состоянии." : "Подходящее место для вашей следующей идеи.";
    $("breadcrumb").textContent = (manage ? "Администрирование / " : "Личный кабинет / ") + (events ? "Мероприятия" : "Площадки");
    $("new-item").hidden = !events && !manage;
    $("new-item-label").textContent = events ? "Создать мероприятие" : "Добавить площадку";
    $("loading").hidden = true;
    $("items").replaceChildren(); $("empty-state").hidden = true; $("pagination").hidden = true;
    $("list-toolbar").hidden = false;
    if (sections[view]) {
      const [title, description] = sections[view];
      $("page-title").textContent = title;
      $("page-description").textContent = description;
      $("page-eyebrow").textContent = view === "admin/audit" ? "АДМИНИСТРИРОВАНИЕ" : "БИЛЕТЫ";
      $("breadcrumb").textContent = "Личный кабинет / " + title;
    }
    if (view.startsWith("admin/") && !admin()) {
      $("page-title").textContent = "Доступ запрещён";
      $("page-description").textContent = "Этот раздел доступен только администратору.";
      $("new-item").hidden = true; $("list-toolbar").hidden = true;
      alertPage("403 · У вашего аккаунта нет прав на этот раздел.");
      return;
    }
    loadItems();
  }

  function closeEditor() {
    if (saving) return;
    if ($("editor").open) $("editor").close();
    $("editor-form").reset(); $("editor-fields").replaceChildren(); $("editor-error").textContent = "";
    editorContext = null;
  }
  async function openEditor(type, item = null, selectedVenue = "") {
    if (saving) return;
    closeEditor();
    const currentGeneration = generation;
    const context = {type, item}; editorContext = context;
    $("editor-error").textContent = "";
    $("save-editor").textContent = "Сохранить";
    $("save-editor").hidden = type === "details";
    $("save-editor").disabled = false;
    $("cancel-editor").textContent = type === "details" ? "Закрыть" : "Отмена";
    $("editor-eyebrow").textContent = type === "details" ? "ДЕТАЛИ СОБЫТИЯ" : type === "event" ? "НОВОЕ СОБЫТИЕ" : "ПЛОЩАДКА";
    $("editor-title").textContent = type === "details" ? item.title : type === "event" ? "Создать мероприятие" : item ? "Изменить площадку" : "Добавить площадку";
    if (type === "row" || type === "buy") {
      const buy = type === "buy";
      $("editor-eyebrow").textContent = buy ? "ВЫБОР МЕСТА" : "НОВЫЙ РЯД";
      $("editor-title").textContent = item.title || item.name;
      $("save-editor").textContent = buy ? "Купить за " + money(item.price) : "Добавить ряд";
      $("save-editor").disabled = buy;
      $("editor-fields").innerHTML = buy ? "Загрузка мест…" :
        '<label>Ряд<input name="row_label" required maxlength="10" placeholder="Например, А"></label><label>Количество мест<input name="count" required type="number" min="1" max="200" value="10"></label>';
      $("editor").showModal();
      if (!buy) return;
      try {
        const seats = await api("/events/" + item.id + "/seats");
        if (editorContext !== context) return;
        $("editor-fields").innerHTML = seats.length ?
          `<label>Свободные места<select name="seat_id" required><option value="">Выберите место</option>${seats.map(s => `<option value="${esc(s.id)}">Ряд ${esc(s.row_label)} · Место ${s.seat_number}</option>`).join("")}</select></label>
          <p class="field-help">Учебная покупка. Средства не списываются.</p>` : "Свободных мест нет.";
        $("save-editor").disabled = !seats.length;
      } catch (error) { if (editorContext === context) $("editor-fields").textContent = error.message; }
      return;
    }
    if (type === "details") {
      $("editor-fields").innerHTML = `<span class="status-badge status-${esc(item.status)}">${esc(statuses[item.status])}</span><div class="detail-grid"><div><span>Начало</span><strong>${date(item.starts_at, {day:"numeric", month:"long", year:"numeric"})}, ${time(item.starts_at)}</strong></div><div><span>Стоимость</span><strong>${money(item.price)}</strong></div><div><span>Площадка</span><strong>${esc(venueName(item.venue_id))}</strong></div><div><span>Окончание</span><strong>${item.ends_at ? date(item.ends_at) + ", " + time(item.ends_at) : "Не указано"}</strong></div></div><p class="detail-description">${esc(item.description || "Описание пока не добавлено.")}</p>`;
    } else if (type === "venue") {
      $("editor-fields").innerHTML = `<label>Название площадки<input name="name" required maxlength="150" placeholder="Например, Концертный зал «Космос»" value="${esc(item?.name || "")}"></label><label>Адрес<input name="address" required maxlength="255" placeholder="Город, улица, дом" value="${esc(item?.address || "")}"></label>`;
    } else {
      $("editor-fields").innerHTML = '<p class="field-help">Загружаем доступные площадки…</p>';
      $("save-editor").disabled = true;
    }
    $("editor").showModal();
    if (type !== "event") return;
    try {
      const venues = await allVenues();
      if (currentGeneration !== generation || editorContext !== context) return;
      if (!venues.length) { $("editor-fields").innerHTML = '<p class="detail-description">Пока нет доступных площадок. Администратор должен добавить хотя бы одну.</p>'; return; }
      $("editor-fields").innerHTML = `<label>Название мероприятия<input name="title" required maxlength="200" placeholder="Как будет называться ваше событие"></label><label>Площадка<select name="venue_id" required><option value="">Выберите площадку</option>${venues.map((venue) => `<option value="${esc(venue.id)}" ${venue.id === selectedVenue ? "selected" : ""}>${esc(venue.name)} · ${esc(venue.address)}</option>`).join("")}</select></label><div class="two-fields"><label>Начало<input name="starts_at" type="datetime-local" required></label><label>Окончание · необязательно<input name="ends_at" type="datetime-local"></label></div><p class="field-help">Время по часовому поясу вашего устройства.</p><label>Стоимость, ₽<input name="price" type="number" required min="0" max="99999999.99" step="0.01" placeholder="0.00"></label><label>Описание · необязательно<textarea name="description" placeholder="Расскажите, что ждёт участников"></textarea></label>`;
      $("save-editor").disabled = false;
    } catch (error) { if (editorContext === context) $("editor-error").textContent = error.message; }
  }
  $("editor-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (saving || !editorContext || editorContext.type === "details" || !$("editor-form").reportValidity()) return;
    saving = true;
    const context = editorContext, currentGeneration = generation;
    const values = Object.fromEntries(new FormData($("editor-form")));
    $("editor-error").textContent = "";
    [$("save-editor"), $("cancel-editor"), $("close-editor")].forEach((button) => { button.disabled = true; });
    try {
      if (context.type === "row" || context.type === "buy") {
        const buy = context.type === "buy";
        const path = buy ? "/events/" + context.item.id + "/tickets" : "/venues/" + context.item.id + "/seats";
        await api(path, {method:"POST", body:buy ? {seat_id:values.seat_id} : {row_label:values.row_label, count:Number(values.count)}});
        saving = false;
        closeEditor();
        toast(buy ? "Билет оформлен" : "Ряд добавлен");
        if (buy) location.hash = "/tickets";
        return;
      }
      if (context.type === "venue") {
        if (!admin()) throw new Error("Это действие доступно только администратору.");
        await api("/venues" + (context.item ? "/" + encodeURIComponent(context.item.id) : ""), {method:context.item ? "PUT" : "POST", body:{name:values.name, address:values.address}});
        venuesCache = null;
      } else {
        const body = {title:values.title, venue_id:values.venue_id, starts_at:new Date(values.starts_at).toISOString(), price:Number(values.price)};
        if (values.ends_at) body.ends_at = new Date(values.ends_at).toISOString();
        if (values.description.trim()) body.description = values.description.trim();
        await api("/events", {method:"POST", body});
      }
      if (currentGeneration !== generation) return;
      saving = false;
      closeEditor();
      if (!context.item) page = 0;
      toast(context.type === "event" ? "Мероприятие создано" : context.item ? "Площадка обновлена" : "Площадка добавлена");
      await loadItems();
    } catch (error) { if (currentGeneration === generation) $("editor-error").textContent = error.message; }
    finally {
      saving = false;
      [$("save-editor"), $("cancel-editor"), $("close-editor")].forEach((button) => { button.disabled = false; });
    }
  });
  function confirmAction(action, item) {
    confirmContext = {action, item};
    const cancel = action === "cancel-event";
    $("confirmation-title").textContent = cancel ? "Отменить мероприятие?" : action === "delete-event" ? "Удалить мероприятие?" : "Удалить площадку?";
    $("confirmation-text").textContent = "«" + (item.title || item.name) + "». " + (cancel ? "Оно останется в списке со статусом «Отменено»." : "Это действие нельзя отменить.");
    $("accept-confirmation").textContent = cancel ? "Отменить мероприятие" : "Удалить";
    if (action === "publish") {
      $("confirmation-title").textContent = "Опубликовать мероприятие?";
      $("confirmation-text").textContent = "«" + item.title + "» появится в афише. Для продажи добавьте места на площадке.";
      $("accept-confirmation").textContent = "Опубликовать";
    }
    $("confirmation-error").textContent = "";
    $("confirmation").showModal();
  }
  $("accept-confirmation").addEventListener("click", async () => {
    if (confirming || !confirmContext) return;
    confirming = true;
    const {action, item} = confirmContext, currentGeneration = generation;
    $("accept-confirmation").disabled = $("dismiss-confirmation").disabled = true;
    try {
      const cancel = action === "cancel-event";
      await api((action === "delete-venue" ? "/venues/" : "/events/") + encodeURIComponent(item.id) + (cancel ? "/cancel" : action === "publish" ? "/publish" : ""), {method:cancel || action === "publish" ? "POST" : "DELETE"});
      if (currentGeneration !== generation) return;
      if (action === "delete-venue") venuesCache = null;
      $("confirmation").close(); confirmContext = null;
      toast(action === "publish" ? "Мероприятие опубликовано" : cancel ? "Мероприятие отменено" : "Запись удалена");
      await loadItems();
    } catch (error) { if (currentGeneration === generation) $("confirmation-error").textContent = error.message; }
    finally { confirming = false; $("accept-confirmation").disabled = $("dismiss-confirmation").disabled = false; }
  });
  $("items").addEventListener("click", (event) => {
    const button = event.target.closest("[data-action]");
    if (!button) return;
    const item = items.find((value) => value.id === button.dataset.id);
    if (!item) return;
    const action = button.dataset.action;
    if (action === "buy" || action === "row") openEditor(action, item);
    else if (action === "publish") confirmAction(action, item);
    else if (action === "details") openEditor("details", item);
    else if (action === "create-here") openEditor("event", null, item.id);
    else if (action === "edit-venue" && admin()) openEditor("venue", item);
    else if (["delete-venue", "delete-event", "cancel-event"].includes(action)) confirmAction(action, item);
  });
  const createItem = () => openEditor(view === "admin/venues" && admin() ? "venue" : "event");
  $("new-item").addEventListener("click", createItem);
  $("empty-action").addEventListener("click", createItem);
  $("search").addEventListener("input", renderItems);
  $("refresh").addEventListener("click", () => { venuesCache = null; loadItems(); });
  $("previous-page").addEventListener("click", () => { if (page > 0) { --page; $("search").value = ""; loadItems(); } });
  $("next-page").addEventListener("click", () => { if (hasMore) { ++page; $("search").value = ""; loadItems(); } });
  $("close-editor").addEventListener("click", closeEditor);
  $("cancel-editor").addEventListener("click", closeEditor);
  $("editor").addEventListener("cancel", (event) => { event.preventDefault(); closeEditor(); });
  $("dismiss-confirmation").addEventListener("click", () => { if (!confirming) { $("confirmation").close(); confirmContext = null; } });
  $("confirmation").addEventListener("cancel", (event) => { if (confirming) event.preventDefault(); else confirmContext = null; });
  $("signin-tab").addEventListener("click", () => { if (location.hash === "#/login") setMode("login"); else location.hash = "/login"; });
  $("signup-tab").addEventListener("click", () => { if (location.hash === "#/register") setMode("register"); else location.hash = "/register"; });
  $("signout").addEventListener("click", () => signOut());
  window.addEventListener("hashchange", route);
  window.addEventListener("pageshow", (event) => { if (event.persisted) signOut(); });
  route();
})();
