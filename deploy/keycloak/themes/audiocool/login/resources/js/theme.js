// AudioCool's sign-in pages, light or dark: dark unless the person chose otherwise with the app's
// theme button, which keeps the choice in the browser (localStorage, under ac-theme: "light",
// "dark", or "system" for the system's setting; desktop/audiocool_desktop/static/app.js). These
// pages can read it where Keycloak is at the app's own address, as behind a front that serves both;
// elsewhere they have no choice to read, and are dark. Run in the page's head, before anything is
// drawn: the stylesheet's dark colours are those of :root[data-theme="dark"], and PatternFly's are
// those of its class pf-v5-theme-dark, which keycloak.v2 would otherwise put on from the system's
// setting alone (theme.properties turns that off). It reads nothing else and fetches nothing.
(function () {
  var choice = null;
  try { choice = window.localStorage.getItem("ac-theme"); } catch (e) { /* storage turned off */ }
  var system = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  var root = document.documentElement;
  function apply() {
    var dark = choice === "light" ? false : choice === "system" ? !!(system && system.matches) : true;
    root.setAttribute("data-theme", dark ? "dark" : "light");
    if (dark) root.classList.add("pf-v5-theme-dark"); else root.classList.remove("pf-v5-theme-dark");
  }
  apply();
  if (choice === "system" && system && system.addEventListener) system.addEventListener("change", apply);
})();
