from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ecommerce_intelligence.azure import reconciliation


ORIGINAL_READ_METADATA = pq.read_metadata


def _write_metadata_sources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    local_table: pa.Table,
    raw_table: pa.Table,
    processed_table: pa.Table,
) -> None:
    sources = {
        "local": tmp_path / "customers.parquet",
        "raw": tmp_path / "raw_customers.parquet",
        "processed": tmp_path / "processed_customers.parquet",
    }

    pq.write_table(local_table, sources["local"])
    pq.write_table(raw_table, sources["raw"])
    pq.write_table(processed_table, sources["processed"])

    def read_metadata(source, filesystem=None):
        del filesystem

        if isinstance(source, Path):
            stage = "local"
        else:
            stage = str(source).split("/", maxsplit=1)[0]

        return ORIGINAL_READ_METADATA(sources[stage])

    monkeypatch.setattr(reconciliation, "ENTITIES", ("customers",))
    monkeypatch.setattr(
        reconciliation,
        "get_arrow_filesystem",
        lambda: object(),
    )
    monkeypatch.setattr(reconciliation.pq, "read_metadata", read_metadata)


def test_reconcile_accepts_matching_rows_and_logical_schemas(tmp_path, monkeypatch):
    local_schema = pa.schema(
        [pa.field("customer_id", pa.int64())],
        metadata={"source": "local"},
    )
    raw_schema = pa.schema(
        [pa.field("customer_id", pa.int64())],
        metadata={"source": "raw"},
    )
    processed_schema = pa.schema(
        [pa.field("customer_id", pa.int64())],
        metadata={"source": "processed"},
    )

    _write_metadata_sources(
        tmp_path,
        monkeypatch,
        pa.Table.from_arrays(
            [pa.array([1, 2], type=pa.int64())],
            schema=local_schema,
        ),
        pa.Table.from_arrays(
            [pa.array([1, 2], type=pa.int64())],
            schema=raw_schema,
        ),
        pa.Table.from_arrays(
            [pa.array([1, 2], type=pa.int64())],
            schema=processed_schema,
        ),
    )

    reconciliation.reconcile()


def test_reconcile_rejects_row_count_mismatch(tmp_path, monkeypatch):
    schema = pa.schema([pa.field("customer_id", pa.int64())])

    _write_metadata_sources(
        tmp_path,
        monkeypatch,
        pa.Table.from_arrays(
            [pa.array([1, 2], type=pa.int64())],
            schema=schema,
        ),
        pa.Table.from_arrays(
            [pa.array([1], type=pa.int64())],
            schema=schema,
        ),
        pa.Table.from_arrays(
            [pa.array([1, 2], type=pa.int64())],
            schema=schema,
        ),
    )

    with pytest.raises(
        RuntimeError,
        match="Reconciliation failed: customers",
    ):
        reconciliation.reconcile()


def test_reconcile_rejects_logical_schema_mismatch(tmp_path, monkeypatch):
    local_schema = pa.schema([pa.field("customer_id", pa.int64())])
    raw_schema = pa.schema([pa.field("customer_id", pa.string())])
    processed_schema = pa.schema([pa.field("customer_id", pa.int64())])

    _write_metadata_sources(
        tmp_path,
        monkeypatch,
        pa.Table.from_arrays(
            [pa.array([1, 2], type=pa.int64())],
            schema=local_schema,
        ),
        pa.Table.from_arrays(
            [pa.array(["1", "2"], type=pa.string())],
            schema=raw_schema,
        ),
        pa.Table.from_arrays(
            [pa.array([1, 2], type=pa.int64())],
            schema=processed_schema,
        ),
    )

    with pytest.raises(
        RuntimeError,
        match="Reconciliation failed: customers",
    ):
        reconciliation.reconcile()
