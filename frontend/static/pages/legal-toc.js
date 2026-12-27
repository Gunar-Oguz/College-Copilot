// privacy.html and terms.html: contents list behaviour (moved out of the HTML so the CSP needs no unsafe-inline).
// Phones: the contents list starts closed so the text comes first.
if (window.matchMedia("(max-width: 959px)").matches) document.querySelector(".toc-box").open = false;
// Wide screens: the list is always open, so its title is a label, not a toggle (no tab stop, Enter can't close it).
(function () {
  var wide = window.matchMedia("(min-width: 960px)");
  var summary = document.getElementById("toc-title");
  function sync() {
    if (wide.matches) { summary.setAttribute("tabindex", "-1"); document.querySelector(".toc-box").open = true; }
    else summary.removeAttribute("tabindex");
  }
  summary.addEventListener("click", function (event) { if (wide.matches) event.preventDefault(); });
  wide.addEventListener("change", sync);
  sync();
})();
