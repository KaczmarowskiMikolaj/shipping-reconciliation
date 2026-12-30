"""Compare store orders with warehouse shipments and write a CSV report."""

import argparse
import csv
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile


PROJECT_DIR = Path(__file__).resolve().parent
DEADLINE = timedelta(hours=48)
STATUSES = {"paid", "pending", "cancelled"}
ORDER_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
REPORT_COLUMNS = ("order_id", "issue_code", "action")


class InputError(ValueError):
    """An input export failed validation."""


def read_csv(path, required_columns):
    """Yield the input line number and fields after checking the row shape."""
    with path.open(encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.reader(csv_file, strict=True)
        try:
            headers = next(reader, [])
            if any(not header.strip() for header in headers):
                raise InputError(f"{path}: header contains an empty column name")
            if len(headers) != len(set(headers)):
                raise InputError(f"{path}: header contains duplicate column names")
            missing = required_columns - set(headers)
            if missing:
                raise InputError(f"{path}: missing required columns: {', '.join(sorted(missing))}")

            while True:
                line = reader.line_num + 1
                values = next(reader, None)
                if values is None:
                    break
                if not values:
                    continue
                if len(values) != len(headers):
                    raise InputError(
                        f"{path}:{line}: expected {len(headers)} fields, got {len(values)}"
                    )
                yield line, dict(zip(headers, values))
        except csv.Error as error:
            raise InputError(f"{path}:{reader.line_num or 1}: invalid CSV: {error}") from error
        except UnicodeDecodeError as error:
            raise InputError(f"{path}: expected a UTF-8 encoded CSV") from error


def parse_order_id(value, location):
    order_id = value.strip()
    if not ORDER_ID.fullmatch(order_id):
        raise InputError(
            f"{location}: invalid order_id; start with an ASCII letter or digit "
            "and use only ASCII letters, digits, dots, underscores or hyphens"
        )
    return order_id


def parse_timestamp(value, location):
    try:
        timestamp = datetime.fromisoformat(value.strip())
    except ValueError as error:
        raise InputError(f"{location}: expected an ISO 8601 timestamp") from error
    if timestamp.utcoffset() is None:
        raise InputError(f"{location}: timestamp must include a UTC offset")
    try:
        return timestamp.astimezone(timezone.utc)
    except OverflowError as error:
        raise InputError(f"{location}: timestamp is outside the supported UTC range") from error


def read_orders(path):
    orders = {}
    for line, row in read_csv(path, {"order_id", "status", "paid_at"}):
        location = f"{path}:{line}"
        order_id = parse_order_id(row["order_id"], location)
        if order_id in orders:
            raise InputError(f"{location}: duplicate order_id {order_id}")
        status = row["status"].strip().lower()
        if status not in STATUSES:
            raise InputError(f"{location}: unknown status; expected paid, pending or cancelled")
        paid_at = row["paid_at"].strip()
        timestamp = None
        if paid_at or status == "paid":
            timestamp = parse_timestamp(paid_at, f"{location}: paid_at")
        orders[order_id] = timestamp if status == "paid" else None
    return orders


def read_shipments(path):
    return {
        parse_order_id(row["order_id"], f"{path}:{line}")
        for line, row in read_csv(path, {"order_id"})
    }


def find_exceptions(orders, shipped_ids, reference_time):
    for order_id in sorted(shipped_ids - orders.keys()):
        yield order_id, "SHIPMENT_WITHOUT_ORDER", "Check the order reference in the warehouse export."
    for order_id, paid_at in orders.items():
        if paid_at is None or order_id in shipped_ids:
            continue
        if reference_time - paid_at >= DEADLINE:
            yield order_id, "OVERDUE_UNSHIPPED", "Ask the warehouse to confirm the shipment status."


def write_report(path, exceptions):
    temporary_path = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as report_file:
            temporary_path = Path(report_file.name)
            writer = csv.writer(report_file)
            writer.writerow(REPORT_COLUMNS)
            count = 0
            for row in exceptions:
                writer.writerow(row)
                count += 1
        os.replace(temporary_path, path)
        return count
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def reconcile(orders_path, shipments_path, output_path, reference_time):
    """Validate both exports and publish the completed report."""
    if output_path.resolve() in {orders_path.resolve(), shipments_path.resolve()}:
        raise InputError("output must be different from both input files")
    orders = read_orders(orders_path)
    shipped_ids = read_shipments(shipments_path)
    return write_report(output_path, find_exceptions(orders, shipped_ids, reference_time))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orders", type=Path, default=PROJECT_DIR / "data" / "orders.csv")
    parser.add_argument("--shipments", type=Path, default=PROJECT_DIR / "data" / "shipments.csv")
    parser.add_argument("--output", type=Path, default=PROJECT_DIR / "exceptions.csv")
    parser.add_argument("--as-of", help="ISO 8601 reference time with UTC offset (default: current UTC time)")
    args = parser.parse_args(argv)

    try:
        reference_time = (
            parse_timestamp(args.as_of, "--as-of") if args.as_of is not None
            else datetime.now(timezone.utc)
        )
        count = reconcile(args.orders, args.shipments, args.output, reference_time)
    except (InputError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    print(f"Wrote {count} exceptions to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
