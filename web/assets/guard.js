// Discourages casual inspection of the NAVIKA pages: blocks the right-click
// menu and the usual developer-tools / view-source shortcuts.
// This is a deterrent only. Page code is always sent to the browser and can
// still be read (browser menu, view-source:, other tools); NAVIKA's real
// protection is on the server (sign-in, role checks, no secrets in the page).
// The same rules are inlined in the launcher's start-up page (SplashServer.cs).
(function () {
  // Text boxes keep their menu so people can still copy, paste and spell-check.
  const editable = el => el && el.closest && el.closest("input, textarea, [contenteditable=''], [contenteditable='true']");
  document.addEventListener("contextmenu", event => {
    if (!editable(event.target)) event.preventDefault();
  }, true);
  document.addEventListener("keydown", event => {
    const key = (event.key || "").toLowerCase();
    const ctrl = event.ctrlKey || event.metaKey;
    const blocked = key === "f12"
      || (ctrl && event.shiftKey && ["i", "j", "c", "k"].includes(key)) // developer tools
      || (ctrl && event.altKey && ["i", "j", "c"].includes(key))        // developer tools (macOS)
      || (ctrl && !event.shiftKey && key === "u");                       // view page source
    if (blocked) { event.preventDefault(); event.stopPropagation(); }
  }, true);
})();
