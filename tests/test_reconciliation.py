import csv
import subprocess
import sys
from pathlib import Path

import pytest

from read_orders import REPORT_COLUMNS, main, write_report


ROOT = Path(__file__).resolve().parents[1]
AS_OF = "2026-12-30T08:00:00+00:00"
ORDER_HEADER = "order_id,status,paid_at\n"
SHIPMENT_HEADER = "order_id,shipped_at\n"


def save(path, text):
    path.write_text(text, encoding="utf-8")


def read_report(path):
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.reader(file)
        assert tuple(next(reader)) == REPORT_COLUMNS
        return [(order_id, issue) for order_id, issue, _ in reader]


@pytest.fixture
def paths(tmp_path):
    orders = tmp_path / "orders.csv"
    shipments = tmp_path / "shipments.csv"
    report = tmp_path / "exceptions.csv"
    save(orders, ORDER_HEADER)
    save(shipments, SHIPMENT_HEADER)
    args = [
        "--orders", str(orders), "--shipments", str(shipments),
        "--output", str(report), "--as-of", AS_OF,
    ]
    return orders, shipments, report, args


def test_sample_as_cli(tmp_path):
    report = tmp_path / "exceptions.csv"
    run = subprocess.run(
        [sys.executable, str(ROOT / "read_orders.py"), "--as-of", AS_OF, "--output", str(report)],
        cwd=tmp_path, capture_output=True, text=True, timeout=10,
    )
    assert run.returncode == 0, run.stderr
    assert "Wrote 2 exceptions" in run.stdout
    assert read_report(report) == [
        ("009999", "SHIPMENT_WITHOUT_ORDER"), ("001001", "OVERDUE_UNSHIPPED"),
    ]


def test_boundary_timezone_statuses_and_multiple_shipments(paths):
    orders, shipments, report, args = paths
    save(orders, ORDER_HEADER + (
        "0001, PAID ,2026-12-28T10:00:00+02:00\n"
        "0002,paid,2026-12-28T08:00:01Z\n"
        "0003,paid,2026-12-27T08:00:00Z\n"
        "0004,pending,\n"
        "0005,cancelled,\n"
        "0006,paid,2026-12-31T08:00:00Z\n"
        "0007,paid,2026-12-28T07:59:59Z\n"
    ))
    save(shipments, "order_id\n0003\n0003\n9999\n9999\n")
    assert main(args) == 0
    assert read_report(report) == [
        ("9999", "SHIPMENT_WITHOUT_ORDER"),
        ("0001", "OVERDUE_UNSHIPPED"),
        ("0007", "OVERDUE_UNSHIPPED"),
    ]


def test_utf8_bom_and_quoted_multiline_extra_column(paths):
    orders, _, report, args = paths
    save(orders, "\ufefforder_id,status,paid_at,note\n"
                 '0001,paid,2026-12-26T08:00:00Z,"Dostawa,\n Łódź"\n')
    assert main(args) == 0
    assert read_report(report) == [("0001", "OVERDUE_UNSHIPPED")]


def test_empty_result_replaces_stale_rows(paths):
    _, _, report, args = paths
    save(report, "old report")
    assert main(args) == 0
    assert read_report(report) == []


@pytest.mark.parametrize(("contents", "message"), [
    ("", "missing required columns"),
    ("order_id,status\n1,paid\n", "paid_at"),
    ("order_id;status;paid_at\n1;paid;\n", "missing required columns"),
    ("order_id,status,paid_at,status\n", "duplicate column"),
    ("order_id,status,paid_at,\n", "empty column"),
    (ORDER_HEADER + "1,pending\n", "expected 3 fields, got 2"),
    (ORDER_HEADER + "1,pending,,extra\n", "expected 3 fields, got 4"),
    (ORDER_HEADER + '1,pending,"\n', "invalid CSV"),
    (ORDER_HEADER + "1,pending," + "x" * 200_000, "invalid CSV"),
    (ORDER_HEADER + ",pending,\n", "invalid order_id"),
    (ORDER_HEADER + "ID 1,pending,\n", "invalid order_id"),
    (ORDER_HEADER + "1,pending,\n 1 ,cancelled,\n", "duplicate order_id"),
    (ORDER_HEADER + "1,paidd,\n", "unknown status"),
    (ORDER_HEADER + "1,paid,\n", "paid_at"),
    (ORDER_HEADER + "1,paid,broken\n", "ISO 8601 timestamp"),
    (ORDER_HEADER + "1,paid,2026-12-28T08:00:00\n", "UTC offset"),
    (ORDER_HEADER + "1,paid,0001-01-01T00:00:00+23:00\n", "UTC range"),
    (b"order_id,status,paid_at\n\xff,pending,\n", "UTF-8"),
])
def test_bad_orders_leave_previous_report_intact(paths, capsys, contents, message):
    orders, _, report, args = paths
    original = b"previous report\r\n"
    report.write_bytes(original)
    orders.write_bytes(contents if isinstance(contents, bytes) else contents.encode())
    assert main(args) == 1
    error = capsys.readouterr().err
    assert "orders.csv" in error
    assert message in error
    assert report.read_bytes() == original


@pytest.mark.parametrize(("contents", "message"), [
    ("shipment_id\n1\n", "missing required columns: order_id"),
    (SHIPMENT_HEADER + ",2026-12-29T08:00:00Z\n", "invalid order_id"),
    (SHIPMENT_HEADER + '1,"unclosed\n', "invalid CSV"),
])
def test_bad_shipments_do_not_create_report(paths, capsys, contents, message):
    _, shipments, report, args = paths
    save(shipments, contents)
    assert main(args) == 1
    error = capsys.readouterr().err
    assert "shipments.csv" in error and message in error
    assert not report.exists()


def test_bad_date_is_checked_even_if_order_was_shipped(paths, capsys):
    orders, shipments, _, args = paths
    save(orders, ORDER_HEADER + "1,paid,broken\n")
    save(shipments, "order_id\n1\n")
    assert main(args) == 1
    assert "orders.csv:2: paid_at" in capsys.readouterr().err


def test_missing_input(paths, capsys):
    orders, _, report, args = paths
    orders.unlink()
    assert main(args) == 1
    assert "orders.csv" in capsys.readouterr().err
    assert not report.exists()


def test_refuse_to_overwrite_an_input(paths, capsys):
    orders, _, _, args = paths
    before = orders.read_bytes()
    assert main(args + ["--output", str(orders)]) == 1
    assert "different from both input files" in capsys.readouterr().err
    assert orders.read_bytes() == before


def test_invalid_reference_time(paths, capsys):
    _, _, report, args = paths
    assert main(args + ["--as-of", "2026-12-30T08:00:00"]) == 1
    assert "--as-of" in capsys.readouterr().err
    assert not report.exists()


def test_failed_replace_keeps_previous_report(paths, capsys, monkeypatch):
    _, _, report, args = paths
    save(report, "previous report")

    def reject_replace(source, destination):
        raise PermissionError("report is locked")

    monkeypatch.setattr("read_orders.os.replace", reject_replace)
    assert main(args) == 1
    assert "report is locked" in capsys.readouterr().err
    assert report.read_text() == "previous report"
    assert not list(report.parent.glob(".exceptions.csv.*.tmp"))


def test_failure_mid_write_leaves_previous_report(paths):
    _, _, report, _ = paths
    save(report, "previous report")

    def interrupted_rows():
        yield ("001", "EXAMPLE", "First row")
        raise OSError("write interrupted")

    with pytest.raises(OSError, match="write interrupted"):
        write_report(report, interrupted_rows())
    assert report.read_text() == "previous report"
    assert not list(report.parent.glob(".exceptions.csv.*.tmp"))


def test_large_exports(paths):
    orders, shipments, report, args = paths
    count = 100_000
    with orders.open("w", encoding="utf-8", newline="") as file:
        file.write(ORDER_HEADER)
        for index in range(count):
            file.write(f"{index:07d},paid,2026-12-27T08:00:00Z\n")
    with shipments.open("w", encoding="utf-8", newline="") as file:
        file.write(SHIPMENT_HEADER)
        for index in range(count // 2, count + count // 2):
            file.write(f"{index:07d},2026-12-28T08:00:00Z\n")
    assert main(args) == 0
    assert read_report(report) == [
        (f"{index:07d}", "SHIPMENT_WITHOUT_ORDER")
        for index in range(count, count + count // 2)
    ] + [
        (f"{index:07d}", "OVERDUE_UNSHIPPED")
        for index in range(count // 2)
    ]


def test_invalid_last_row_in_large_export(paths, capsys):
    orders, _, report, args = paths
    valid_rows = 50_000
    save(report, "previous report")
    with orders.open("w", encoding="utf-8", newline="") as file:
        file.write(ORDER_HEADER)
        for index in range(valid_rows):
            file.write(f"{index:07d},paid,2026-12-27T08:00:00Z\n")
        file.write("last,paid,invalid\n")

    assert main(args) == 1
    assert f"orders.csv:{valid_rows + 2}: paid_at" in capsys.readouterr().err
    assert report.read_text() == "previous report"
    assert not list(report.parent.glob(".exceptions.csv.*.tmp"))
