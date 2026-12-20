import { useState } from "react";
import { api } from "../api.js";
import { formatMoney, parseAmount } from "../money.js";

function CheckboxMembers({ members, selected, onChange, label }) {
  function toggle(memberId) {
    const updated = selected.includes(memberId)
      ? selected.filter((id) => id !== memberId)
      : [...selected, memberId];
    onChange(
      members
        .filter((member) => updated.includes(member.id))
        .map((member) => member.id),
    );
  }

  return (
    <fieldset className="member-checkboxes">
      <legend>{label}</legend>
      {members.map((member) => (
        <label className="checkbox-choice" key={member.id}>
          <input
            type="checkbox"
            checked={selected.includes(member.id)}
            onChange={() => toggle(member.id)}
          />
          <span>{member.name}</span>
        </label>
      ))}
    </fieldset>
  );
}

export function SplitEqual({ amount, setAmount }) {
  return (
    <div className="split-content">
      <label>
        Total amount (Rs)
        <input
          inputMode="decimal"
          value={amount}
          onChange={(event) => setAmount(event.target.value)}
          placeholder="0.00"
          required
        />
      </label>
      <p className="muted-copy">
        Split equally among all friends. The last friend absorbs any rounding difference.
      </p>
    </div>
  );
}

export function SplitSubset({ members, selected, onChange, amount, setAmount }) {
  return (
    <div className="split-content">
      <label>
        Total amount (Rs)
        <input
          inputMode="decimal"
          value={amount}
          onChange={(event) => setAmount(event.target.value)}
          placeholder="0.00"
          required
        />
      </label>
      <CheckboxMembers
        members={members}
        selected={selected}
        onChange={onChange}
        label="Friends sharing this expense"
      />
      {selected.length === 0 && (
        <p className="muted-copy">Select at least one friend to split the cost.</p>
      )}
    </div>
  );
}

function blankItem() {
  return { name: "", price: "", gst: "0", member_ids: [] };
}

export function SplitItemized({ members, items, setItems }) {
  function updateItem(index, field, value) {
    setItems((current) =>
      current.map((item, itemIndex) =>
        itemIndex === index ? { ...item, [field]: value } : item,
      ),
    );
  }

  return (
    <div className="split-content item-list">
      <p className="muted-copy">
        Enter each price before tax. GST is calculated for each item and split
        only among its assigned friends.
      </p>
      {items.map((item, index) => (
        <fieldset className="item-editor" key={index}>
          <legend>Item {index + 1}</legend>
          <div className="item-fields">
            <label>
              Item name
              <input
                value={item.name}
                onChange={(event) => updateItem(index, "name", event.target.value)}
                maxLength={200}
                required
              />
            </label>
            <label>
              Price before tax (Rs)
              <input
                inputMode="decimal"
                value={item.price}
                onChange={(event) => updateItem(index, "price", event.target.value)}
                placeholder="0.00"
                required
              />
            </label>
            <label>
              GST (%)
              <input
                type="number"
                min="0"
                max="100"
                step="0.01"
                value={item.gst}
                onChange={(event) => updateItem(index, "gst", event.target.value)}
                required
              />
            </label>
          </div>
          <CheckboxMembers
            members={members}
            selected={item.member_ids}
            onChange={(member_ids) => updateItem(index, "member_ids", member_ids)}
            label="Friends who had this item"
          />
          <button
            className="button button-quiet"
            type="button"
            onClick={() => setItems((current) => current.filter((_, i) => i !== index))}
            aria-label={`Remove item ${index + 1}`}
            disabled={items.length === 1}
          >
            Remove item
          </button>
        </fieldset>
      ))}
      <button
        className="button button-secondary"
        type="button"
        onClick={() => setItems((current) => [...current, blankItem()])}
      >
        Add item
      </button>
    </div>
  );
}

export default function ExpenseForm({ tripId, members, onCreated }) {
  const [title, setTitle] = useState("");
  const [payer, setPayer] = useState("");
  const [mode, setMode] = useState("equal");
  const [amount, setAmount] = useState("");
  const [participants, setParticipants] = useState([]);
  const [items, setItems] = useState([blankItem()]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [validationMessage, setValidationMessage] = useState("");

  async function submit(event) {
    event.preventDefault();
    setError("");
    setValidationMessage("");
    const body = {
      title,
      paid_by: Number(payer),
      split_mode: mode,
    };

    if (!payer) {
      setValidationMessage("Choose the friend who paid.");
      return;
    }

    if (mode === "equal" || mode === "subset") {
      const total = parseAmount(amount);
      if (total === null || total === "0.00") {
        setValidationMessage("Enter an amount greater than Rs 0.00 with up to two decimals.");
        return;
      }
      if (mode === "subset" && participants.length === 0) {
        setValidationMessage("Select at least one friend for this split.");
        return;
      }
      body.total = total;
      if (mode === "subset") body.participants = participants;
    } else {
      const convertedItems = items.map((item) => ({
        name: item.name.trim(),
        price: parseAmount(item.price),
        gst_percent: item.gst,
        member_ids: item.member_ids,
      }));
      const invalid = convertedItems.find(
        (item) =>
          !item.name ||
          item.price === null ||
          item.price === "0.00" ||
          item.member_ids.length === 0 ||
          item.gst_percent === "" ||
          Number(item.gst_percent) < 0 ||
          Number(item.gst_percent) > 100,
      );
      if (invalid) {
        setValidationMessage(
          "Each item needs a name, positive price, valid GST, and at least one friend.",
        );
        return;
      }
      body.items = convertedItems;
    }

    setSaving(true);
    try {
      await api.addExpense(tripId, body);
      setTitle("");
      setPayer("");
      setAmount("");
      setParticipants([]);
      setItems([blankItem()]);
      onCreated();
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setSaving(false);
    }
  }

  const parsedAmount = mode !== "itemized" ? parseAmount(amount) : null;
  const previewAmount =
    parsedAmount && parsedAmount !== "0.00" ? parsedAmount : null;
  const unassignedAmount =
    previewAmount && mode === "subset" && participants.length === 0;

  return (
    <section className="panel" aria-labelledby="expense-form-title">
      <div className="section-heading">
        <div>
          <h2 id="expense-form-title">Add an expense</h2>
          <p className="muted-copy">Record one bill at a time.</p>
        </div>
      </div>
      {members.length === 0 ? (
        <p className="empty-inline">Add your first friend before recording an expense.</p>
      ) : (
        <form className="expense-form" onSubmit={submit}>
          <div className="form-grid">
            <label>
              Expense name
              <input
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                maxLength={200}
                required
                placeholder="For example, dinner"
              />
            </label>
            <label>
              Paid by
              <select value={payer} onChange={(event) => setPayer(event.target.value)} required>
                <option value="">Choose a friend</option>
                {members.map((member) => (
                  <option value={member.id} key={member.id}>{member.name}</option>
                ))}
              </select>
            </label>
          </div>
          <fieldset className="mode-selector">
            <legend>How should this be split?</legend>
            {[
              ["equal", "Equal"],
              ["subset", "Subset"],
              ["itemized", "Itemized"],
            ].map(([value, label]) => (
              <label className="radio-choice" key={value}>
                <input
                  type="radio"
                  name="split-mode"
                  value={value}
                  checked={mode === value}
                  onChange={() => setMode(value)}
                />
                <span>{label}</span>
              </label>
            ))}
          </fieldset>

          {mode === "equal" && (
            <SplitEqual amount={amount} setAmount={setAmount} />
          )}
          {mode === "subset" && (
            <SplitSubset
              members={members}
              selected={participants}
              onChange={setParticipants}
              amount={amount}
              setAmount={setAmount}
            />
          )}
          {mode === "itemized" && (
            <SplitItemized members={members} items={items} setItems={setItems} />
          )}

          {previewAmount && (
            <p className="validation-hint">
              Assigned: {formatMoney(unassignedAmount ? "0.00" : previewAmount)}.
              {" "}Unassigned: {formatMoney(unassignedAmount ? previewAmount : "0.00")}.
            </p>
          )}
          {(validationMessage || error) && (
            <p className="inline-error" role="alert">{validationMessage || error}</p>
          )}
          <button className="button button-primary" type="submit" disabled={saving}>
            {saving ? "Saving expense…" : "Save expense"}
          </button>
        </form>
      )}
    </section>
  );
}
