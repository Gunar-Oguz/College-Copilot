// for-consultants.html: sign-in state, live plan numbers and prices (auth.js), the founding price from the server,
// and "Notify me when paid plans open" while payments are off (the in-app trial still works then).
window.onPlanChanged = function (plan) {
  var note = document.getElementById("pay-soon");
  if (note) note.hidden = !(plan && plan.payments_enabled === false && plan.can_purchase !== false);
  var founding = document.getElementById("founding-note");
  var offer = plan && plan.founding;
  if (founding) founding.hidden = !offer;
  if (offer) {
    var months = offer.months ? " for " + offer.months + " months" : "";
    var left = Number.isInteger(offer.remaining) ? " " + offer.remaining + " of " + offer.limit + " places left." : "";
    document.getElementById("founding-text").innerHTML = "<b>" + formatMoney(offer.amount_cents, offer.currency)
      + " a month</b>" + months + ". Founding price for the first " + offer.limit + " consultants." + left;
  }
  // During the trial (or on Professional) the trial buttons open the workspace instead of offering a new trial.
  if (plan && plan.workspace && plan.workspace.allowed) {
    document.querySelectorAll('a[href="/workspace"]').forEach(function (link) {
      if (/trial/i.test(link.textContent)) link.textContent = "Open your workspace";
    });
  }
};
initAuth();
