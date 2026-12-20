import { useState } from "react";
import { api } from "../api.js";
import { formatMoney, parseAmount } from "../money.js";

function amountInput(amount) {
  const [whole, fraction = ""] = String(amount).split(".");
  return `${whole}.${fraction.padEnd(2, "0")}`;
}

export default function SettlementSummary({ tripId, summary, onPaid }) {
  const [amounts, setAmounts] = useState({});
  const [savingKey, setSavingKey] = useState("");
  const [error, setError] = useState("");

  async function markPaid(transfer, key) {
    const amount = parseAmount(
      amounts[key] ?? amountInput(transfer.amount),
    );
    if (amount === null || amount === "0.00") {
      setError("Enter a repayment amount greater than Rs 0.00.");
      return;
    }
    setError("");
    setSavingKey(key);
    try {
      await api.addSettlement(tripId, {
        from_member: transfer.from_member,
        to_member: transfer.to_member,
        amount,
      });
      setAmounts((current) => {
        const next = { ...current };
        delete next[key];
        return next;
      });
      onPaid();
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setSavingKey("");
    }
  }

  return (
    <section className="settlement-summary panel" aria-labelledby="settlement-title">
      <h2 id="settlement-title">Settle up</h2>
      <p className="summary-spend">
        Total trip spend: <strong>{formatMoney(summary.total_spend)}</strong>
      </p>
      {error && <p className="inline-error" role="alert">{error}</p>}
      {summary.suggested_transfers.length === 0 ? (
        <p className="all-settled">All settled.</p>
      ) : (
        <ul className="settlement-list">
          {summary.suggested_transfers.map((transfer, index) => {
            const key = `${transfer.from_member}-${transfer.to_member}-${index}`;
            return (
              <li className="settlement-item" key={key}>
                <p className="settlement-line">
                  <strong>{transfer.from_name}</strong> pays{" "}
                  <strong>{transfer.to_name}</strong>{" "}
                  <strong>{formatMoney(transfer.amount)}</strong>
                </p>
                <div className="inline-form settlement-action">
                  <label>
                    Repayment amount (Rs)
                    <input
                      inputMode="decimal"
                      value={amounts[key] ?? amountInput(transfer.amount)}
                      onChange={(event) =>
                        setAmounts((current) => ({ ...current, [key]: event.target.value }))
                      }
                      aria-label={
                        `Repayment amount for ${transfer.from_name} to ` +
                        transfer.to_name
                      }
                    />
                  </label>
                  <button
                    className="button button-secondary"
                    type="button"
                    disabled={savingKey === key}
                    onClick={() => markPaid(transfer, key)}
                  >
                    {savingKey === key ? "Saving…" : "Mark as paid"}
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
