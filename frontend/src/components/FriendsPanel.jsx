import { useState } from "react";
import { api } from "../api.js";

export default function FriendsPanel({ tripId, members, onChange }) {
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [removeError, setRemoveError] = useState("");
  const [removingId, setRemovingId] = useState(null);

  async function submit(event) {
    event.preventDefault();
    setSaving(true);
    setError("");
    setRemoveError("");
    try {
      await api.addMember(tripId, { name });
      setName("");
      onChange();
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setSaving(false);
    }
  }

  async function removeFriend(member) {
    setRemoveError("");
    setRemovingId(member.id);
    try {
      await api.removeMember(tripId, member.id);
      onChange();
    } catch (requestError) {
      setRemoveError(requestError.message);
    } finally {
      setRemovingId(null);
    }
  }

  return (
    <section className="panel" aria-labelledby="friends-title">
      <div className="section-heading">
        <div>
          <h2 id="friends-title">Friends</h2>
          <p className="muted-copy">Add everyone who is sharing this trip.</p>
        </div>
      </div>
      <form className="inline-form" onSubmit={submit}>
        <label className="field-grow">
          Friend name
          <input
            value={name}
            onChange={(event) => {
              setName(event.target.value);
              setRemoveError("");
            }}
            maxLength={120}
            required
            autoComplete="off"
            placeholder="Add a friend"
          />
        </label>
        <button className="button button-secondary" type="submit" disabled={saving}>
          {saving ? "Adding…" : "Add friend"}
        </button>
      </form>
      {error && <p className="inline-error" role="alert">{error}</p>}
      {members.length ? (
        <ul className="member-list">
          {members.map((member) => (
            <li key={member.id}>
              <span>{member.name}</span>
              <button
                className="button button-quiet member-remove"
                type="button"
                disabled={removingId !== null}
                onClick={() => removeFriend(member)}
                aria-label={`Remove ${member.name}`}
              >
                {removingId === member.id ? "Removing…" : "Remove"}
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="empty-inline">No friends added yet. Add your first friend above.</p>
      )}
      {removeError && (
        <p className="inline-error friend-list-error" role="alert">{removeError}</p>
      )}
    </section>
  );
}
