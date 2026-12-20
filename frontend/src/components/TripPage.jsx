import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import FriendsPanel from "./FriendsPanel.jsx";
import ExpenseForm from "./ExpenseForm.jsx";
import TripDeleteControl from "./TripDeleteControl.jsx";
import {
  ActivityTable,
  BuyersTable,
  NetTable,
  PayersTable,
} from "./Tables.jsx";
import SettlementSummary from "./SettlementSummary.jsx";

export default function TripPage({ tripId, onBack }) {
  const [trip, setTrip] = useState(null);
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [exportError, setExportError] = useState("");
  const [exporting, setExporting] = useState(false);
  const [version, setVersion] = useState(0);

  const refresh = useCallback(() => setVersion((current) => current + 1), []);

  async function exportWorkbook() {
    setExportError("");
    setExporting(true);
    try {
      const { blob, filename } = await api.exportTrip(tripId);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      link.rel = "noopener";
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (requestError) {
      setExportError(requestError.message);
    } finally {
      setExporting(false);
    }
  }

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const [tripData, summaryData] = await Promise.all([
          api.getTrip(tripId),
          api.getSummary(tripId),
        ]);
        if (active) {
          setTrip(tripData);
          setSummary(summaryData);
        }
      } catch (requestError) {
        if (active) setError(requestError.message);
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => { active = false; };
  }, [tripId, version]);

  return (
    <div className="trip-page">
      <button className="button button-quiet back-button" type="button" onClick={onBack}>
        Back to trips
      </button>
      {error ? (
        <div className="notice notice-error" role="alert">
          {error}
          <button className="button button-secondary" type="button" onClick={refresh}>
            Retry
          </button>
        </div>
      ) : loading && !trip ? (
        <p className="state-message" role="status">Loading trip…</p>
      ) : trip && summary ? (
        <>
          <div className="page-heading trip-heading">
            <p className="eyebrow">Trip ledger</p>
            <h1>{trip.name}</h1>
            {loading && <p className="muted-copy" role="status">Updating trip data…</p>}
            <div className="trip-actions">
              <button
                className="button button-secondary"
                type="button"
                onClick={exportWorkbook}
                disabled={exporting}
                aria-live="polite"
              >
                {exporting ? "Preparing file..." : "Export to Excel"}
              </button>
              <TripDeleteControl
                tripId={trip.id}
                tripName={trip.name}
                onDeleted={onBack}
              />
            </div>
            {exportError && <p className="inline-error" role="alert">{exportError}</p>}
          </div>

          <div className="trip-setup">
            <FriendsPanel
              tripId={tripId}
              members={trip.members}
              onChange={refresh}
            />
            <ExpenseForm
              tripId={tripId}
              members={trip.members}
              onCreated={refresh}
            />
          </div>

          <div className="ledger-tables">
            <ActivityTable
              activity={summary.activity}
              onChanged={refresh}
            />
            <PayersTable payers={summary.payers} />
            <BuyersTable buyers={summary.buyers} />
            <NetTable nets={summary.nets} />
          </div>
          <SettlementSummary tripId={tripId} summary={summary} onPaid={refresh} />
        </>
      ) : (
        <p className="state-message" role="status">No trip data available.</p>
      )}
    </div>
  );
}
