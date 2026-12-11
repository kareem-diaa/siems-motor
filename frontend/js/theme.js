// Dark and light theme. The choice is kept in localStorage; a blocked storage must not break the page.

const KEY = "siems-theme";

function saved() {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

/** Fired on window after the theme changed, so charts can pick up the new colours. */
export const THEME_EVENT = "siems-theme";

export function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  window.dispatchEvent(new Event(THEME_EVENT));
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    // storage blocked: the theme just resets on reload
  }
}

export function initTheme(button) {
  document.documentElement.dataset.theme = saved() === "light" ? "light" : "dark";
  button.addEventListener("click", () => {
    setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
  });
}
