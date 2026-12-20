import { useEffect, useState } from "react";
import { api } from "../api.js";
import TripDeleteControl from "./TripDeleteControl.jsx";

export default function TripList({ onOpen }) {
  const [trips, setTrips] = useState([]);
  const [name, setName] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [formError, setFormError] = useState("");

  async function loadTrips() {
    setLoading(true);
    setLoadError("");
    try {
      setTrips(await api.listTrips());
    } catch (requestError) {
      setLoadError(requestError.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadTrips();
  }, []);

  async function submit(event) {
    event.preventDefault();
    setSaving(true);
    setFormError("");
    try {
      const trip = await api.createTrip({ name });
      setName("");
      onOpen(trip.id);
    } catch (requestError) {
      setFormError(requestError.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="trip-list-page">
      <div className="page-heading">
        <p className="eyebrow">Keep the numbers clear</p>
        <h1>Trips</h1>
        <p className="muted-copy">
          Record shared costs and see a simple path to settling up.
        </p>
      </div>

      <section className="panel create-trip-panel" aria-labelledby="create-trip-title">
        <div>
          <h2 id="create-trip-title">Start a trip</h2>
          <p className="muted-copy">Create a shared space for your group expenses.</p>
        </div>
        <form className="inline-form" onSubmit={submit}>
          <label className="field-grow">
            Trip name
            <input
              value={name}
              onChange={(event) => setName(event.target.value)}
              maxLength={120}
              required
              autoComplete="off"
              placeholder="For example, Goa weekend"
            />
          </label>
          <button className="button button-primary" type="submit" disabled={saving}>
            {saving ? "Creating…" : "Create trip"}
          </button>
        </form>
        {formError && <p className="inline-error" role="alert">{formError}</p>}
      </section>

      {loadError && (
        <div className="notice notice-error" role="alert">
          {loadError}
          <button className="button button-secondary" type="button" onClick={loadTrips}>
            Retry
          </button>
        </div>
      )}

      <section className="trip-history" aria-labelledby="trip-history-title">
        <div className="section-heading">
          <h2 id="trip-history-title">Past trips</h2>
        </div>
        {loading ? (
          <p className="state-message" role="status">Loading trips…</p>
        ) : loadError ? (
          <p className="state-message">Trip list could not be loaded. Use Retry above.</p>
        ) : trips.length === 0 ? (
          <div className="empty-state">
            <h3>No trips yet</h3>
            <p>Create a trip above to add friends and record your first expense.</p>
          </div>
        ) : (
          <ul className="trip-cards">
            {trips.map((trip) => (
              <li className="trip-list-row" key={trip.id}>
                <button
                  type="button"
                  className="trip-card"
                  onClick={() => onOpen(trip.id)}
                >
                  <span className="trip-card-name">{trip.name}</span>
                  <span className="muted-copy">
                    Started {new Date(trip.created_at).toLocaleDateString()}
                  </span>
                </button>
                <TripDeleteControl
                  tripId={trip.id}
                  tripName={trip.name}
                  onDeleted={loadTrips}
                />
              </li>
            ))}
          </ul>
        )}
      </section>
    </section>
  );
}
