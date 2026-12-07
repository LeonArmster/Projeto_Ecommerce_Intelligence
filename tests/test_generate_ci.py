from pandas.testing import assert_frame_equal
import pytest


def test_ci_dataset_is_deterministic_and_isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")

    from ecommerce_intelligence.generator import generate_ci

    development_dir = tmp_path / "development"
    development_raw = development_dir / "raw"
    development_processed = development_dir / "processed"
    development_raw.mkdir(parents=True)
    development_processed.mkdir(parents=True)
    raw_sentinel = development_raw / "keep.parquet"
    processed_sentinel = development_processed / "keep.csv"
    raw_sentinel.write_bytes(b"development raw")
    processed_sentinel.write_bytes(b"development processed")
    monkeypatch.setattr(generate_ci, "raw_dir", development_raw)
    monkeypatch.setattr(generate_ci, "processed_dir", development_processed)

    with pytest.raises(ValueError, match="must not overlap"):
        generate_ci.generate_ci_dataset(development_dir)

    assert raw_sentinel.read_bytes() == b"development raw"
    assert processed_sentinel.read_bytes() == b"development processed"

    first_output = tmp_path / "ci-first"
    second_output = tmp_path / "ci-second"
    first = generate_ci.generate_ci_dataset(first_output)
    second = generate_ci.generate_ci_dataset(second_output)

    assert tuple(first) == generate_ci.TABLES
    assert {name: len(data) for name, data in first.items()} == {
        "customers": 100,
        "products": 20,
        "orders": 1_000,
        "order_items": len(first["order_items"]),
        "payments": 1_000,
        "shipments": len(first["shipments"]),
        "reviews": len(first["reviews"]),
    }
    assert all(not data.empty for data in first.values())

    for table in generate_ci.TABLES:
        assert_frame_equal(first[table], second[table])
        assert (first_output / "raw" / f"{table}.parquet").is_file()
        assert (first_output / "processed" / f"{table}.csv").is_file()
        assert (
            (first_output / "processed" / f"{table}.csv").read_bytes()
            == (second_output / "processed" / f"{table}.csv").read_bytes()
        )

    orders = first["orders"]
    completed_orders = orders[orders["order_status"] == "completed"]
    assert completed_orders.groupby("customer_id").size().max() >= 2
    assert not (completed_orders["customer_id"] == 100).any()
    assert {"completed", "cancelled"}.issubset(set(orders["order_status"]))
    assert orders["order_date"].dt.to_period("M").nunique() > 1
    assert (
        first["shipments"]["delivered_at"]
        > first["shipments"]["estimated_delivery_date"]
    ).any()
    assert not first["reviews"].empty
