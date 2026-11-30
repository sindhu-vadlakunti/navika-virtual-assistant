/** @param {HTMLElement} element */
export function createLogger(element) {
  return (message, kind = "") => {
    const line = document.createElement("div");
    line.className = `line${kind ? ` ${kind}` : ""}`;
    line.textContent = `[${new Date().toLocaleTimeString()}] ${message}`;
    element.append(line);
    element.scrollTop = element.scrollHeight;
    console.log(message);
    document.dispatchEvent(new CustomEvent("quest-screen-cast:log", { detail: { message, kind } }));
  };
}
