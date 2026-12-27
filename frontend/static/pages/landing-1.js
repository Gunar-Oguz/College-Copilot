// landing.html: page script (moved out of the HTML so the CSP needs no 'unsafe-inline').
// Signed-in visitors (or ones just back from Google / an email link) go straight to the chat.
(function () {
  try {
    var params = new URLSearchParams(location.search);
    var signedIn = Object.keys(localStorage).some(function (key) {
      return /^sb-.+-auth-token$/.test(key) && localStorage.getItem(key);
    });
    if (signedIn || params.has("code")) location.replace("/chat" + location.search + location.hash);
  } catch (e) { /* storage blocked: show the landing page */ }
})();
