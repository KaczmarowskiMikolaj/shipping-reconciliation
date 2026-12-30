# Shipping Reconciliation

[![Python tests](https://github.com/KaczmarowskiMikolaj/shipping-reconciliation/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/KaczmarowskiMikolaj/shipping-reconciliation/actions/workflows/tests.yml)

A Python tool for Windows and the command line that compares store orders with warehouse shipments
and writes a CSV report of discrepancies. The bundled
[orders](data/orders.csv) and [shipments](data/shipments.csv) are fictional.

## Example report

| Order | Issue | Follow-up |
|---|---|---|
| `009999` | `SHIPMENT_WITHOUT_ORDER` | Check the order reference in the warehouse export. |
| `001001` | `OVERDUE_UNSHIPPED` | Ask the warehouse to confirm the shipment status. |

These are the two rows produced by the bundled exports at
`2026-12-30T08:00:00+00:00`.

## Windows desktop app

**[Download Shipping Reconciliation v0.1.0 for Windows (64-bit)](https://github.com/KaczmarowskiMikolaj/shipping-reconciliation/releases/download/v0.1.0/Shipping-Reconciliation.exe)**

Open `Shipping-Reconciliation.exe`. Select the orders and shipments CSVs,
choose an output file, and click **Generuj raport**. The app displays the
result and lets you open the report folder. **Wczytaj przykład** selects the
bundled sample exports and fills in the reference time.

The Windows executable bundles Python and has a Polish interface. To build it
from source, install the build dependency in your project environment and run:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\build-windows.ps1
```

The output is `dist/Shipping-Reconciliation.exe`. Build output is ignored by
Git. Published builds are available on the [Releases page](https://github.com/KaczmarowskiMikolaj/shipping-reconciliation/releases).

## Run from the command line

The tool uses the Python standard library. Run it from PowerShell with Python
3.12 or newer.

```powershell
python .\read_orders.py --as-of 2026-12-30T08:00:00+00:00
Get-Content .\exceptions.csv
```

The current UTC time is used when `--as-of` is omitted.

```powershell
python .\read_orders.py --orders .\data\orders.csv --shipments .\data\shipments.csv --output .\exceptions.csv
```

## Input and reconciliation rules

| Export | Required columns | Rules |
|---|---|---|
| Orders | `order_id`, `status`, `paid_at` | One row per order. Status can be `paid`, `pending`, or `cancelled`. Payment time is required for paid orders. |
| Shipments | `order_id` | Several shipment rows for the same order are allowed. The optional `shipped_at` column is informational. |

- Input files are comma-delimited UTF-8 CSVs with or without a BOM. Extra named
  columns are allowed. Headers must be unique and each record must match the
  header width.
- Order IDs preserve leading zeros and case. Surrounding whitespace is trimmed.
  IDs start with an ASCII letter or digit and may also contain dots,
  underscores, and hyphens.
- Payment timestamps use ISO 8601 with an explicit UTC offset. The cutoff is
  48 elapsed hours, inclusive. Pending and cancelled orders are excluded from
  the overdue check.
- `OVERDUE_UNSHIPPED` identifies paid orders beyond the cutoff without a
  matching shipment. `SHIPMENT_WITHOUT_ORDER` identifies a shipment whose order
  ID is absent from the store export. Both checks use the supplied exports.

## Report and errors

The report contains `order_id`, `issue_code`, and `action`. A successful run
with no issues writes the headers only. Input validation happens before the
report is written. The tool writes a temporary file beside the destination and
replaces the report after writing completes. On input or file errors, the CLI
prints an error and exits with status 1. An existing report stays in place if
the new report cannot be completed, so check the exit code before using it.

Orders and shipment IDs are held in memory. Report rows are written as they
are generated. The stress tests cover 100,000 rows per export and a malformed
last record in a separate large order export.

## Run the tests

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```
