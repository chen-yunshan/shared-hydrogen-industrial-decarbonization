"""Generate the eleven supplementary tables from archived numerical summaries."""

from pathlib import Path
import argparse
import csv
import json


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def number(value, decimals=2):
    return f"{float(value):,.{decimals}f}"


def integer(value):
    return str(int(float(value)))


def paired(first, second, decimals):
    if abs(float(first) - float(second)) < 1e-6:
        return number(first, decimals)
    return number(first, decimals) + " / " + number(second, decimals)


def project_rows(data, bibliography):
    source_numbers = {entry["source_key"]: entry["supplementary_reference_number"]
                      for entry in bibliography}
    basis = {
        "2533": "Owner annual output; registered power",
        "1935": "Registered annual output; equivalent power",
        "2065": "Registered output and power",
        "2568": "Registered annual output; equivalent power",
        "2425": "Registered annual output; equivalent power",
        "1761": "Registered phase output; equivalent power",
        "2467": "10 kg day−1 and 100 kW from commissioning records",
        "1777": "Registered annual volume; equivalent power",
        "1124": "Owner annual output; registered power",
        "2686": "Owner annual volume and rated gas flow",
        "2236": "Owner and OECD output and power",
        "2126": "Registered output; owner rated gas flow",
        "1301": "Owner annual output; equivalent power",
        "2288": "Owner output and 15 operating plus one standby unit",
        "727": "Registered output and power",
    }
    rows = []
    for record in data:
        technology = record["technology_ALK_imputation"]
        if technology != record["technology_PEM_imputation"]:
            technology = "ALK / PEM"
        digits = 4 if float(record["operating_mw_ALK_imputation"]) < 0.01 else 3
        power = paired(record["operating_mw_ALK_imputation"],
                       record["operating_mw_PEM_imputation"], digits)
        hours = paired(record["equivalent_hours_ALK_imputation"],
                       record["equivalent_hours_PEM_imputation"], 0)
        citations = ",".join(str(source_numbers[key]) for key in record["source_keys"].split(";"))
        rows.append([
            record["project"] + "\n" + record["country"], technology,
            number(record["gross_hydrogen_t_per_year"], 3).rstrip("0").rstrip("."),
            power, hours, basis[record["source_record_id"]] + " [" + citations + "]",
        ])
    return rows


def generate_tables(root, output):
    data_dir = root / "data/supplementary"
    definitions = json.loads((root / "config/supplementary_table_definitions.json").read_text())
    bibliography = json.loads((root / "docs/supplementary_bibliography.json").read_text())

    def load(stem):
        return read_rows(data_dir / (stem + ".csv"))

    tables = {item["number"]: item.copy() for item in definitions}
    tables[3]["rows"] = project_rows(load("project_operating_conditions"), bibliography)
    tables[5]["rows"] = [
        [r["technology_imputation"], r["threshold_label"], number(r["threshold_usd2024_kg"], 4),
         integer(r["connected_facilities"]), number(r["connected_demand_percent"]),
         integer(r["ratio_ge1_facilities"]), number(r["potential_ratio_median_connected"], 3)]
        for r in load("threshold_response")
    ]
    tables[6]["rows"] = [
        [r["technology_imputation"], r["boundary"], number(r["q_ref_kt_y"], 0),
         integer(r["finite_cost_facilities"]), number(r["equal_weight_p50"]),
         integer(r["within_common_gate_n"]), number(r["within_common_gate_demand_pct"])]
        for r in load("reference_scale_summary")
    ]
    tables[7]["rows"] = []
    for r in load("uniform_hours_potential_supply"):
        for key, label in [("baseline", "Baseline"), ("uniform3750", "3,750 h")]:
            tables[7]["rows"].append([
                r["technology"] + " " + r["boundary_case"], label,
                integer(r["connected_facilities_" + key]), number(r["connected_demand_pct_global_" + key]),
                number(float(r["connected_potential_kg_y_median_" + key]) / 1e6),
                number(r["connected_ratio_median_" + key], 3),
                integer(r["shared_sources_" + key]) + " / " + integer(r["active_sources_" + key]),
                number(r["shared_capacity_pct_active_" + key]),
            ])
    tables[8]["rows"] = [
        [r["technology_imputation"] + " " + r["boundary"], integer(r["common_finite_n"]),
         number(r["median_cost_change"], 3), number(r["spearman_rho"], 3),
         number(r["baseline_gate_demand_pct"]), number(r["stress_gate_demand_pct"])]
        for r in load("pipeline_reference_cost_stress")
    ]
    pipeline_labels = {"baseline": "Baseline", "capital_1p5": "Capital ×1.5",
                       "distance_1p4": "Distance 1.40", "joint": "Joint"}
    tables[9]["rows"] = [
        [r["technology_imputation"] + " " + r["boundary"], pipeline_labels[r["pipeline_case"]],
         integer(r["served_n"]), number(r["net_kt_y"], 3), number(r["weighted_cost_usd2024_kg"]),
         number(r["below10_share_net_pct"]), number(r["top3_country_net_pct"])]
        for r in load("pipeline_allocation_summary")
    ]
    tables[10]["rows"] = []
    for r in load("uniform_hours_reference_costs"):
        for key, label in [("baseline", "Baseline"), ("uniform3750", "3,750 h")]:
            tables[10]["rows"].append([
                r["technology"] + " " + r["boundary_case"], label,
                integer(r["finite_facilities_" + key]), number(r["median_cost_" + key]),
                integer(r["below5_facilities_" + key]),
                number(r["cost_rank_spearman"], 3) if key == "uniform3750" else "—",
            ])
    tables[11]["rows"] = []
    for r in load("uniform_hours_allocation"):
        for key, label in [("baseline", "Baseline"), ("uniform3750", "3,750 h")]:
            tables[11]["rows"].append([
                r["technology"] + " " + r["boundary_case"], label,
                integer(r["served_facilities_" + key]), number(float(r["net_kg_y_" + key]) / 1e6, 3),
                number(r["weighted_cost_usd2024_kg_" + key]),
                number(r["below10_served_facility_pct_" + key]), number(r["below10_net_pct_" + key]),
                number(r["top3_net_pct_" + key]),
            ])

    output.mkdir(parents=True, exist_ok=True)
    for n, table in tables.items():
        with (output / f"Supplementary_Table_{n}.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(table["headers"])
            writer.writerows(table["rows"])
    (output / "table_titles_and_notes.json").write_text(json.dumps(
        [{k: v for k, v in table.items() if k != "rows"} for table in tables.values()],
        ensure_ascii=False, indent=2) + "\n")
    return tables


def descriptive_checks(root):
    data_dir = root / "data/supplementary"

    def load(stem):
        return read_rows(data_dir / (stem + ".csv"))

    project_inputs = load("uniform_hours_production_input_changes")
    project_pairs = load("uniform_hours_production_project_pairs")
    production = []
    for technology in ["ALK", "PEM"]:
        selected = [r for r in project_pairs if r["technology_imputation"] == technology]
        output = {"technology_imputation": technology, "projects": len(selected)}
        for suffix, label in [("ref", "baseline"), ("cmp", "uniform_hours")]:
            capacity = sum(float(r["plant_gate_kg_y_" + suffix]) for r in selected)
            expenditure = sum(float(r["plant_gate_kg_y_" + suffix]) *
                              float(r["lcoh_full_usd2024_kg_" + suffix]) for r in selected)
            output[label + "_plant_gate_kt_y"] = capacity / 1e6
            output[label + "_supply_weighted_production_cost_usd2024_kg"] = expenditure / capacity
        technology_inputs = [r for r in project_inputs if r["technology_imputation"] == technology]
        output["projects_with_changed_hours"] = sum(
            abs(float(r["baseline_hours"]) - float(r["scenario_hours"])) > 1e-6
            for r in technology_inputs)
        assert len(selected) == 143
        assert output["projects_with_changed_hours"] == 9
        production.append(output)

    country_rows = load("pipeline_country_net_delivery_ranks")
    groups = {}
    for r in country_rows:
        key = (r["pipeline_case"], r["technology_imputation"], r["boundary"])
        groups.setdefault(key, []).append(r)
    country_checks = []
    summary = load("pipeline_allocation_summary")
    for r in summary:
        key = (r["pipeline_case"], r["technology_imputation"], r["boundary"])
        countries = sorted(groups[key], key=lambda row: float(row["net_kt_y"]), reverse=True)
        total = sum(float(row["net_kt_y"]) for row in countries)
        top_share = 100 * sum(float(row["net_kt_y"]) for row in countries[:3]) / total
        assert abs(total - float(r["net_kt_y"])) < 1e-8
        assert abs(top_share - float(r["top3_country_net_pct"])) < 1e-8
        assert [row["iso3"] for row in countries[:3]] == ["CHN", "USA", "DEU"]
        country_checks.append({"pipeline_case": key[0], "technology_imputation": key[1],
                               "boundary": key[2], "top_three_share_percent": top_share,
                               "net_delivery_kt_y": total})

    threshold_rows = load("threshold_response")
    shortfalls = [100 * (1 - float(r["ratio_ge1_facilities"]) / float(r["connected_facilities"]))
                  for r in threshold_rows]
    return {"production_recalculated_from_project_pairs": production,
            "pipeline_country_concentration_recalculated": country_checks,
            "potential_supply_shortfall_range_percent": [min(shortfalls), max(shortfalls)],
            "verification_scope": "Archived-result aggregation and table reproduction; no scientific model was rerun."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    output = args.output or args.root / "results/supplementary_tables"
    tables = generate_tables(args.root, output)
    checks = descriptive_checks(args.root)
    (output / "descriptive_checks.json").write_text(json.dumps(checks, indent=2) + "\n")
    print(f"Generated {len(tables)} supplementary tables and verified project and country summaries.")


if __name__ == "__main__":
    main()
