// A fejléc hamburgermenüjének kiegészítő viselkedése: a nyitást és
// a csukást a <details> natívan adja (JavaScript nélkül is működik),
// itt csak a kívülre kattintás és az Escape zárja a menüt.

function closeMenu(menu: HTMLDetailsElement) {
  if (!menu.open) return false;
  menu.open = false;
  return true;
}

for (const menu of document.querySelectorAll<HTMLDetailsElement>(
  "[data-site-menu]",
)) {
  document.addEventListener("click", (event) => {
    if (event.target instanceof Node && !menu.contains(event.target)) {
      closeMenu(menu);
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !menu.open) return;
    closeMenu(menu);
    menu.querySelector<HTMLElement>("summary")?.focus();
  });
}
