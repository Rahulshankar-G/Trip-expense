async function errorMessage(response) {
  let message = `Request failed (${response.status}).`;
  try {
    const body = await response.json();
    if (typeof body.detail === "string") {
      message = body.detail;
    } else if (Array.isArray(body.detail)) {
      message = body.detail.map((issue) => issue.msg).join(" ");
    }
  } catch {
    return message;
  }
  return message;
}

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...options.headers,
    },
  });
  if (!response.ok) throw new Error(await errorMessage(response));
  if (response.status === 204) return null;
  return response.json();
}

async function exportTrip(tripId) {
  const response = await fetch(`/api/trips/${tripId}/export`);
  if (!response.ok) throw new Error(await errorMessage(response));
  const disposition = response.headers.get("Content-Disposition") || "";
  const filename = disposition.match(/filename="([^"]+)"/i)?.[1] || "trip.xlsx";
  const downloadedBlob = await response.blob();
  const blob = downloadedBlob.type
    ? downloadedBlob
    : new Blob([downloadedBlob], {
        type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      });
  return { blob, filename };
}

const json = (method, body) => ({
  method,
  body: JSON.stringify(body),
});

export const api = {
  listTrips: () => request("/api/trips"),
  createTrip: (body) => request("/api/trips", json("POST", body)),
  getTrip: (tripId) => request(`/api/trips/${tripId}`),
  deleteTrip: (tripId) => request(`/api/trips/${tripId}`, { method: "DELETE" }),
  listMembers: (tripId) => request(`/api/trips/${tripId}/members`),
  addMember: (tripId, body) =>
    request(`/api/trips/${tripId}/members`, json("POST", body)),
  removeMember: (tripId, memberId) =>
    request(`/api/trips/${tripId}/members/${memberId}`, { method: "DELETE" }),
  getSummary: (tripId) => request(`/api/trips/${tripId}/summary`),
  addExpense: (tripId, body) =>
    request(`/api/trips/${tripId}/expenses`, json("POST", body)),
  deleteExpense: (expenseId) =>
    request(`/api/expenses/${expenseId}`, { method: "DELETE" }),
  addSettlement: (tripId, body) =>
    request(`/api/trips/${tripId}/settlements`, json("POST", body)),
  exportTrip,
};
