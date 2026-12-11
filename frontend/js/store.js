// Shared live state: the latest reading, short history for sparklines, and server health.

const HISTORY = 120;

export const store = {
  health: null, // /api/health
  latest: null, // last WebSocket "reading" message
  silent: true, // true until data arrives and again when it stops
  history: {}, // key -> last values (readings and derived)
  listeners: new Set(),
};

let timer = null;

/** Listeners are called at most every 250 ms, even at ×60 simulator speed. */
function schedule() {
  if (timer) return;
  timer = setTimeout(() => {
    timer = null;
    for (const fn of store.listeners) fn(store);
  }, 250);
}

export function subscribe(fn) {
  store.listeners.add(fn);
  return () => store.listeners.delete(fn);
}

export function pushReading(message) {
  store.latest = message;
  store.silent = false;
  const values = { ...message.reading, ...message.derived };
  for (const [key, value] of Object.entries(values)) {
    const list = (store.history[key] ??= []);
    list.push(typeof value === "number" ? value : null);
    if (list.length > HISTORY) list.shift();
  }
  schedule();
}

export function setSilent() {
  store.silent = true;
  schedule();
}

export function setHealth(health) {
  store.health = health;
  schedule();
}

/** The claim to show on live numbers: "—" when nothing is arriving. */
export function liveClaim() {
  return store.silent || !store.latest ? null : store.latest.claim;
}
