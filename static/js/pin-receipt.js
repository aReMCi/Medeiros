const issuedPin = document.getElementById("issued-pin");
const copyPin = document.getElementById("copy-pin");
const copyStatus = document.getElementById("pin-copy-status");

function readPin() {
  const value = issuedPin.textContent.trim();
  return /^[0-9]{6}$/.test(value) ? value : "";
}

function showMessage(message) {
  copyStatus.textContent = message;
  copyStatus.hidden = !message;
}

function hidePin() {
  issuedPin.textContent = "••••••";
  copyPin.hidden = true;
  showMessage("El PIN ya no está disponible. Si necesitas otro, usa «Restablecer PIN» en Clientes.");
}

if (!readPin()) hidePin();
else if (navigator.clipboard?.writeText) copyPin.hidden = false;
else showMessage("Selecciona los seis dígitos y usa la opción Copiar de tu dispositivo.");

copyPin.addEventListener("click", async () => {
  const value = readPin();
  if (!value) return hidePin();
  copyPin.disabled = true;
  copyPin.textContent = "Copiar PIN";
  showMessage("");
  try {
    await navigator.clipboard.writeText(value);
    if (readPin() === value) copyPin.textContent = "PIN copiado";
  } catch {
    if (!readPin()) return;
    showMessage("El navegador no pudo copiar el PIN. Selecciona los seis dígitos y usa la opción Copiar.");
    window.getSelection()?.selectAllChildren(issuedPin);
  } finally {
    copyPin.disabled = false;
  }
});

// Clear the receipt even when the browser keeps the page in its back/forward cache.
window.addEventListener("pagehide", hidePin);
