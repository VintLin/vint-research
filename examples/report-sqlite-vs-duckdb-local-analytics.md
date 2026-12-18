# Embedded Local Analytics Engine Decision: SQLite vs. DuckDB for a Desktop App

> **Scope & Assumptions:** Domain=`tech-and-architecture` · Depth=`Standard` · Date=`2026-12-18` · Constraints=`Single-user macOS/Windows desktop app; 50k–5M local event rows; transactional task writes + ad-hoc aggregation charts; binary footprint sensitive.`

## Recommendation

Keep **SQLite in WAL mode** as the sole primary transactional store and add **DuckDB only as a read-only analytical attachment** when local datasets cross ~5M rows or require heavy columnar Parquet scans—do **not** replace SQLite with DuckDB for interactive OLTP writes. Both [SQLite WAL documentation](https://www.sqlite.org/wal.html) (`documented`) and [DuckDB concurrency documentation](https://duckdb.org/docs/stable/connect/concurrency.html) (`documented`) confirm that SQLite optimizes point lookups and frequent small writes with minimal footprint, whereas DuckDB optimizes vectorized analytical scans over large batches. Revisit this split only if p95 dashboard aggregation latency in SQLite exceeds 300ms on real user profiles.

## Key Findings & Evidence

### Why replacing SQLite with DuckDB breaks interactive desktop writes

Desktop productivity apps perform thousands of small, single-row mutations (toggling tasks, saving edits, syncing deltas). According to [SQLite Appropriate Uses](https://www.sqlite.org/whentouse.html) (`documented`), SQLite is explicitly engineered for application file formats and high-frequency small transactions, while [SQLite WAL documentation](https://www.sqlite.org/wal.html) (`documented`) allows concurrent readers alongside a single writer with low per-commit overhead. By contrast, [DuckDB Performance Guide](https://duckdb.org/docs/stable/guides/performance/how_to_tune_workloads.html) (`documented`) warns against row-by-row inserts and recommends batching thousands of rows per transaction because its columnar row-group storage is tuned for bulk analytical ingestion.

### Why DuckDB wins cleanly once workloads shift to columnar scans

When queries scan millions of rows across a subset of columns (rolling 12-month cohorts, Parquet exports, window-function aggregations), DuckDB's vectorized columnar engine avoids reading unused columns and executes in parallel across CPU cores ([DuckDB Architecture Overview](https://duckdb.org/why_duckdb.html), `documented`). Crucially, DuckDB ships an official [`sqlite` extension](https://duckdb.org/docs/stable/core_extensions/sqlite.html) (`documented`) that can attach and query an existing SQLite database file directly without migrating the source of truth.

### Three-Signal Comparison & Items × Fields Matrix

| Candidate | Primary Workload Fit | Concurrency Model | Embedded Footprint | Direct SQLite Interop | Provenance |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **SQLite (WAL)** | Point reads, small OLTP writes ([SQLite Docs](https://www.sqlite.org/whentouse.html)) | Single writer + concurrent readers ([WAL Docs](https://www.sqlite.org/wal.html)) | ~1 MB shared library ([SQLite Footprint](https://www.sqlite.org/footprint.html)) | Native | `documented` |
| **DuckDB** | Vectorized OLAP scans, Parquet/CSV analytics ([Why DuckDB](https://duckdb.org/why_duckdb.html)) | Single read-write process or multi-process read-only ([Concurrency Docs](https://duckdb.org/docs/stable/connect/concurrency.html)) | Larger C++ binary + extensions ([DuckDB Install](https://duckdb.org/docs/installation/)) | Official `sqlite` scanner extension ([SQLite Ext](https://duckdb.org/docs/stable/core_extensions/sqlite.html)) | `documented` |
| **SQLite + DuckDB Read Sidecar** | Hybrid: SQLite owns writes; DuckDB reads when needed | Avoids dual-write sync hazards | Pay DuckDB binary cost only when analytical module is enabled | Native attach via `ATTACH ... (TYPE SQLITE)` ([SQLite Ext](https://duckdb.org/docs/stable/core_extensions/sqlite.html)) | `documented` |

- **Consensus:** Both ecosystems agree that row-oriented OLTP stores and columnar OLAP engines serve distinct access patterns rather than replacing each other ([SQLite Docs](https://www.sqlite.org/whentouse.html); [DuckDB Performance Guide](https://duckdb.org/docs/stable/guides/performance/how_to_tune_workloads.html), `documented`).
- **Split:** Teams split on whether to embed DuckDB upfront or defer it. The dividing constraint is dataset size and external file format support (Parquet/JSONL): below ~1M rows with proper covering indexes, SQLite handles aggregations without adding a second engine binary.
- **Outlier:** Running DuckDB as the sole OLTP backend for a desktop notes/task app is an anti-pattern—its row-group storage and process-exclusive write lock ([DuckDB Concurrency](https://duckdb.org/docs/stable/connect/concurrency.html), `documented`) penalize frequent single-row mutations and background CLI helpers.

## Counter-Evidence, Risks & Conflicts

- **Counter-evidence against deferring DuckDB:** If users import multi-gigabyte Parquet or CSV logs directly into the desktop app, SQLite's row-oriented table scans and lack of native Parquet support become an immediate bottleneck ([DuckDB Why DuckDB](https://duckdb.org/why_duckdb.html), `documented`).
- **Counter-evidence against attaching SQLite from DuckDB under heavy writes:** Reading an actively mutated SQLite WAL file from a separate engine requires careful transaction boundaries and read-only attachment to avoid lock contention ([DuckDB SQLite Extension](https://duckdb.org/docs/stable/core_extensions/sqlite.html), `documented`).
- **Hypothesis check:** Our counter-intuitive hypothesis—*"a single modern embedded OLAP engine can simplify a desktop stack by replacing SQLite"*—is **refuted** by DuckDB's own workload tuning and concurrency documentation (`documented`).

## Skip

- **Replacing SQLite with DuckDB as the primary app database** — Attractive for uniform SQL analytics, but wrong for high-frequency single-row mutations and multi-process CLI + GUI access constraints.
- **Bundling a client-server database (PostgreSQL / ClickHouse server)** — Eliminates embedded trade-offs on paper, but breaks zero-config offline desktop installation and daemon lifecycle simplicity.

## Couldn't Check

- **Exact p95 query latency on this specific app's real schema at 5M rows** — No target benchmark fixture was executed during this research pass; requires a 30-minute local profiling run on synthetic data (`measured` pending).
- **Exact notarized installer size delta on macOS universal binaries** — Depends on whether DuckDB extensions are bundled offline or fetched on demand.

## Next Step

Benchmark the top 5 slowest dashboard queries in SQLite (with covering indexes) against a 1M-row and 5M-row synthetic dataset; only introduce the DuckDB read-only sidecar if p95 latency crosses 300ms.

## Sources

- [SQLite Appropriate Uses](https://www.sqlite.org/whentouse.html) — Tier: `Primary` · Provenance: `documented` · Accessed: `2026-12-18`
- [SQLite Write-Ahead Logging (WAL)](https://www.sqlite.org/wal.html) — Tier: `Primary` · Provenance: `documented` · Accessed: `2026-12-18`
- [SQLite Library Footprint](https://www.sqlite.org/footprint.html) — Tier: `Primary` · Provenance: `documented` · Accessed: `2026-12-18`
- [DuckDB — Why DuckDB](https://duckdb.org/why_duckdb.html) — Tier: `Primary` · Provenance: `documented` · Accessed: `2026-12-18`
- [DuckDB Concurrency Documentation](https://duckdb.org/docs/stable/connect/concurrency.html) — Tier: `Primary` · Provenance: `documented` · Accessed: `2026-12-18`
- [DuckDB Workload Tuning Guide](https://duckdb.org/docs/stable/guides/performance/how_to_tune_workloads.html) — Tier: `Primary` · Provenance: `documented` · Accessed: `2026-12-18`
- [DuckDB Core SQLite Extension](https://duckdb.org/docs/stable/core_extensions/sqlite.html) — Tier: `Primary` · Provenance: `documented` · Accessed: `2026-12-18`
- [DuckDB Installation Overview](https://duckdb.org/docs/installation/) — Tier: `Primary` · Provenance: `documented` · Accessed: `2026-12-18`
