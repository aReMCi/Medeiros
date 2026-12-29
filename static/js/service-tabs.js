for (const root of document.querySelectorAll("[data-service-tabs]")) {
  const tabs = [...root.querySelectorAll('[role="tab"]')];
  const panels = tabs.map(tab => document.getElementById(tab.getAttribute("aria-controls")));
  const fallback = Math.max(0, tabs.findIndex(tab => Number(tab.dataset.count) > 0));

  function show(index) {
    tabs.forEach((tab, i) => {
      tab.setAttribute("aria-selected", String(i === index));
      tab.tabIndex = i === index ? 0 : -1;
      panels[i].hidden = i !== index;
    });
  }

  function fromLocation() {
    const target = document.getElementById(location.hash.slice(1));
    const index = target ? panels.findIndex(panel => panel.contains(target)) : -1;
    show(index < 0 ? fallback : index);
    if (index >= 0) {
      const destination = target === panels[index] ? root : target;
      destination.scrollIntoView({block: "nearest"});
    }
  }

  tabs.forEach((tab, i) => {
    tab.addEventListener("click", event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      show(i);
      history.replaceState(null, "", tab.hash);
    });
    tab.addEventListener("keydown", event => {
      const next = {
        ArrowRight: (i + 1) % tabs.length,
        ArrowLeft: (i + tabs.length - 1) % tabs.length,
        Home: 0,
        End: tabs.length - 1,
        " ": i,
      }[event.key];
      if (!Number.isInteger(next)) return;
      event.preventDefault();
      tabs[next].focus();
      tabs[next].click();
    });
  });
  window.addEventListener("hashchange", fromLocation);
  fromLocation();
}
