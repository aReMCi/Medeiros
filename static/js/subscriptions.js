// Use calendar components so the browser's timezone cannot shift a date by a day.
function expirationDate(start, months) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(start) || !/^\d+$/.test(months) || Number(months) < 1) return null;
  const [year, month, day] = start.split("-").map(Number);
  if (year < 1000 || month < 1 || month > 12 || day < 1 || day > new Date(Date.UTC(year, month, 0)).getUTCDate()) return null;
  const target = new Date(Date.UTC(year, month + Number(months), 0));
  if (!Number.isFinite(target.getTime()) || target.getUTCFullYear() > 9999) return null;
  const pad = value => String(value).padStart(2, "0");
  return [pad(Math.min(day, target.getUTCDate())), pad(target.getUTCMonth() + 1), target.getUTCFullYear()].join("/");
}

for (const form of document.querySelectorAll("form[data-subscription]")) {
  const start = form.elements.start_date;
  const months = form.elements.months_paid;
  const output = form.querySelector("output");
  const original = output.textContent;
  const optional = !start.required;
  const choices = [...form.querySelectorAll('input[name="providers"]')];
  const account = form.querySelector("[data-account-input]");
  const provider = form.elements.provider;
  const accountValues = new Map();
  let previous = provider?.value;

  function validateUsername(input) {
    const username = input.value.trim();
    input.setCustomValidity(!username || username.includes("@") ? "Ingresa el usuario de Flujo TV." : "");
  }

  function update() {
    if (choices.length) {
      const addresses = new Set();
      for (const choice of choices) {
        const input = document.getElementById(choice.getAttribute("aria-controls"));
        input.closest(".service-account").hidden = !choice.checked;
        input.disabled = !choice.checked;
        input.required = choice.checked;
        input.setCustomValidity("");
        if (!choice.checked) continue;
        if (input.type === "text") {
          validateUsername(input);
          continue;
        }
        const address = input.value.trim().toLowerCase();
        if (address && addresses.has(address)) input.setCustomValidity("Usa un correo distinto para cada servicio.");
        if (address) addresses.add(address);
      }
      const count = choices.filter(input => input.checked).length;
      choices[0].setCustomValidity(count ? "" : "Selecciona al menos una cuenta.");
      form.querySelector("button[type=submit]").textContent =
        count > 1 ? "Guardar " + count + " suscripciones" : "Guardar suscripción";
    }
    if (account) {
      if (provider.value !== previous) {
        accountValues.set(previous, account.value);
        previous = provider.value;
        const flujo = previous === "Flujo TV";
        form.querySelector("[data-account-label]").textContent = flujo ? "Usuario de Flujo TV" : "Correo de la cuenta";
        account.name = flujo ? "account_username" : "account_email";
        account.type = flujo ? "text" : "email";
        account.placeholder = flujo ? "Nombre de usuario" : "cuenta@ejemplo.com";
        account.maxLength = flujo ? 120 : 254;
        account.value = accountValues.get(previous) || "";
      }
      if (account.type === "text") validateUsername(account);
      else account.setCustomValidity("");
    }
    if (optional) {
      start.required = Boolean(months.value);
      months.required = Boolean(start.value);
    }
    const expiry = expirationDate(start.value, months.value);
    months.setCustomValidity(start.value && months.value && !expiry ? "Revisa los meses pagados y la fecha de inicio." : "");
    output.value = expiry || (optional && !start.value && !months.value ? original : "Sin calcular");
  }

  form.addEventListener("input", update);
  form.addEventListener("change", update);
  update();
}
