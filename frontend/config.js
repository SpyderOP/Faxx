// Automatically uses local backend during local dev, and Railway backend when deployed.
// You can still override this at build time by setting FAXX_API_URL in Vercel Project Settings.
const isLocalHost = ["127.0.0.1", "localhost"].includes(window.location.hostname);

window.FAXX_CONFIG = {
  API_BASE_URL: isLocalHost
    ? "http://127.0.0.1:8000"
    : "https://faxx-production.up.railway.app",
};
