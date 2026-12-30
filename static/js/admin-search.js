function searchKey(text) {
  return text.trim().toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/\s+/g, " ");
}

function enableSubscriptionSearch(field) {
  const input = field.querySelector("input");
  const section = field.closest("#suscripciones");
  const total = section.querySelector(".heading-count");
  const groups = [...section.querySelectorAll('[role="tab"]')].map(tab => {
    const panel = document.getElementById(tab.getAttribute("aria-controls"));
    const rows = [...panel.querySelectorAll("[data-customer-name]")].map(row => ({
      row, name: searchKey(row.dataset.customerName),
    }));
    return {
      tab, panel, rows, badge: tab.querySelector("span"),
      table: panel.querySelector(".table-wrap"), empty: panel.querySelector("[data-filter-empty]"),
    };
  });

  function filter() {
    const query = searchKey(input.value);
    let matches = 0;
    let firstMatch;
    let currentHasMatches = false;
    for (const {tab, panel, rows, badge, table, empty} of groups) {
      if (!rows.length) continue;
      let count = 0;
      for (const {row, name} of rows) {
        row.hidden = !name.includes(query);
        if (!row.hidden) count++;
      }
      table.hidden = count === 0;
      empty.hidden = count > 0;
      badge.textContent = count;
      matches += count;
      if (count && !firstMatch) firstMatch = tab;
      if (count && !panel.hidden) currentHasMatches = true;
    }
    total.textContent = matches;
    if (firstMatch && !currentHasMatches) firstMatch.click();
  }

  input.addEventListener("input", filter);
  // Reveal a filtered-out row before following a link from the client directory.
  for (const link of document.querySelectorAll(".service-link")) {
    link.addEventListener("click", () => {
      if (document.getElementById(link.hash.slice(1))?.hidden) {
        input.value = "";
        filter();
      }
    });
  }
  field.hidden = false;
  if (input.value) filter();
}

function enableSuggestions(field) {
  const input = field.querySelector("input");
  const select = field.querySelector("select");
  const source = select || input.list;
  if (!source?.options?.length) return;
  const options = [...source.options].map(option => {
    const label = select ? option.text : option.value;
    return {label, value: option.value, key: searchKey(label)};
  });

  const list = document.createElement("ul");
  list.id = input.id + "-suggestions";
  list.setAttribute("role", "listbox");
  list.setAttribute("aria-label", select ? "Clientes" : "Correos guardados");
  list.hidden = true;
  field.append(list);
  input.removeAttribute("list");
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-controls", list.id);
  input.setAttribute("aria-expanded", "false");
  if (select) {
    // Keep the original select as the only submitted customer_id.
    select.closest("label").hidden = true;
    input.closest("label").hidden = false;
    input.value = select.value ? select.selectedOptions[0].text : "";
  }

  let active = -1;
  function close() {
    active = -1;
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }

  function choose(option) {
    if (select) {
      select.value = option.value;
      input.value = option.value ? option.label : "";
      input.setCustomValidity("");
    } else {
      input.value = option.value;
      input.dispatchEvent(new Event("change", {bubbles: true}));
    }
    close();
  }

  function show() {
    close();
    const query = select?.value ? "" : searchKey(input.value);
    list.replaceChildren();
    for (const option of options) {
      if (!option.key.includes(query)) continue;
      const item = document.createElement("li");
      item.id = list.id + "-" + list.children.length;
      item.setAttribute("role", "option");
      item.setAttribute("aria-selected", "false");
      item.textContent = option.label;
      item.addEventListener("click", () => choose(option));
      list.append(item);
    }
    if (!list.children.length) {
      if (!select) return;
      const empty = document.createElement("li");
      empty.textContent = "No hay clientes que coincidan.";
      empty.setAttribute("role", "option");
      empty.setAttribute("aria-disabled", "true");
      list.append(empty);
    }
    list.hidden = false;
    list.scrollTop = 0;
    input.setAttribute("aria-expanded", "true");
  }

  list.addEventListener("mousedown", event => event.preventDefault());
  input.addEventListener("blur", close);
  input.addEventListener("focus", () => {
    if (select?.value) input.select();
    show();
  });
  input.addEventListener("click", () => { if (list.hidden) show(); });
  input.addEventListener("input", () => {
    if (select) {
      select.value = "";
      input.setCustomValidity(input.value.trim() ? "Elige un cliente de la lista o borra la búsqueda." : "");
    }
    show();
  });
  input.addEventListener("keydown", event => {
    if (event.isComposing) return;
    if (event.key === "Escape" && !list.hidden) {
      event.preventDefault();
      close();
    } else if (event.key === "Enter" && !list.hidden) {
      const onlyCustomer = select && input.value.trim() && list.children.length === 1 &&
        !list.children[0].hasAttribute("aria-disabled");
      if (active >= 0 || onlyCustomer) {
        event.preventDefault();
        list.children[active >= 0 ? active : 0].click();
      }
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (list.hidden) show();
      const items = list.children;
      if (list.hidden || items[0].hasAttribute("aria-disabled")) return;
      if (active >= 0) items[active].setAttribute("aria-selected", "false");
      if (event.key === "ArrowDown") active = (active + 1) % items.length;
      else active = active <= 0 ? items.length - 1 : active - 1;
      items[active].setAttribute("aria-selected", "true");
      input.setAttribute("aria-activedescendant", items[active].id);
      items[active].scrollIntoView({block: "nearest"});
    }
  });
}

for (const field of document.querySelectorAll(".subscription-search")) enableSubscriptionSearch(field);
for (const field of document.querySelectorAll(".suggestion-field")) enableSuggestions(field);
