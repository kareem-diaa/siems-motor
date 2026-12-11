// Live readings over WebSocket, with automatic reconnect.

const RETRY_MS = 1000;
const STALE_MS = 3000;

/** Calls onReading(message) for every reading and onSilence() when data stops arriving. */
export function connectLive({ onReading, onSilence }) {
  let staleTimer;

  function open() {
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    const socket = new WebSocket(`${scheme}://${location.host}/ws/live`);
    socket.onmessage = (event) => {
      clearTimeout(staleTimer);
      staleTimer = setTimeout(onSilence, STALE_MS);
      onReading(JSON.parse(event.data));
    };
    socket.onclose = () => {
      clearTimeout(staleTimer);
      onSilence();
      setTimeout(open, RETRY_MS);
    };
  }

  open();
}
