/* Resolve the saved/system theme before styles and body can paint. */
(function () {
  "use strict";
  var theme;
  try { theme = window.localStorage.getItem("uutistenlukija-theme"); } catch (_) {}
  if (theme !== "light" && theme !== "dark") {
    theme = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  document.documentElement.setAttribute("data-theme", theme);
  document.documentElement.style.colorScheme = theme;
})();
