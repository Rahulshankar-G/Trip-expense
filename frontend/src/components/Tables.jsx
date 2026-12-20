import { useState } from "react";
import { api } from "../api.js";
import { formatMoney } from "../money.js";

function EmptyTable({ columns, message }) {
  return (
    <div className="table-scroll" tabIndex="0" aria-label="Scrollable table">
      <table>
        <thead>
          <tr>{columns.map((column) => <th key={column}>{column}</th>)}</tr>
        </thead>
        <tbody>
          <tr><td className="table-empty" colSpan={columns.length}>{message}</td></tr>
        </tbody>
      </table>
    </div>
  );
}

function TableSection({ title, children }) {
  return (
    <section className="table-section" aria-label={title}>
      <div className="section-heading"><h2>{title}</h2></div>
      {children}
    </section>
  );
}

export function ActivityTable({ activity, onChanged }) {
  const [error, setError] = useState("");

  async function removeExpense(expenseId) {
    if (!window.confirm("Delete this expense? Its shares will also be removed.")) return;
    setError("");
    try {
      await api.deleteExpense(expenseId);
      onChanged();
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  return (
    <TableSection title="Activity">
      {error && <p className="inline-error" role="alert">{error}</p>}
      {activity.length === 0 ? (
        <EmptyTable
          columns={["Date", "Description", "Type", "Paid by", "Amount", "Action"]}
          message="No activity yet. Add your first expense above."
        />
      ) : (
        <div className="table-scroll" tabIndex="0" aria-label="Scrollable activity table">
          <table>
            <thead>
              <tr>
                <th>Date</th><th>Description</th><th>Type</th><th>Paid by</th>
                <th className="number-cell">Amount</th><th>Action</th>
              </tr>
            </thead>
            <tbody>
              {activity.map((entry) => (
                <tr key={`${entry.type}-${entry.id}`}>
                  <td>{new Date(entry.date).toLocaleString()}</td>
                  <td>{entry.description}</td>
                  <td>{entry.type}</td>
                  <td>{entry.paid_by}</td>
                  <td className="number-cell">{formatMoney(entry.amount)}</td>
                  <td>
                    {entry.expense_id ? (
                      <button
                        className="button button-quiet"
                        type="button"
                        onClick={() => removeExpense(entry.expense_id)}
                        aria-label={`Delete expense ${entry.description}`}
                      >
                        Delete
                      </button>
                    ) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </TableSection>
  );
}

export function PayersTable({ payers }) {
  return (
    <TableSection title="Payers">
      {payers.length === 0 ? (
        <EmptyTable
          columns={["Friend", "Total paid"]}
          message="Add your first friend to see who paid."
        />
      ) : (
        <div className="table-scroll" tabIndex="0" aria-label="Scrollable payers table">
          <table>
            <thead><tr><th>Friend</th><th className="number-cell">Total paid</th></tr></thead>
            <tbody>
              {payers.map((payer) => (
                <tr key={payer.member_id}>
                  <td>{payer.name}</td>
                  <td className="number-cell">{formatMoney(payer.total_paid)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </TableSection>
  );
}

export function BuyersTable({ buyers }) {
  return (
    <TableSection title="Buyers">
      {buyers.length === 0 ? (
        <EmptyTable
          columns={["Friend", "Total share"]}
          message="Add your first friend to see shared costs."
        />
      ) : (
        <div className="table-scroll" tabIndex="0" aria-label="Scrollable buyers table">
          <table>
            <thead><tr><th>Friend</th><th className="number-cell">Total share</th></tr></thead>
            <tbody>
              {buyers.map((buyer) => (
                <tr key={buyer.member_id}>
                  <td>{buyer.name}</td>
                  <td className="number-cell">{formatMoney(buyer.total_share)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </TableSection>
  );
}

export function NetTable({ nets }) {
  return (
    <TableSection title="Net balances">
      {nets.length === 0 ? (
        <EmptyTable
          columns={["Friend", "Paid", "Share", "Net"]}
          message="Add your first friend to see balances."
        />
      ) : (
        <div className="table-scroll" tabIndex="0" aria-label="Scrollable net balances table">
          <table>
            <thead>
              <tr>
                <th>Friend</th><th className="number-cell">Paid</th>
                <th className="number-cell">Share</th><th className="number-cell">Net</th>
              </tr>
            </thead>
            <tbody>
              {nets.map((net) => (
                <tr key={net.member_id}>
                  <td>{net.name}</td>
                  <td className="number-cell">{formatMoney(net.paid)}</td>
                  <td className="number-cell">{formatMoney(net.share)}</td>
                  <td className={`number-cell balance-${net.status}`}>
                    {net.status === "gets_back"
                      ? `Gets back ${formatMoney(net.net)}`
                      : net.status === "owes"
                        ? `Owes ${formatMoney(net.net)}`
                        : "Settled"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </TableSection>
  );
}
