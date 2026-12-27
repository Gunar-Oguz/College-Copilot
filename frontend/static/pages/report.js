// report.html: page script (moved out of the HTML so the CSP needs no 'unsafe-inline').
document.getElementById("print-report")?.addEventListener("click", () => window.print());
