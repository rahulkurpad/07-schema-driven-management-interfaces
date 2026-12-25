// Page-side instrumentation shared by both generator pages. Counts trusted (browser-generated) events and records runtime errors.
export function installHarness() {
  const h = { events: {}, trusted: 0, untrusted: 0, pageErrors: [], consoleErrors: 0, submit: null, last: null };
  for (const t of ["keydown", "input", "change", "click", "mousedown", "focusin"]) {
    window.addEventListener(t, (e) => {
      h.events[t] = (h.events[t] || 0) + 1;
      if (e.isTrusted) h.trusted++; else h.untrusted++;
    }, true);
  }
  window.addEventListener("error", (e) => h.pageErrors.push(String(e.message || e.error || "error").slice(0, 300)));
  window.addEventListener("unhandledrejection", (e) => h.pageErrors.push(String(e.reason && e.reason.message || e.reason).slice(0, 300)));
  const ce = console.error.bind(console);
  console.error = (...a) => { h.consoleErrors++; ce(...a); };
  window.__h = h;
  window.__resetCounters = () => { h.events = {}; h.trusted = 0; h.untrusted = 0; };
  return h;
}
