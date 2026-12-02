# Figure reproduction

The seven scripts reproduce Figures 1–5 and Supplementary Figures 1–2 from the archived plotting tables. Figure 1 is a conceptual diagram. Its coordinates, connections and fills are illustrative. The other scripts plot formal model outputs and descriptive summaries.

Run from the project root using the Python environment specified by the main README.

```bash
python code/figures/prepare_basemap.py
python code/figures/render_all.py --quick
python code/figures/render_all.py
```

The map preparation command downloads the cited official EPS archive and converts its geometry. It requires Ghostscript (`gs`) in addition to the Python dependencies. It checks both the source archive and the resulting geometry against recorded hashes. Alternatively, pass `--archive /path/to/official_map.zip`. The map figures therefore require a one-time external download; the package is not entirely offline. Figures 1 and 3 and both supplementary figures do not require map preparation.

The quick rendering command writes PDF and preview PNG. Full rendering also writes editable SVG, 600 dpi RGB PNG and 600 dpi RGB TIFF. Outputs and automated geometry checks are written to `results/figures/`. Inputs in `data/figures/` are not modified. To render one figure, add `--figures figure_4`, for example. `--output-dir` changes the output location.

## Fonts

The manuscript artwork uses Arial. Font files are not distributed. The scripts use an installed Arial font when available, then Liberation Sans, then DejaVu Sans. An alternative font preserves the measured data and layout dimensions but can change text metrics. For an explicitly installed font directory, use `--font-dir /path/to/fonts`. To select an installed open font, use `--font "Liberation Sans"`.

## Evidence and files

| Figure | Evidence | Plotting data |
| --- | --- | --- |
| 1 | Input data, independent cost and allocation analyses, facility matching and spatial comparisons | `data/figures/figure_1/` |
| 2 | Reference-cost distributions and production/transport components | `data/figures/figure_2/` |
| 3 | Candidate supply, demand ratios, country comparisons and source sharing | `data/figures/figure_3/` |
| 4 | Allocated delivery, demand satisfaction and low-cost delivery concentration | `data/figures/figure_4/` |
| 5 | Domestic/cross-border comparisons and reference transport scales | `data/figures/figure_5/` |
| Supplementary 1 | Pipeline sensitivity of reference costs and allocated delivery | `data/figures/supplementary_figure_1/` |
| Supplementary 2 | Uniform operating-hour sensitivity across technology and connection cases | `data/figures/supplementary_figure_2/` |

`panel_data.csv` maps each panel to its inputs. `data_dictionary.csv` describes the fields and `data/figures/manifest.json` records row counts and checksums. Figure captions are supplied alongside this README. All coordinates, panel sizes, colour scales and numerical summaries follow the manuscript figures.

## Quantities and scenarios

- ALK and PEM impute unspecified electrolyser technology as alkaline or proton exchange membrane electrolysis. Known technologies retain their reported values.
- C0 allows domestic connections. C1 also allows cross-border connections.
- Reference costs use a stated annual net transport scale. Potential supply is evaluated per facility within a common reference-cost threshold. Shared sources can contribute to several facility candidate sets.
- Allocated net delivery accounts for shared project capacity and losses. It is not a sum of the per-facility potential quantities.
- `service_pct` is 100 times allocated net delivery divided by facility demand. Exact zeros are displayed separately where a logarithmic scale is used. Positive values below 0.01% use boundary markers or the lowest colour as explained in the captions.
- `*_pct` denotes a percentage; `*_pp` denotes a percentage-point change. `*_kg_y` and `*_kt_y` denote annual hydrogen mass. `*_usd2024_kg` denotes constant 2024 US dollars per kilogram of net hydrogen.
- Missing costs denote no finite reference route or no allocated delivery, as appropriate. They are not replaced by zero. Boolean fields distinguish supplied facilities and candidate eligibility.
- `demand_id`, `supply_id` and matrix row/column identifiers are stable matching keys. Facility and project names retain source spellings.
- Country and sector summaries use the denominators specified in each caption. Confidence intervals and inferential tests are not implied by descriptive quantiles or correlations.

## Drawing methods

Figure 3 draws its binary connection matrix as vector paths, preserving every cell and the original row and column order. Figure 4 uses categorical beeswarm offsets only along the sector direction. Bubble areas represent discrete annual net-delivery classes, rather than continuously proportional area. Figure 5 uses a reflected Gaussian kernel density for strictly positive paired cost reductions; exact zeros are counted separately. The scripts retain the original bandwidth, class boundaries and sample membership.

## Basemap and third-party code

The maps use China's Ministry of Natural Resources world standard map GS(2020)4392. The original boundary geometry is retained. Facility coordinates are registered against the map graticule; no unreported EPSG projection is assumed. The graticule calibration and original download address are documented in `assets/basemap/map_config.json`. The third-party EPS and derived boundary paths are not redistributed in this package. `prepare_basemap.py` writes the geometry to `data/external/basemap/` for local use. Consult the official source terms before redistributing map assets or thematic map figures.

The plotting helper `code/figures/vendor/nature_style.py` comes from [Alto-R/nature-figure-craft](https://github.com/Alto-R/nature-figure-craft), commit `48824bbd658ee610f62dc05d1dfdfce2c913096f`. Its MIT copyright and license are retained in that directory. No third-party example figures or documentation are included.

## Output verification

Run `python code/figures/check_outputs.py` after rendering. It checks plotting-table hashes and physical export dimensions. After full rendering, add `--require-full-exports` to check RGB PNG/TIFF dimensions and 600 dpi resolution, matching raster pixels, editable SVG text and the absence of raster images in SVG/PDF. With the recorded Arial font and dependency versions, add `--require-identical` to compare exported pixels with independent manuscript exports. Reference hashes contain no map artwork. Alternative font families can change the pixel hashes without changing measured values.
