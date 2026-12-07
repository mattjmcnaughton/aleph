import { StrictMode, useEffect } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./app/app";
import "./index.css";
import { startDiagnostics } from "./lib/bug-report";

startDiagnostics();

// Each screen's code is its own file named by its hash, and a deploy replaces
// them all. A page opened before a deploy then fails to load the next screen it
// visits; reloading fetches the new build at the same URL. The timestamp stops
// a build that is genuinely missing a file from reloading in a loop.
const RELOADED_AT = "aleph:stale-build-reload";
window.addEventListener("vite:preloadError", (event) => {
  const last = Number(sessionStorage.getItem(RELOADED_AT));
  if (Date.now() - last < 10_000) return;
  event.preventDefault();
  sessionStorage.setItem(RELOADED_AT, String(Date.now()));
  window.location.reload();
});

function ServiceWorkerRegistration() {
  useEffect(() => {
    if ("serviceWorker" in navigator) {
      void navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {
        // Installation is optional; a registration failure must not block learning.
      });
    }
  }, []);
  return null;
}

const rootElement = document.getElementById("root");
if (rootElement) {
  createRoot(rootElement).render(
    <StrictMode>
      <App />
      <ServiceWorkerRegistration />
    </StrictMode>,
  );
}
