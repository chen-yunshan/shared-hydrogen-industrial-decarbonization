# Transport and reference-cost models

The transport module evaluates eight complete delivery chains at a common industrial inlet of 30 bar absolute. The chains include gaseous and liquid hydrogen by road, ammonia and liquid organic hydrogen carriers by road, new hydrogen pipelines, and three maritime carrier chains. Costs include the required conversion, terminal, access, pressure-conditioning and recovery components.

The reference search uses the archived geographic eligibility catalogue, production costs and maritime-distance matrix. It compares integer equipment chains at 10, 30 and 100 kt of net hydrogen per year. The minimum transport cost and minimum complete delivery cost are separate objectives. Complete delivery cost includes hydrogen production before transport losses.

## Check the local installation

Run these commands from the extracted project directory.

```sh
python code/transport_model.py --help
python code/transport_model.py --check-inputs
python code/transport_model.py --check-inputs --reference
python code/transport_model.py --check-inputs --reference --pipeline-case joint_stress
python code/transport_model.py --check-inputs --reference --hours uniform3750
python code/run_reference_costs.py --check-inputs
```

Input checks verify file hashes and construct the model objects. They do not evaluate routes, rebuild distance matrices or solve allocation problems. The reference check reports 143 projects, 1,148 facilities, 286 production records and 899 ports.

## Recalculate reference costs

The batch command calculates all source–facility pairs. Its default scope is ALK and PEM under C0 and C1, at 30 kt per year.

```sh
python code/models/run_production.py --hours baseline --output results/production/baseline.json
python code/run_reference_costs.py --production-evidence results/production/baseline.json \
  --output-directory results/reference_baseline
python code/models/run_potential_supply.py \
  --bilateral results/reference_baseline/bilateral_reference_costs.parquet \
  --production results/production/baseline.json \
  --demand data/model_inputs/industrial_demand.csv \
  --output-directory results/potential_supply_baseline
```

The first command generates the production JSON used by the subsequent stages. Omit `--production-evidence` to use the archived production inputs and outputs. To reproduce all baseline transport scales, add `--reference-scales 10 30 100`. ALK and PEM impute only unspecified electrolysis technologies. C0 represents domestic connections and C1 permits cross-border connections. Existing technologies remain unchanged.

The joint pipeline comparison uses `--pipeline-case joint_stress`. It multiplies pipeline capital by 1.5 and uses a distance factor of 1.4, compared with 1.2 in the baseline. The uniform-hours comparison uses `--hours uniform3750`. Supply the production JSON calculated for 3,750 hours, or omit it to use the archived uniform-hours evidence. Both reference-cost comparisons use 30 kt per year. Each covers ALK and PEM under C0 and C1. The two sensitivities are separate comparisons.

Each configuration contains 164,164 source–facility pairs, including pairs without an eligible route. The default four configurations produce 656,656 rows. The output `bilateral_reference_costs.parquet` can be read directly by the potential-supply command. See `docs/reference_output_fields.csv` for fields and units. Potential supply uses the smallest recovery ratio among routes with equivalent minimum delivery costs. Unresolved searches retain their status and cannot enter potential-supply aggregation as established minima.

The calculation commits results after each completed facility. Add `--resume` with the same settings and output directory to continue an interrupted run. Input and scenario identities must match. `--export-only --output-directory PATH` regenerates the Parquet table from a completed checkpoint database without evaluating routes. The SQLite file retains winning-route evidence and equivalent minima for each pair.

For a selected subset, repeat `--facility FACILITY_ID` or `--supply SUPPLY_ID`. Identifiers are listed in `data/reference_model/industrial_facilities.csv` and `data/reference_model/production_evidence.json`. Subsets are useful for model inspection. Potential-supply aggregation requires the complete source–facility rectangle.

The lower-level command `code/transport_model.py --reference` also provides one-record-per-line JSON output for selected facilities. Use the batch command above for the full calculation and subsequent aggregation.

Reference searches and allocation calculations can be computationally expensive. Input checks verify dependencies and construct the model objects without running those calculations. Use the archived result tables for rapid reproduction of the figures and Supplementary Tables.

## Evaluate a specified transport chain

`python code/transport_model.py --request route.json --output results/route_cost.json` evaluates a supplied route without searching geographic alternatives. The request contains these fields.

| Field | Meaning |
|---|---|
| `technology_imputation` | `ALK` or `PEM` |
| `boundary` | `C0` or `C1` |
| `supply_id`, `facility_id` | Source and receiving-facility identifiers |
| `reference_scale_kt_y` | Net delivery of 10, 30 or 100 kt/year |
| `production_cost_usd2024_kg` | Source production cost per kilogram at the plant gate |
| `electricity_usd2024_kwh` | Prices for `SUPPLY`, `EXPORT_PORT`, `IMPORT_PORT` and `DEMAND` |
| `diesel_usd2024_l` | Road diesel price per litre |
| `route.mode` | `GH2_ROAD`, `LH2_ROAD`, `NH3_ROAD`, `LOHC_ROAD`, `GH2_PIPELINE_NEW`, `LH2_SEA_CHAIN`, `NH3_SEA_CHAIN` or `LOHC_SEA_CHAIN` |
| `route.direct_distance_km` | One-way distance for a direct road or pipeline chain |
| Maritime route fields | `export_port_id`, `import_port_id`, `origin_access`, `destination_access`, `origin_access_km`, `sea_km`, `destination_access_km` and `vessel_id` |

Maritime access options are `CARRIER_ROAD`, `GH2_ROAD` and `GH2_PIPELINE_NEW`. Vessel identifiers and their cost functions are retained in `code/model_engine/native`. The route-level command accepts supplied distances. Use the reference-search command to apply the study's geographic eligibility rules.

## Archived inputs and provenance

| Path | Role |
|---|---|
| `data/reference_model/gateway_catalog.json` | Project, facility and port eligibility, coordinates, road components and land-service regions |
| `data/reference_model/industrial_facilities.csv` | Facility identities, locations, process categories and demand |
| `data/model_inputs/industrial_demand.csv` | Facility demand and coordinates for candidate-supply aggregation |
| `data/reference_model/production_evidence.json` | Baseline production inputs and costs for both technology assumptions |
| `data/model_inputs/production_evidence_uniform.json` | Production inputs and costs under uniform annual operating hours |
| `data/reference_model/sea_distances` | Archived port-to-port distances and geographic identities |
| `data/reference_model/marine_lower_bounds` | Archived maritime lower-bound arrays used in the exact search |
| `data/reference_model/network` | Maritime edge and port source tables supporting the distance construction |
| `code/model_engine/cost_components` | Cost, pressure, mass-recovery and equipment formulas |
| `code/model_engine/gas_transport` | Adopted gaseous-hydrogen road-transport model |
| `code/model_engine/delivery_cost` | Complete-chain assembly including the ammonia air-separation component |

The geographic eligibility records, maritime network and distance matrix share consistent source identities. Input files are verified against `config/transport_files.json`. The maritime lower-bound arrays retain their numerical provenance; `config/reference_array_compatibility.json` binds them to the current runtime after interface-metadata edits that leave the cost formulas and array values unchanged.

Reference-cost and capacity-allocation calculations apply their respective pressure-conditioning functions through separate model entry points.

Parameter sources include HDSAM 5.5, HCSAM 2024 beta, the Joint Research Centre's 2022 assessment of hydrogen delivery options, and the corrected technology assumptions of Hampp, Düren and Brown. Detailed citations are in `docs/supplementary_bibliography.json`. HDSAM and HCSAM notices are retained in `docs/licenses`. The source workbooks and publisher reports are not runtime inputs.

This product includes software developed by the University of Chicago, as Operator of Argonne National Laboratory.

Geographic inputs retain their source-specific conditions. OpenStreetMap-derived road eligibility belongs to the ODbL data portion. Maritime source records are documented separately from the author-written code. See `docs/sources.csv` and `docs/transport_sources.csv` before redistributing third-party material.
