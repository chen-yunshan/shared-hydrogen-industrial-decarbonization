# Archived model results

`data/results/` contains full-precision numerical results used in the paper.
`result_tables.csv` lists their contents, row counts and checksums.
`result_fields.csv` lists the columns, stored types and units.

The files are Apache Parquet tables. Read a table with
`pandas.read_parquet(path)` or any compatible Parquet reader.
Missing numerical costs remain missing; they do not represent zero cost.

## Comparisons

| Directory | Comparison |
|---|---|
| `baseline` | Project-specific operating hours and baseline pipeline assumptions |
| `uniform_hours` | All projects at 3,750 full-load hours per year |
| `pipeline_capital` | Pipe-body and land capital multiplied by 1.5, allocation |
| `pipeline_distance` | Pipeline distance factor increased from 1.20 to 1.40, allocation |
| `pipeline_joint` | Both pipeline changes, reference costs and allocation under all four technology–boundary combinations |

Baseline reference costs and potential supply cover 10, 30 and 100 kt yr−1.
New reference-cost sensitivities and uniform-hour potential supply use 30 kt yr−1.
Allocated delivery has no fixed reference-transport-scale dimension.
The common thresholds are in `config/cost_thresholds.json`.

## Identifiers and units

- `technology_imputation` is ALK or PEM. It changes the technology assigned to
  projects with unspecified technology; known technologies remain fixed.
- `boundary_case` is C0 for domestic connections or C1 for connections that also
  permit cross-border supply.
- `demand_id` and `supply_id` are stable facility and project identifiers.
  Candidate identifiers are opaque keys for the corresponding complete chains.
- `q_ref_net_kg_y` is the reference annual net hydrogen delivery in kilograms.
- Monetary amounts are in constant 2024 US dollars. A field ending in
  `usd2024_kg` is a unit cost per kilogram of net hydrogen unless explicitly
  identified as a plant-gate production cost.
- Mass fields ending in `kg_y` are kilograms per year. Plant-gate inputs and
  demand-inlet delivery are kept in separate columns.
- Longitude and latitude are decimal degrees. Country identifiers use ISO3 codes.

## Quantities

`reference_cost_usd2024_kg` is the least complete-chain reference cost for the
identified facility or source–facility pair. `minimum_tied_recovery` is the
conservative plant-gate-to-demand recovery across tied minimum-cost routes.
`minimum_certified` and `tied_recovery_certified` retain the numerical acceptance
flags used by the candidate-supply aggregation. `unresolved_count` counts
unresolved route alternatives. The accepted bilateral result tables have no
unresolved alternatives.

`reachable_supply_count` counts candidate projects within the specified absolute
threshold. `potential_deliverable_supply_kg_y` sums their capacities after
reference-chain losses for one facility. `potential_supply_to_demand_ratio`
divides that quantity by the facility's annual demand. A project can be a
candidate for several facilities. Candidate quantities are not additive across
facilities.

`actual_net_kg_y` is allocated hydrogen received at the demand inlet.
`demand_cap_kg_y` is annual facility demand. Demand satisfaction is their ratio.
Multiplying the ratio by 100 gives the percentage displayed in the figures.
`average_delivery_usd2024_kg` divides annual complete-chain expenditure by
allocated net delivery and is missing for unsupplied facilities.
`selected_*` columns refer to the preceding connection-selection stage.

`finite_cost` and `no_eligible_route` distinguish reference-cost availability.
`connected` and `no_candidate_within_threshold` distinguish candidate supply.
Allocation service labels retain the original model classification; the
delivered quantity is the authoritative numerical value for aggregation.

## Statistical denominators

Reference-cost distributions use facilities with finite costs. Candidate-supply
medians use facilities with at least one candidate at the stated threshold.
Demand coverage divides the demand of included facilities by total modelled
demand. Allocated cost distributions use supplied facilities, with either equal
facility weights or allocated-net-delivery weights as specified in each caption.
Source-sharing capacity counts each active project once.

`code/check_result_links.py` matches the plotted facility quantities in Figures
2–4 to these tables. Figure-specific source tables and panel mappings are in
`data/figures/` and `docs/figures/`. Supplementary sensitivity summaries and table
generation are documented separately in `docs/supplementary_tables.md`.
