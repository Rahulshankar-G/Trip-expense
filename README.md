# Trip Expense Splitter

A responsive React app and FastAPI service for recording trip expenses,
tracking each friend's share, and recording repayments. FastAPI serves the
production React build, so deployment uses one web service.

## Run locally

Requirements: Python 3.11 or newer, Node.js 20 or newer, npm, and PostgreSQL.

1. Create a PostgreSQL database named `trip_expense_splitter`.
2. Copy the environment example and set `DATABASE_URL` to your local database:

   ```sh
   cp .env.example .env
   ```

3. Install backend dependencies and start FastAPI in terminal one:

   ```sh
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements-dev.txt
   uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
   ```

4. Install frontend dependencies and start Vite in terminal two:

   ```sh
   npm install --prefix frontend
   npm run dev --prefix frontend
   ```

5. Open <http://localhost:5173>. Vite proxies API requests to port 8000.
   FastAPI creates the tables at startup.

Run the unit and API tests with:

```sh
source .venv/bin/activate
pytest -q backend/tests
```

The API tests use a temporary SQLite database; the deployed application uses
the PostgreSQL URL from `DATABASE_URL`.

Build the static frontend and run the combined service locally:

```sh
npm ci --prefix frontend
npm run build --prefix frontend
uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

When `frontend/dist` exists, FastAPI serves it, including the React page for
client-side trip URLs.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/trips` | List trips |
| `POST` | `/api/trips` | Create a trip with `{ "name": "Goa weekend" }` |
| `GET` | `/api/trips/{trip_id}` | Get a trip and its friends |
| `DELETE` | `/api/trips/{trip_id}` | Delete a trip and all its data |
| `GET` | `/api/trips/{trip_id}/members` | List friends |
| `POST` | `/api/trips/{trip_id}/members` | Add a friend with `{ "name": "Aarav" }` |
| `DELETE` | `/api/trips/{trip_id}/members/{member_id}` | Remove an inactive friend |
| `POST` | `/api/trips/{trip_id}/expenses` | Record an equal, subset, or itemized expense |
| `DELETE` | `/api/expenses/{expense_id}` | Delete an expense and its shares/items |
| `GET` | `/api/trips/{trip_id}/summary` | Read activity, totals, balances, and transfers |
| `POST` | `/api/trips/{trip_id}/settlements` | Record a full or partial repayment |
| `GET` | `/api/trips/{trip_id}/export` | Download the five-sheet Excel workbook |

Amounts in API requests and responses are rupees with two decimal places. Equal expense body:

```json
{
  "title": "Taxi",
  "paid_by": 1,
  "split_mode": "equal",
  "total": "100.00"
}
```

For `subset`, include `participants: [1, 3]`. For `itemized`, omit `total`
and `participants` and send `items`, each with `name`, `price`,
`gst_percent`, and `member_ids`. Item totals and the expense total are
calculated by the API. A settlement body contains `from_member`, `to_member`,
and `amount`; `from_member` is the friend paying.

The four-friend regression test records Aarav paying Rs 400.00 split among
four, Bhavya paying Rs 900.00 split among Bhavya, Charan, and Diya, and Charan
paying Rs 1,110.00 for an itemized bill. It expects nets of Aarav `+88.00`,
Bhavya `+288.00`, Charan `+498.00`, and Diya `-874.00`, with three suggested
transfers.

## Database schema

SQLAlchemy models create these tables when the API starts:

- `trips(id, name, created_at)`
- `members(id, trip_id, name)`
- `expenses(id, trip_id, title, paid_by, total NUMERIC(12,2), created_at)`
- `expense_shares(expense_id, member_id, share NUMERIC(12,2))`
- `expense_items(id, expense_id, name, price NUMERIC(12,2), gst_percent)`
- `item_assignments(item_id, member_id)`
- `settlements(id, trip_id, from_member, to_member, amount NUMERIC(12,2), created_at)`

Money columns use PostgreSQL `NUMERIC(12,2)`. Foreign keys keep expenses,
payers, and settlements associated with their trip and cascade dependent
shares, items, and assignments when an expense is deleted. Expense shares and
item assignments have composite primary keys to prevent duplicate rows.
Settlements are separate records and do not alter expense history.
`create_all` creates a fresh schema but does not migrate existing tables.

## Money and splitting

The backend stores and calculates rupee amounts with Python `Decimal`; the
browser sends and displays amounts directly in rupees with two decimal places.
All monetary fields use the plain names `total`, `share`, `amount`, and `price`.

For `n` selected people in request/list order, each person except the last gets
the total divided by `n`, rounded to two decimal places. The last person pays
the remaining difference, so shares always add exactly to the total. For
example, Rs 100.00 split among three people gives Rs 33.33, Rs 33.33, and
Rs 33.34.

For itemized bills, each item's tax-inclusive amount is `price * (1 + GST / 100)`,
rounded to two decimal places. That amount is split among only the assigned
people using the same last-person rounding rule. The expense total is the sum
of these rounded item totals, and each person's share is the sum of their
assigned item shares.

Balances are paid minus expense shares, adjusted by recorded repayments. The
transfer planner matches the largest debtors with the largest creditors. For
up to 15 nonzero balances, bitmask dynamic programming finds a partition into
the maximum number of zero-sum groups, then greedily settles within each
group to reduce the number of transfers. Above 15 people it uses the greedy
planner directly.

## Edge cases

- One-person splits assign the full amount to that person.
- Zero or negative expense amounts and item prices are rejected.
- Amounts with more than two decimal places, invalid decimal values, and
  amounts larger than the database precision are rejected.
- A split requires at least one participant; duplicate participants or
  assignments are rejected. Shares are checked against the total before an
  expense is committed, and the expense and its shares/items save atomically.
- Itemized totals are derived from item prices and GST, not accepted from the
  client. GST must be between 0 and 100 percent, with at most two decimals.
- Blank names and case-insensitive duplicate friend names within a trip are
  rejected.
- A payer and every split participant must belong to the same trip.
- A repayment may be partial, but cannot exceed either the debtor's current
  balance or the creditor's current credit; zero, negative, and self-repayments
  are rejected.
- If all balances are zero, the API returns no suggested transfers and the UI
  displays “All settled.”
- Missing records return 404. Invalid input returns a readable 400 response.
- Deleting an expense removes its shares, items, and item assignments; trip
  balances are recalculated from the remaining expenses and repayment history.
- A friend can be removed only if they have not paid, received a share or item
  assignment, or appeared in a repayment. Otherwise the API returns 409.
- Deleting a trip permanently removes its friends, expenses, shares, items,
  assignments, and repayments in one database transaction.
- Net amounts and settlement amounts display without plus/minus signs; words
  such as “Owes” and “Gets back” convey direction.
- Excel exports contain Summary, Activity, Payers, Buyers, and Net sheets.
  Monetary cells are numeric rupee amounts formatted to two decimal places.
- The interface supports narrow mobile screens, with horizontally scrolling
  table containers, wrap-safe friend and confirmation layouts, 44px action
  targets, and 16px form inputs.

### Resetting an existing legacy database

The application does not migrate existing columns automatically. If the old
money columns ending in `_paise` still exist, back up anything that must be
kept, then reset the PostgreSQL database so startup can create the new schema
(use the regular `postgresql://` form of the connection URL):

```sh
psql "postgresql://USER:PASSWORD@HOST:5432/DATABASE" -v ON_ERROR_STOP=1 \
  -c 'DROP TABLE IF EXISTS item_assignments, expense_shares, settlements, expense_items, expenses, members, trips CASCADE;'
```

This removes all trips and related data. Replace the connection placeholders,
then restart the application; its startup creates the new tables. To preserve
existing data instead, write and run a reviewed migration before deploying
this version.

## Build and deployment

The `Dockerfile` builds the Vite app with Node and runs FastAPI with Python.
Build and run the single service locally with:

```sh
docker build -t trip-expense-splitter .
docker run --rm -p 8000:8000 \
  --env-file .env \
  -e DATABASE_URL=postgresql+psycopg://postgres:postgres@host.docker.internal:5432/trip_expense_splitter \
  trip-expense-splitter
```

The container uses `host.docker.internal` to reach PostgreSQL on the host. If
your local PostgreSQL username or password differs from the example, update
the URL in this command.

### Deploy the full-stack project on Vercel

The root [vercel.json](vercel.json) deploys the Vite frontend and FastAPI
backend together from the repository root:

- `frontend/package.json` is built with `@vercel/static-build`, and its `dist`
  directory is served as the frontend.
- `backend/main.py` is deployed with `@vercel/python`.
- Requests beginning with `/api/` are routed to FastAPI.
- Other requests serve static frontend files or fall back to `index.html`
  for React client-side routes.

In Vercel, create a project from this repository and add the following
environment variables:

- `DATABASE_URL`: A PostgreSQL connection URL with the same service, for
  example `postgresql+psycopg://...`.
- `ALLOWED_ORIGINS`: Optional comma-separated production origins. For
  same-origin Vercel deployments this is usually unnecessary.

The database host, database name, and credentials must come from your managed
PostgreSQL provider. Neon and Supabase PostgreSQL URLs are supported. The
backend converts common `postgres://` and `postgresql://` URL forms to the
installed `postgresql+psycopg` driver and requires SSL for Neon hosts.

After configuration, deploy the project and open the Vercel URL. Health-check
and API requests should use `/api/trips`.

### Deploy one service on Render with Neon PostgreSQL

1. Sign in at <https://neon.tech/>, choose **Create project**, select the free
   plan, and choose a project name, region, database, and role.
2. In the project, choose **Connect**, select the database and role, and copy
   the PostgreSQL connection URL. Keep the SSL option enabled.
3. Connect the repository in Render and use the included `render.yaml`
   Blueprint. It creates one free Docker web service; Neon remains the
   separately managed free PostgreSQL database.
4. Set the Render service's `DATABASE_URL` to the Neon URL. The app converts
   `postgres://` or `postgresql://` to the installed `postgresql+psycopg://`
   driver and requires SSL for Neon hosts. Keep credentials in Render's
   environment settings, not in source control.
5. The Dockerfile pins the build runtimes to Node 22 and Python 3.12. Its
   frontend stage runs `npm ci` and `npm run build`; the Python stage installs
   `requirements.txt`. The start command reads Render's `PORT`:

   ```sh
   uvicorn backend.main:app --host 0.0.0.0 --port $PORT
   ```

   This is also the Dockerfile's default. FastAPI creates tables at startup,
   serves the built React app, and handles API requests under `/api`; unknown
   `/api` paths return JSON 404 responses instead of the React page. The
   deployed origin is added to CORS from Render's `RENDER_EXTERNAL_URL`.
6. Deploy and wait for the service to show **Live**, then open its
   `onrender.com` URL. Render checks `/api/trips` for service health.

To build the same single-service image locally, use
`docker build -f Dockerfile -t trip-expense-splitter .`, then run it with
`DATABASE_URL` set to the Neon connection URL.

For Supabase instead, create a free project at <https://supabase.com/>, wait
for it to finish provisioning, then open **Connect → Connection string → URI**
and copy its PostgreSQL URL. Use that URL with the same `postgresql+psycopg://`
scheme and `ALLOWED_ORIGINS` steps. Keep database credentials in the Render
environment settings, not in source control.
