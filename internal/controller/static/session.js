// Each tab owns its credentials in memory. Concurrent requests share one rotation.
function createSession(root, expired) {
  let access, refresh, renewAt, pending, closed = false;
  function save(data) {
    access = data.access_token;
    refresh = data.refresh_token;
    renewAt = Date.now() + data.expires_in * 850;
  }
  async function post(action) {
    return fetch(root + "/api/v1/auth/" + action, {
      method: "POST", cache: "no-store", credentials: "omit", keepalive: true,
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({refresh_token: refresh})
    });
  }
  async function rotate() {
    const response = await post("refresh");
    if (!response.ok) {
      if (response.status === 401) expired();
      throw new Error("Не удалось обновить сеанс. Повторите попытку.");
    }
    save(await response.json());
  }
  return {
    save,
    async get() {
      if (Date.now() >= renewAt) {
        pending ??= rotate().finally(() => { pending = null; });
        await pending;
      }
      if (closed) throw new Error("Сеанс завершён");
      return access;
    },
    async close() {
      closed = true;
      if (pending) await pending.catch(() => {});
      if (refresh) await post("logout").catch(() => {});
      access = refresh = null;
    }
  };
}
