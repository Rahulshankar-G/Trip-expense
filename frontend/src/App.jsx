import { useEffect, useState } from "react";
import TripList from "./components/TripList.jsx";
import TripPage from "./components/TripPage.jsx";
import ThemeToggle from "./components/ThemeToggle.jsx";

function getTripIdFromPath() {
  const match = window.location.pathname.match(/^\/trip\/(\d+)\/?$/);
  return match ? Number(match[1]) : null;
}

export default function App() {
  const [tripId, setTripId] = useState(getTripIdFromPath);
  const [theme, setTheme] = useState(
    document.documentElement.dataset.theme === "light" ? "light" : "dark",
  );

  useEffect(() => {
    const handlePopState = () => setTripId(getTripIdFromPath());
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  function openTrip(id) {
    window.history.pushState({}, "", `/trip/${id}`);
    setTripId(id);
  }

  function goHome() {
    window.history.pushState({}, "", "/");
    setTripId(null);
  }

  function toggleTheme() {
    const next = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem("trip-expense-theme", next);
    } catch {
      // The selected theme remains applied for this page even if storage is unavailable.
    }
    setTheme(next);
  }

  return (
    <div className="app-shell">
      <header className="site-header">
        <div className="header-inner">
          <button className="wordmark" type="button" onClick={goHome}>
            Trip Expense Splitter
          </button>
          <ThemeToggle theme={theme} onToggle={toggleTheme} />
        </div>
      </header>
      <main className="page-content">
        {tripId ? (
          <TripPage tripId={tripId} onBack={goHome} />
        ) : (
          <TripList onOpen={openTrip} />
        )}
      </main>
      <footer className="site-footer">Amounts are stored in rupees.</footer>
    </div>
  );
}
