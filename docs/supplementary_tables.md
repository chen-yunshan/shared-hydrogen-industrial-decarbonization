# Supplementary tables and descriptive results

Run from the project directory with Python 3.10 or later.

```bash
python code/reproduce_supplementary_tables.py
```

The command writes eleven CSV tables, their titles and notes, and independently
aggregated checks to `results/supplementary_tables/`. It uses only the Python
standard library. Use `--output DIRECTORY` to select another output location.

The input directory `data/supplementary/` contains 36 full-precision descriptive
tables. These are archived summaries of the completed analyses, including every
reported technology and connection-boundary comparison. The command reformats
the numerical tables for the supplement and recomputes selected project and
country totals. It does not rerun routing, production-cost optimization or
capacity allocation.

## Table correspondence

| Supplementary table | Input | Quantity represented |
| --- | --- | --- |
| 1 | `config/supplementary_table_definitions.json` | Fixed sector counts, demand totals and allocation bases |
| 2 | `config/supplementary_table_definitions.json` | Adopted production parameters |
| 3 | `project_operating_conditions.csv` | Annual output, operating power and equivalent hours for 15 documented projects |
| 4 | `config/supplementary_table_definitions.json` | Delivery-chain assumptions and cited component sources |
| 5 | `threshold_response.csv` | Candidate supply under six common cost thresholds |
| 6 | `reference_scale_summary.csv` | Reference-cost comparisons at 10, 30 and 100 kt per year |
| 7 | `uniform_hours_potential_supply.csv` | Candidate supply and shared sources under baseline and uniform hours |
| 8 | `pipeline_reference_cost_stress.csv` | Paired reference-cost changes under joint pipeline stress |
| 9 | `pipeline_allocation_summary.csv` | All 16 baseline and perturbed allocation configurations |
| 10 | `uniform_hours_reference_costs.csv` | Reference costs under baseline and uniform hours |
| 11 | `uniform_hours_allocation.csv` | Net delivery and its concentration under baseline and uniform hours |

Input CSV paths in this table are relative to `data/supplementary/`. Tables 1, 2
and 4 are inventories or parameter descriptions, not derived numerical results.
Their rows are stored as structured metadata. Reference numbers in the tables
and notes refer to `docs/supplementary_bibliography.json` and
`docs/supplementary_references.ris`.

The additional numerical files support the Supplementary Notes and both
supplementary figures. Their scope and row counts are listed in
`docs/supplementary_datasets.csv`; field names and units are listed in
`docs/supplementary_field_dictionary.csv`.

## Definitions and statistical denominators

- ALK and PEM identify the two technology imputations for projects without a
  recorded technology. Known project technologies remain unchanged.
- C0 permits domestic connections. C1 also permits cross-border connections,
  subject to the geographical eligibility rules.
- `baseline` uses the adopted project-specific hours. `uniform3750` columns
  evaluate all projects at 3,750 hours per year. In paired project records,
  `_ref` denotes baseline, `_cmp` uniform hours and `_delta` their difference.
- Pipeline cases are `baseline`, `capital_1p5`, `distance_1p4` and `joint`.
  The capital multiplier applies to pipe-body and land capital. The alternative
  pipeline distance factor is 1.40 rather than 1.20.
- Demand coverage uses the complete 101 Mt per year demand inventory of 1,148
  facilities. Facility counts refer to records, including distinct facilities
  at shared coordinates.
- Reference-cost means and quantiles use finite-cost facilities. Names beginning
  with `equal_weight` weight facilities equally; `demand_weighted` uses annual
  facility demand. All cost figures use constant 2024 US dollars per kilogram of
  hydrogen unless the field specifies an annual expenditure.
- Common thresholds are fixed from the demand-weighted, technology-open,
  cross-border cost distribution at 30 kt per year. The full-precision median
  threshold is retained in `threshold_definitions.csv`. The displayed value
  7.57 does not replace that numerical threshold.
- Potential supply is evaluated separately for each facility. Connected-facility
  medians use only facilities with at least one candidate source. A shared source
  has at least two candidate facilities; each source enters shared-capacity totals
  once. The capacity denominator is all active candidate sources.
- Capacity-allocation quantities use the independently solved allocation for the
  stated configuration. Net delivery is received hydrogen after chain losses.
  Mean allocated cost is weighted by net delivery. Below-10 groups use allocated
  cost strictly below 10 USD per kilogram. Their facility and delivery shares
  respectively use all supplied facilities and total net delivery.
- The three leading receiving countries are China, the United States and Germany.
  Country shares use the total net delivery within the same configuration.
- Spearman coefficients are descriptive paired rank correlations. Percentage
  differences are percentage points when subtracting two percentage-valued
  columns. Fields named `relative_change_pct` divide the change by the baseline.
- Empty cells denote unavailable or inapplicable quantities. They are not zeros.

Stable source and facility identifiers preserve joins between archived tables.
They are record identifiers, not a claim that records sharing a coordinate are
interchangeable physical assets.

## Independent descriptive checks

The script aggregates both sets of 143 project records to recover total
plant-gate supply and supply-weighted production cost. It checks that nine
projects change hours in each technology case. It also aggregates country
deliveries in all 16 pipeline configurations, verifies their totals against the
allocation summaries, and recovers the leading-country shares. Finally, it
computes the range of connected-facility shortfalls across the six thresholds.

These checks use archived numerical records rather than the rounded values in
the supplementary tables.
