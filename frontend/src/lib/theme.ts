export type ThemePref = "dark" | "light" | "system";
const KEY = "zenith-theme";
let mql: MediaQueryList | null = null;

function resolve(pref: ThemePref): "dark" | "light" {
  if (pref === "system") return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  return pref;
}

/** Applies and caches the theme. The server copy (preferences.theme) is the source of truth once signed in. */
export function applyTheme(pref: ThemePref, reducedMotion = false) {
  localStorage.setItem(KEY, pref);
  const set = () => document.documentElement.classList.toggle("dark", resolve(pref) === "dark");
  set();
  document.documentElement.classList.toggle("reduce-motion", reducedMotion);
  mql?.removeEventListener("change", set);
  if (pref === "system") {
    mql = window.matchMedia("(prefers-color-scheme: light)");
    mql.addEventListener("change", set);
  }
}

export function initialTheme() {
  const saved = (localStorage.getItem(KEY) as ThemePref | null) ?? "dark";
  applyTheme(saved);
}

export function currentThemePref(): ThemePref {
  return (localStorage.getItem(KEY) as ThemePref | null) ?? "dark";
}
