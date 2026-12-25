# Restaurant POS – foundation (Python 3.12 · PySide6 · SQLAlchemy 2 · Microsoft SQL Server)

## Done & tested (`pytest tests`)
- `app/models.py` – schema: users/roles, halls, tables, kitchens, printers, categories, items (EN+Tamil, GST, HSN, veg, variants), customers, orders, KOTs, invoices, payments, print jobs, inventory/recipes/stock movements, audit log, settings
- `app/billing.py` – Decimal GST engine: inclusive/exclusive, per-item rates, CGST+SGST / IGST, proportional discount, service charge, rupee round-off
- `app/services.py` – scrypt passwords, role permissions, one active order per table, delta-only KOT split by kitchen, cancel/discount approval + audit, split-payment settlement, once-only stock deduction
- `app/main.py` – native POS workflows for aggregator orders, customer favorites, guest/captain/order notes, split bills, table operations, multi-kitchen KDS, shift controls, and operational alerts
- `app/extras.py` – audited table transfer/merge, shifts, refunds, purchasing, low-stock checks, and Z-report helpers
- `app/models.py` – `OrderDetails` stores aggregator channel/reference and additional order metadata without changing the existing `orders` table

## Remaining roadmap
- Offline synchronization, multi-branch operations, floor-plan editing, modifiers/combos, and a cost-backed P&L require additional data models and workflows.
- Inventory, customer, expense, and dashboard analytics pages still need complete SQL-backed workflows.

## Run (Windows)
1. `copy .env.example .env`, set POS_DB_URL and POS_ADMIN_PASSWORD
2. `python -m app.main` (creates tables + first admin on first run)

## Test
```
pip install -r requirements.txt
python -m pytest tests
```
Set the SQL Server URL in `POS_DB_URL`, then `Base.metadata.create_all(engine)`.
Printer compatibility must be tested on your actual hardware.

## Web POS billing
The React/TypeScript POS in `frontend/` uses the SQL Server-backed FastAPI service in `app/api.py`. It supports staff sign-in, live menu and table setup, dine-in/takeaway/delivery billing, delivery-platform references, server-side tax quotes, saved invoices, KOT creation and status changes, and receipt printing. Menu, halls/tables, tax/receipt settings, kitchen/printer routing, and staff permissions are managed from the web UI.

1. Install Python dependencies with `pip install -r requirements.txt` and frontend dependencies with `npm install` in `frontend/`.
2. Start the API from the project root: `python -m app.api` (listens on `127.0.0.1:8000`).
3. Start the web app in a second terminal: `npm run dev` from `frontend/` (listens on `127.0.0.1:5173`).
4. Sign in with an active staff account. Create a category and menu items in **Menu**, then add halls and tables in **Settings** before starting dine-in billing.

Sample halls, tables, kitchens, and menu items are not inserted automatically. Use the web setup pages or run `python -m app.seed` only if you explicitly want the built-in sample catalog.

User access profiles are stored additively in `user_access_profiles`; existing `users` columns and role permissions are preserved. Staff access is enforced by the API. Available profiles include billing-only, reports-only, and full access.

KOTs track new/additional/cancelled item quantities, kitchen notes, kitchen station routing, and pending/preparing/ready/served status. A KOT mapped to an auto-print printer is queued for the desktop print-queue worker; keep the desktop app running to dispatch queued jobs. Web receipts use the browser print dialog; the configured billing printer is used by the desktop print queue.

The workflow references reviewed were [URY POS features](https://github.com/ury-erp/ury/blob/version-2/FEATURES.md) for halls/tables, takeaway, delivery channels, delta KOTs, kitchen production units, and printer routing, and [ERPNext Restaurant documentation](https://docs.frappe.io/erpnext/restaurant) for restaurant/table setup.

## Day End and cashier closing

The web POS includes a **Day End** workspace for the selected outlet and business date. It reads sales and payment totals from saved invoices, payments, and credit notes; shows unpaid balances and active orders/tables; and reconciles the drawer from the recorded cash opening float, cash sales, cash refunds, and the cashier's physical count. A non-zero cash variance requires a reason.

A cashier with **Cashier shifts & day-end** permission can prepare the closing. A different user with **Approve day-end close** permission must review and approve it. Preparing a close freezes new orders, billing, and refunds for that outlet's business date; approval stores the report snapshot and locks that date. Back up the database before deploying.

The existing web billing flow records fully settled invoices and cash, UPI, or card payments. The day-end view reports payment methods present in the records, but separate expense/withdrawal tracking, partial-payment entry, and online-provider settlement imports are not yet implemented. Printed reports use the browser print dialog.

## SQL menu access

Menu data remains stored in `dbo.menu_items` and the web API saves it through `dbo.save_menu_item`. SQL Server also exposes `dbo.menulist` as a view over those rows, so menu changes made in the POS are visible with `SELECT * FROM dbo.menulist` without duplicating catalog data. API startup synchronizes the view and procedure definitions after the schema migration.

## Outlets, menu, and pricing

The web POS requires an active outlet selection. Menu items, categories, halls/tables, kitchens, printers, billing settings, orders, invoices, and day-end closings are scoped to that outlet. Creating an outlet copies the current outlet's menu and setup (with tables made available) but does not copy orders, invoices, or other financial history. Subsequent changes are independent.

Menu items have a SQL-generated ID, an editable food code, separate dine-in and parcel/delivery rates, CGST and SGST rates, and per-item container and service charges. Global GST can apply an outlet-wide CGST/SGST rate; when it is off, each item's GST setting is used. Service charge can use an outlet-wide percentage or the fixed per-item charge. The **Sync menu** action reloads the selected outlet's data from SQL Server.

On SQL Server, API startup performs additive outlet migrations for existing tables and replaces single-outlet uniqueness constraints with outlet-scoped constraints. Existing records are assigned to the default outlet; historical order and invoice rows are retained. Back up the database before deploying this migration.

## Quick start (Windows)
1. Install Python 3.12 + Microsoft SQL Server, create DB `restaurant_pos`, and install ODBC Driver 18 for SQL Server
2. `pip install -r requirements.txt`, copy `.env.example` to `.env`
3. Optionally run `python -m app.seed` for sample halls/menu, then `python -m app.main`
4. Admin button: add halls, tables, kitchens, printers, menu, users. Set Settings key `billing_printer_id` to the billing printer's id.
5. `build.bat` makes the .exe (PyInstaller); `backup.bat` takes a MySQL dump (edit password first)
