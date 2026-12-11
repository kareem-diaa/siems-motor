// REST helpers. Errors carry the server's message, so the UI can show it.

async function request(path, options = {}) {
  const init = { method: options.method ?? "GET", headers: {} };
  if (options.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(options.body);
  }
  const response = await fetch(path, init);
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const text = typeof detail === "string" ? detail : JSON.stringify(detail ?? response.statusText);
    throw new Error(text);
  }
  return data;
}

export const api = {
  get: (path, params) => request(params ? `${path}?${new URLSearchParams(params)}` : path),
  post: (path, body) => request(path, { method: "POST", body: body ?? {} }),
  del: (path) => request(path, { method: "DELETE" }),
};
