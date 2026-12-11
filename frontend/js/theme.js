// Dark and light theme. The choice is kept in localStorage; a blocked storage must not break the page.

const KEY = "siems-theme";

function saved() {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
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
