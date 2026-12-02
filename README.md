# Shared green hydrogen supply and industrial decarbonization

Code and data for **Industrial decarbonization opportunities compete for shared green hydrogen supply**, by Yunshan Chen and Haoran Zhang.

The analysis connects 143 existing renewable hydrogen projects with 1,148
industrial facilities. It distinguishes reference delivery costs, candidate
supply relative to facility demand, and net delivery after allocation of shared
capacity. Domestic and cross-border connections are compared under technology,
transport-scale, pipeline-cost and operating-hour assumptions.

## Get started

The archive `shared-hydrogen-industrial-decarbonization-v1.0.0.zip` extracts to the
`shared-hydrogen-industrial-decarbonization/` directory.

The code repository and the data archive use the same directory structure.
The data archive includes the matching code snapshot. Extract that archive and
run the commands below from its top-level directory. A code-only checkout also
needs the matching `data/` directory from the archive.

The checked environment is Linux x86-64 with Python 3.11.15. Create an environment
with `conda env create -f environment.yml`, then activate it with
`conda activate shared-hydrogen-industrial-decarbonization`. Alternatively, install
`requirements.txt` for figure and table reproduction, or `requirements-models.txt`
for model input checks and calculation. System Ghostscript and an installed sans
serif font are needed for the map figures. The full allocation runtime uses a
Rust road-query program; a Linux x86-64 binary and its source are included.

```sh
python code/verify_archive.py
python code/figures/prepare_basemap.py
python code/reproduce.py
```

The first command checks archive file sizes and SHA-256 hashes. The second
downloads the cited official map and constructs the map geometry locally.
This one-time step requires internet access. The third generates seven figures,
eleven supplementary tables and numerical consistency checks. It reads archived
results and does not rerun the scientific models.

Quick figure output is PDF and preview PNG. For editable SVG, 600 dpi RGB PNG and RGB TIFF,
run `python code/reproduce.py --full-exports`. Generated files are placed in
`results/`. The 600 dpi PNG files match the format used in the manuscript Word
documents. The archived data are not overwritten.

The default reproduction command uses Liberation Sans. The manuscript uses Arial,
which is not distributed. If Arial is installed, add `--font Arial`; use
`--font-dir` to identify a directory of legally installed TTF files if needed.
With the recorded font and dependency versions, `python code/figures/check_outputs.py
--require-identical --require-full-exports` checks the manuscript preview and
600 dpi image pixels after full export. Alternate fonts
can change text appearance without changing values or figure dimensions.

To regenerate only the supplementary tables and numerical checks, run
`python code/reproduce.py --tables-only`.

## Contents

| Directory | Contents |
|---|---|
| `code/figures` | Figure preparation, plotting and output checks |
| `code/models` | Production cost and potential-supply aggregation |
| `code/model_engine` | Complete delivery chains, reference search and allocation algorithms |
| `code/road_router` | Road-query source and build information |
| `config` | Scientific scenarios and input checksums |
| `data/results` | Baseline and sensitivity result tables |
| `data/figures` | Direct source data for every figure panel |
| `data/supplementary` | Full-precision supplementary summaries and project records |
| `data/model_inputs`, `data/reference_model`, `data/allocation_model` | Processed project, facility and model inputs |
| `data/roads` | Prepared road network and query index, under ODbL |
| `docs` | Data dictionaries, sources, licences and calculation instructions |
| `reference` | Expected export dimensions and image hashes |

See `docs/result_data.md` for numerical definitions and denominators,
`docs/figures/panel_data.csv` for panel-level mapping, and
`docs/supplementary_tables.md` for supplementary table generation.

## Scientific calculations

The calculation path begins with the archived, processed project, facility and
network inventories. It does not require retrieving a changing version of an
upstream database. Provider versions and the preparation of the study inputs are
documented in the source records.

Input checks construct the scientific interfaces without searching delivery
routes or solving allocation problems.

```sh
python code/models/run_production.py --check-inputs
python code/models/run_production.py --hours uniform --check-inputs
python code/run_reference_costs.py --check-inputs
python code/allocation_model.py --check-inputs
```

The separate calculation stages are production, bilateral reference costs,
potential-supply aggregation, and shared-capacity allocation. Detailed commands,
scenario options and output schemas are in `docs/transport_and_reference_models.md`
and `docs/models.md`. The batch reference command covers both technology assumptions
and connection boundaries at 30 kt per year by default. It writes the complete
bilateral table required by the potential-supply command. Allocation uses its
separate entry point. Full computation can be expensive; archived results support
the rapid reproduction route above.

## Sources and reuse

Data sources include IEA, Climate TRACE, Global Energy Monitor, IRENA,
OpenStreetMap, Eurostat SeaRoute and the NGA World Port Index. Project-specific
sources and cost-model references are recorded in `docs/sources.csv` and the
accompanying bibliography. Additional transport-parameter sources are recorded in
`docs/transport_sources.csv`. Third-party licences apply to their respective
components. Road data derived from [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
remain under ODbL, separate from the analysis-code licence. SeaRoute/MARNET
licence notices and network provenance are retained with the source records.

The standard-map EPS, extracted map geometry and commercial fonts are not
redistributed. Map preparation supports the official download or an existing
official ZIP through `--archive`. This package therefore requires an external
map-preparation step, although the numerical analyses use bundled inputs.

The authors' original code is licensed under [MIT](LICENSE). Their original
generated results are licensed under [CC BY 4.0](LICENSE-DATA.md), within the
rights described there. See [LICENSING.md](LICENSING.md) for the distinction
between these materials and third-party components.

## Citation and acknowledgements

[CITATION.cff](CITATION.cff) records the study title, authors, affiliations and
software version. Code repository: [GitHub](https://github.com/chen-yunshan/shared-hydrogen-industrial-decarbonization).
Archive DOI: [10.5281/zenodo.24757044](https://doi.org/10.5281/zenodo.24757044).
Funding and computing support are listed in [ACKNOWLEDGEMENTS.md](ACKNOWLEDGEMENTS.md).
