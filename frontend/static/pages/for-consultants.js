// for-consultants.html: sign-in state, live plan numbers and prices (auth.js), and a note while payments are off
// (the in-app trial still works then).
window.onPlanChanged = function (plan) {
  var note = document.getElementById("pay-soon");
  if (note) note.hidden = !(plan && plan.payments_enabled === false);
};
initAuth();
