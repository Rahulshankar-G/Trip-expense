import { useState } from "react";
import { api } from "../api.js";

export default function TripDeleteControl({ tripId, tripName, onDeleted }) {
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState("");

  function beginConfirmation() {
    setError("");
    setConfirming(true);
  }

  function cancel() {
    setError("");
    setConfirming(false);
  }

  async function deleteTrip() {
    setError("");
    setDeleting(true);
    try {
      await api.deleteTrip(tripId);
      onDeleted();
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="trip-delete-control">
      {!confirming ? (
        <button
          className="button button-quiet trip-delete-button"
          type="button"
          onClick={beginConfirmation}
        >
          Delete trip
        </button>
      ) : (
        <div
          className="trip-delete-confirmation"
          role="alertdialog"
          aria-modal="false"
          aria-label={`Confirm deletion of ${tripName}`}
        >
          <p>Delete {tripName} and all its expenses? This cannot be undone.</p>
          <div className="trip-delete-actions">
            <button
              className="button button-secondary"
              type="button"
              onClick={cancel}
              disabled={deleting}
            >
              Cancel
            </button>
            <button
              className="button button-danger"
              type="button"
              onClick={deleteTrip}
              disabled={deleting}
            >
              {deleting ? "Deleting…" : "Delete"}
            </button>
          </div>
          {error && <p className="inline-error" role="alert">{error}</p>}
        </div>
      )}
    </div>
  );
}
