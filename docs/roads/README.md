# Road routing inputs

The complete calculations use the archived OpenStreetMap-derived physical road graph, its contraction-hierarchy index and the endpoint connectors. The graph has 84,938,909 nodes and 86,265,514 undirected edges. The endpoint registry contains 2,200 entries and 4,400 connectors. Distances are in kilometres.

`source_regions.csv` identifies the 423 regional extracts used to construct the graph. The retained road classes are motorway, trunk and primary, including their link roads. Segment distances use the original haversine weights. The archive contains the processed graph and edge weights used by the study, so model runs do not need to download current road extracts.

## Build and check

The query executable is written in Rust. Python manages the input manifests and subprocess communication. The bundled binary requires Linux x86-64 and glibc 2.34 or later. Use Rust 1.97 or later to rebuild it for an older Linux system or another supported platform.

```bash
python code/build_road_router.py
python code/road_model.py --full-hash
```

The build downloads the dependencies pinned by `code/road_router/Cargo.lock`. Use `--offline` when those dependencies are already in the Cargo cache. The build writes `bin/hydrogen-road-router`. A Linux x86-64 executable is included in the data archive; rebuild it on other supported systems or when changing the source. The check command reads the archived files but does not calculate routes or load the large graph into memory.

The complete model calls `road_model.build_runtime()`. This returns the road-query service module and its configuration. Absolute runtime paths are generated from the current project location in `results/road_runtime/`. There are no dependencies on the original analysis directory. `get_attachment_table()` returns the endpoint Parquet file and `get_graph_path()` returns the physical graph.

The data occupy about 19.44 GB before compression, mostly the contraction-hierarchy index. They are not needed for quick figure or supplementary-table reproduction. Starting the route service loads the large index and requires substantially more memory than the input checks.

## Files and quantities

| File | Content |
| --- | --- |
| `road_graph.ch.bin` | Contraction-hierarchy index for exact road queries |
| `road_graph.nkbg` | NetworKit representation of the complete undirected physical graph |
| `base_edge_pairs.npy` | Sorted base-graph edge keys, `min_node * base_node_count + max_node` |
| `base_edge_weights.npy` | Raw binary64 edge distances in kilometres, paired with edge keys |
| `delta_origin_nodes.npy`, `delta_destination_nodes.npy` | Additional physical edge endpoints |
| `delta_edge_weights.npy` | Raw binary64 distances for the additional edges in kilometres |
| `endpoint_attachments.parquet` | Endpoint identifiers, road-snap geometry and off-network access distances |
| `runtime_attachments.json` | Connector node identifiers, exact binary64 weights and integer lower weights |
| `overflow_bounds.json` | Recorded numerical bounds for the registered query components |
| `manifest.json` | File checksums, graph dimensions and numerical scale |

Connector integer weights use a scale of 10¹² units per kilometre. The corresponding raw binary64 weights are retained as hexadecimal bits. The query service returns an integer-distance lower bound and the raw-edge path distance. Off-network access is added separately by the model. The allowed distance difference remains 10⁻⁴ km.

The query source retains the road membership, distance weights, quantisation, path search and connector definitions used in the study.

## Attribution and licences

Contains data derived from [OpenStreetMap](https://www.openstreetmap.org/), © OpenStreetMap contributors. The road database and its derived index are available under the [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/). A copy is provided in `licenses/ODbL-1.0.txt`. These road data have their own licence, separate from the manuscript's figures and the authors' code.

The Rust dependencies and their notices are listed in `licenses/rust_dependencies.json`, with licence texts in `licenses/rust_dependencies/`. The unmodified source form of the `priority-queue` dependency is included under `code/road_router/third_party/`, together with its MPL 2.0 and LGPL notices. Other dependency source versions are identified by `Cargo.lock` and their registry checksums.
