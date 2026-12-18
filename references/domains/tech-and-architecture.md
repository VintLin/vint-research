# Domain Module: Tech & Architecture Research

Load this module **only** when the research question involves comparing libraries, frameworks, databases, infrastructure, protocols, architectural patterns, or auditing performance benchmarks.

---

## 1. Human-in-the-Loop Items × Fields Matrix (`Standard` / `Deep`)

When comparing **≥3 technical candidates**, avoid unstructured prose walls or missing dimensions:

1. **Propose the Matrix Skeleton early (end of Phase 0):**
   - **Items (Rows):** 3–6 serious candidates (including the status-quo / "do nothing" baseline when relevant).
   - **Fields (Columns):** 5–8 decision-critical axes tied to user constraints—never vanity feature checkboxes (e.g., *Latency p99*, *Operational Burden*, *Migration & Lock-in*, *Failure Modes*, *License / Cost*, *Ecosystem Maintenance*).
2. **Alignment rule:**
   - If the prompt already names the candidates and constraints, state your Items × Fields matrix upfront and proceed.
   - If the comparison set or primary trade-off is genuinely ambiguous, present the proposed Items × Fields matrix in one concise confirmation before launching parallel collectors.
3. **Cell discipline:** Every matrix cell carries an inline citation + provenance tag (`documented` | `read-in-source` | `measured`). Mark missing verified data explicitly as `Not verified`—never backfill from memory.
4. **Iterative extension (multi-turn):** When a follow-up asks to add new candidates (*add items*) or new evaluation axes (*add fields*), preserve all already-verified cells intact and run targeted collectors only for the newly added rows/columns before updating the recommendation.

---

## 2. Benchmark Skepticism Protocol

Vendor benchmarks are marketing until independently verified. Before citing any performance figure, check five factors:

| Factor | Question to Verify | Action if Missing |
| :--- | :--- | :--- |
| **Authorship** | Published by the vendor or an independent third party? | Vendor-only benchmarks cap at `Medium` (or `[Low Confidence]` if uncontested). |
| **Workload realism** | Synthetic micro-benchmark or production-like read/write mix? | State the exact workload shape alongside the number. |
| **Hardware & config** | Exact CPU/RAM, version numbers, default vs. tuned flags? | Note if competitor was tested with untuned defaults or stale versions. |
| **Cache state** | Cold start vs. warm cache? Single-node vs. distributed? | Never compare cold numbers from Source A against warm numbers from Source B. |
| **Reproducibility** | Is the benchmark repo public and runnable? | Prefer benchmarks with `read-in-source` harness inspection. |

---

## 3. Mandatory Architectural Risk Axes

Ensure your collectors (especially the Adversarial / Counter-Evidence Hunter) cover:
1. **Failure modes at scale:** Tail latency, memory blow-up, split-brain, cold starts, upgrade downtime, or data-corruption edge cases from real postmortems and GitHub Issues.
2. **Migration & exit cost:** Data-format lock-in, proprietary query/API semantics, rewrite blast radius if the team switches in 18 months.
3. **Operational & cognitive load:** Required infra components, observability maturity, debugging ergonomics, and team learning curve.
4. **Bus factor & lifecycle:** Maintainer concentration, release cadence, deprecation roadmap, and CVE response track record.

---

## 4. Domain-Specific Output Additions

- **Decision Recommendation:** Pick **one** stack/architecture, state the exact workload/team-size envelope where it wins, and name the concrete **tripwire metric** that would trigger revisiting the decision (e.g., *"revisit if write throughput exceeds 10k TPS"*).
- **Items × Fields Lookup Matrix:** Concise verified table placed as supporting evidence *after* the recommendation and argument-driven analysis (never as a substitute for prose reasoning).
- **Skip:** Strong candidates rejected because of specific constraints (cost, operational overhead, lock-in, immature ecosystem).
- **Next Step:** Recommend a time-boxed spike/benchmark on realistic target data if a decisive latency or compatibility question remains `Couldn't check`.
