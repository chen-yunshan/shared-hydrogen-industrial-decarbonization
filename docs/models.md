# Model calculations

The public entry points use the production, transport, candidate-search and
capacity-allocation implementations used for the manuscript. Inputs are resolved
from the release root. Run the commands below from that directory.

`ALK` and `PEM` assign the corresponding technology to projects with unspecified
electrolysers. Existing technology assignments are retained. `C0` permits domestic
connections and `C1` permits cross-border connections. Costs are in 2024 US dollars.
Annual hydrogen flows use kilograms per year unless a field states otherwise.

## Installation and input checks

Use Python 3.11 on Linux and install `requirements-models.txt`. The road routing
binary requires Linux x86-64 with glibc 2.34 or later. Rebuild it on an older
Linux system using the source and instructions in `docs/roads/README.md`.

```bash
python -m pip install -r requirements-models.txt
python code/models/run_production.py --check-inputs
python code/models/run_production.py --hours uniform --check-inputs
python code/run_reference_costs.py --check-inputs
python code/allocation_model.py --check-inputs
python code/allocation_model.py --hours uniform --check-inputs
python code/allocation_model.py --pipeline joint_stress --check-inputs
```

These checks read inputs and initialize model objects. They do not evaluate
transport routes or solve allocation problems. The road checks also confirm input
sizes, endpoint counts and the presence of the compiled router. Full road-file
hash checks are available through `code/road_model.py`.

## Production, reference costs and potential supply

The baseline production input covers 143 projects and both technology assumptions.
The uniform-hours input changes annual throughput to 3,750 operating hours while
retaining installed equipment, operating equipment and compressor design capacity.
It updates replacement hours and electricity-source weights consistently.

```bash
python code/models/run_production.py --hours baseline --output results/production_baseline.json
python code/run_reference_costs.py --reference-scales 10 30 100 --production-evidence results/production_baseline.json --output-directory results/reference_baseline
python code/models/run_potential_supply.py --bilateral results/reference_baseline/bilateral_reference_costs.parquet --production results/production_baseline.json --demand data/model_inputs/industrial_demand.csv --output-directory results/potential_baseline
```

Reference calculations default to all projects, all facilities and all four
technology–connection combinations. The scale arguments are net kilotonnes per
year. `--resume` resumes completed facility-level checkpoints. `--export-only`
exports a completed reference calculation without further route evaluation.

The 3,750-hour comparison uses 30 kt per year for reference costs and potential
supply. Both technology assumptions and connection settings are included.

```bash
python code/models/run_production.py --hours uniform --output results/production_uniform.json
python code/run_reference_costs.py --hours uniform3750 --reference-scales 30 --production-evidence results/production_uniform.json --output-directory results/reference_uniform
python code/models/run_potential_supply.py --bilateral results/reference_uniform/bilateral_reference_costs.parquet --production results/production_uniform.json --demand data/model_inputs/industrial_demand.csv --output-directory results/potential_uniform
```

Potential supply is an aggregation of bilateral reference costs and project
capacity. Its original common thresholds are supplied at full precision in
`config/cost_thresholds.json`. It performs no new transport search. Outputs contain
candidate connections, facility potential supply, source candidate demand and
aggregation checks. These facility-level potentials can share the same project
capacity and therefore are distinct from allocated delivery.

To aggregate the archived baseline results without recalculating costs, use

```bash
python code/models/run_potential_supply.py --bilateral data/results/baseline/bilateral_reference_costs.parquet --production data/results/baseline/project_production.parquet --demand data/model_inputs/industrial_demand.csv --output-directory results/potential_from_archive
```

## Shared-capacity allocation

Allocation uses project capacity and industrial demand directly. Its reference
flow is determined by available project capacity. It does not use a fixed reference
transport scale or a common-cost-threshold screen.

```bash
python code/allocation_model.py --technology ALK --boundary C0 --production-evidence results/production_baseline.json --output-directory results/allocation_baseline
python code/allocation_model.py --technology ALK --boundary C1 --production-evidence results/production_baseline.json --output-directory results/allocation_baseline
python code/allocation_model.py --technology PEM --boundary C0 --production-evidence results/production_baseline.json --output-directory results/allocation_baseline
python code/allocation_model.py --technology PEM --boundary C1 --production-evidence results/production_baseline.json --output-directory results/allocation_baseline
```

The entry point prepares candidate bounds and runs the reference allocation,
physical route construction, conditional transport-cost allocation, supply
accounting and result assembly in sequence. Completed stages are reused on
restart. The final `runs/C0_ALK/tables` directory, for example, contains allocated
routes, facility delivery, source allocation and the reference allocation summary.
Detailed route evidence and numerical certificates remain in the run directory.

For the uniform-hours comparison, repeat the four commands with `--hours uniform`,
`--production-evidence results/production_uniform.json` and a separate output
directory such as `results/allocation_uniform`. Omitting `--production-evidence`
uses the matching archived baseline or uniform production evidence shipped in the
release. Supplied production records must match the selected operating-hours case;
the input check rejects mismatched baseline and uniform-hours evidence.

## Pipeline assumptions

The baseline pipeline capital multiplier is 1.0 and its distance factor is 1.2.
`capital_stress` increases the former to 1.5, `distance_stress` increases the latter
to 1.4, and `joint_stress` applies both changes. Other transport components retain
their baseline definitions. Parameter values are in `config/scenarios.json`.

Reference costs use the joint comparison at 30 kt per year, for all four
technology–connection combinations.

```bash
python code/run_reference_costs.py --pipeline-case joint_stress --reference-scales 30 --production-evidence results/production_baseline.json --output-directory results/reference_pipeline_joint
```

For allocation, repeat the four technology–connection commands with
`--pipeline capital_stress`, `--pipeline distance_stress` or
`--pipeline joint_stress`, each in its own output directory. Pipeline comparisons
retain baseline project production. The operating-hours and pipeline comparisons
are separate scenarios.

## Computation and verification scope

The full calculations need substantially more memory and time than figure
reproduction. The allocation configuration requires at least 64 GiB of available
memory at startup and uses up to eight workers. A Linux server with 128 GiB RAM
and ample free output space is suitable. The road input component occupies about
19.45 GB. Runtime depends on the scenario and machine and can extend to many
hours. Resource limits and restart settings are in `config/allocation.json`.

The input checks cover model initialization and dependencies. They do not run
reference searches or allocation optimization. The quick workflow uses archived
results to regenerate figures, tables and descriptive summaries.

## Implementation and fields

`code/models` contains production accounting and potential-supply aggregation.
`code/model_engine/actual_delivery` contains transport components at allocated
flows. `conditional_allocation` contains conditional optimization and cost bounds.
`capacity_allocation` contains candidate search, flow allocation and numerical
bounds. The public scripts expose scientific scenario names.

Project and facility identifiers are stable opaque keys. `input_gross_capacity_kg_y`
is annual hydrogen output before production compression losses;
`plant_gate_capacity_kg_y` and `model_available_capacity_kg_y` give capacity after
those losses. `total_asset_mw_for_capex` includes standby equipment, whereas
`operating_mw_for_cost` is the operating electrolyser capacity. The stack-hours
field accounts for rotation across installed equipment. The electricity input
provides technology-specific prices and the eligible electricity-source set.
The technology parameter table supplies finance, equipment, replacement, water
and compression parameters. `logical_domain_census.csv` supplies expected
candidate counts for checking complete partitioning of the connection domain.
