// Show on the button itself that its job is done, then put it back.
function done(button, text, ms = 1100) {
  if (button.classList.contains("done")) return;
  const before = button.textContent;
  button.classList.add("done");
  button.textContent = text;
  return new Promise(resolve => setTimeout(() => {
    button.classList.remove("done");
    button.textContent = before;
    resolve();
  }, ms));
}
