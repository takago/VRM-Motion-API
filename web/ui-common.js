export const $ = (id) => document.getElementById(id);
const paths = {
  settings: "M3 7h6m4 0h8M3 17h10m4 0h4M9 4v6m8 4v6",
  user: "M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M4 21v-2q0-4 8-4t8 4v2",
  down: "M6 9l6 6 6-6",
  focus:
    "M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
  wave: "M2 12h3l3-8 4 16 4-13 3 5h3",
  folder: "M2 19V5h7l2 3h10v11z",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5",
  back: "M5 5v14M19 5 9 12l10 7z",
  play: "M6 4v16l13-8z",
  pause: "M8 5v14m8-14v14",
  loop: "M17 2l4 4-4 4M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4m14-1v2a3 3 0 0 1-3 3H3",
  spark: "M10 3q0 10 9 10-9 0-9 9 0-9-9-9 9 0 9-10M19 2v6m-3-3h6",
  scan: "M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5M2 12h20",
};
export const icon = (n) =>
  `<svg viewBox="0 0 24 24" fill="${n === "play" ? "currentColor" : "none"}" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"><path d="${paths[n]}"/></svg>`;
export function installIcons() {
  document.querySelectorAll("[data-icon]").forEach((el) => (el.innerHTML = icon(el.dataset.icon)));
}
export const msg = (s, error = false) => {
  $("message").textContent = s;
  $("message").classList.toggle("error", error);
};
