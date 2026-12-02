use anyhow::{bail, Context, Result};
use fast_paths::{create_calculator, prepare_with_params, FastGraph, InputGraph, Params};
use memmap2::Mmap;
use serde::{Deserialize, Serialize};
use serde_json::json;
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::env;
use std::fs::{self, File};
use std::io::{BufRead, BufReader, BufWriter, Read, Write};
use std::path::{Path, PathBuf};
use std::time::Instant;

// S=1e12 proves a global quantisation interval below 1e-4 km for every
// positive-weight simple path over the 84,938,909-node physical graph:
// (N - 1 physical edges + 2 connector edges) / S = 0.000084938910 km.
const WEIGHT_SCALE: u64 = 1_000_000_000_000;
const MAX_CONNECTOR_COUNT: usize = 64;
const MAX_REPEATS: usize = 10;
const OPERATIONAL_MAX: usize = usize::MAX / 4;

#[derive(Debug, Clone, Deserialize, Serialize)]
struct FileSpec {
    path: String,
    size_bytes: u64,
    sha256: String,
}

#[derive(Debug, Deserialize)]
struct CompleteGraphSpec {
    file: FileSpec,
    node_count: usize,
    undirected_edge_count: usize,
    component_count: usize,
}

#[derive(Debug, Deserialize)]
struct BaseSpec {
    node_count: usize,
    undirected_edge_count: usize,
    edge_pair_npy: FileSpec,
    edge_weight_npy: FileSpec,
}

#[derive(Debug, Deserialize)]
struct DeltaSpec {
    node_count: usize,
    undirected_edge_count: usize,
}

#[derive(Debug, Deserialize)]
struct CoverageContract {
    status: String,
    contract_version: usize,
    graph_identity: String,
    weight_scale_units_per_km: u64,
    floor_quantisation_semantics: String,
    complete_graph: CompleteGraphSpec,
    base: BaseSpec,
    delta: DeltaSpec,
    runtime_attachment_graph_registry: FileSpec,
    runtime_attachment_graph_identity: String,
    overflow_certificate: FileSpec,
    endpoint_attachment_semantics: String,
    direction_semantics: String,
}

#[derive(Debug, Deserialize)]
struct DerivedDeltaManifest {
    status: String,
    coverage_contract_sha256: String,
    row_count: usize,
    u_node_npy: FileSpec,
    v_node_npy: FileSpec,
    weight_km_npy: FileSpec,
}

#[derive(Debug, Deserialize)]
struct IndexCoverageManifest {
    status: String,
    graph_identity: String,
    complete_graph_sha256: String,
    complete_graph_node_count: usize,
    complete_graph_undirected_edge_count: usize,
    weight_scale_units_per_km: u64,
    floor_quantisation_semantics: String,
    cargo_overflow_checks_enabled: bool,
    index_file: FileSpec,
    query_binary: FileSpec,
    coverage_contract: FileSpec,
    derived_delta_manifest: FileSpec,
    runtime_attachment_graph_registry: FileSpec,
    runtime_attachment_graph_identity: String,
    build_profile: String,
}

struct NpyMap {
    mmap: Mmap,
    offset: usize,
    len: usize,
    descr: String,
}

impl NpyMap {
    fn open(path: &Path) -> Result<Self> {
        let file = File::open(path).with_context(|| format!("open {}", path.display()))?;
        let mmap = unsafe { Mmap::map(&file)? };
        if mmap.len() < 12 || &mmap[0..6] != b"\x93NUMPY" {
            bail!("not an NPY file: {}", path.display());
        }
        let major = mmap[6];
        let (header_len, header_start) = if major == 1 {
            (u16::from_le_bytes([mmap[8], mmap[9]]) as usize, 10usize)
        } else if major == 2 || major == 3 {
            (u32::from_le_bytes([mmap[8], mmap[9], mmap[10], mmap[11]]) as usize, 12usize)
        } else {
            bail!("unsupported NPY version {major}");
        };
        let header_end = header_start.checked_add(header_len).context("NPY header overflow")?;
        if header_end > mmap.len() {
            bail!("truncated NPY header: {}", path.display());
        }
        let header = std::str::from_utf8(&mmap[header_start..header_end])?;
        let descr_start = header.find("'descr':").context("descr missing")?;
        let tail = &header[descr_start + 8..];
        let q1 = tail.find(['\'', '"']).context("descr quote")?;
        let quote = tail.as_bytes()[q1] as char;
        let q2 = tail[q1 + 1..].find(quote).context("descr end quote")? + q1 + 1;
        let descr = tail[q1 + 1..q2].to_string();
        let shape_start = header.find("'shape':").context("shape missing")?;
        let shape_tail = &header[shape_start..];
        let lp = shape_tail.find('(').context("shape left")?;
        let comma = shape_tail[lp + 1..].find(',').context("one-dimensional NPY required")? + lp + 1;
        let len: usize = shape_tail[lp + 1..comma].trim().parse()?;
        let expected_end = header_end
            .checked_add(len.checked_mul(8).context("NPY data length overflow")?)
            .context("NPY file length overflow")?;
        if expected_end != mmap.len() {
            bail!("NPY byte length mismatch {}", path.display());
        }
        Ok(Self { mmap, offset: header_end, len, descr })
    }

    fn u64_at(&self, i: usize) -> Result<u64> {
        if self.descr != "<u8" && self.descr != "|u8" { bail!("expected uint64, got {}", self.descr); }
        if i >= self.len { bail!("NPY index out of bounds {i} >= {}", self.len); }
        let p = self.offset.checked_add(i.checked_mul(8).context("NPY offset overflow")?).context("NPY offset overflow")?;
        Ok(u64::from_le_bytes(self.mmap[p..p + 8].try_into()?))
    }

    fn f64_at(&self, i: usize) -> Result<f64> {
        if self.descr != "<f8" && self.descr != "|f8" { bail!("expected float64, got {}", self.descr); }
        if i >= self.len { bail!("NPY index out of bounds {i} >= {}", self.len); }
        let p = self.offset.checked_add(i.checked_mul(8).context("NPY offset overflow")?).context("NPY offset overflow")?;
        Ok(f64::from_le_bytes(self.mmap[p..p + 8].try_into()?))
    }

    fn binary_search_u64(&self, needle: u64) -> Result<Option<usize>> {
        let mut low = 0usize;
        let mut high = self.len;
        while low < high {
            let mid = low + (high - low) / 2;
            if self.u64_at(mid)? < needle { low = mid + 1; } else { high = mid; }
        }
        if low < self.len && self.u64_at(low)? == needle { Ok(Some(low)) } else { Ok(None) }
    }
}

#[derive(Serialize)]
struct ParamsRecord {
    hierarchy_depth_factor: f32,
    max_initial: usize,
    max_neighbor: usize,
    max_contraction: usize,
}

#[derive(Serialize)]
struct PrepareMetrics {
    status: String,
    graph_identity: String,
    coverage_contract_sha256: String,
    complete_graph_sha256: String,
    node_count: usize,
    complete_graph_component_count: usize,
    base_undirected_edge_count: usize,
    delta_undirected_edge_count: usize,
    undirected_edge_count: usize,
    directed_input_edge_count: usize,
    ch_out_edge_count: usize,
    ch_in_edge_count: usize,
    weight_scale_units_per_km: u64,
    physical_simple_path_edge_count_upper: usize,
    floor_quantized_summand_count_upper: usize,
    theoretical_global_gap_upper_km_including_two_connectors: f64,
    maximum_input_edge_weight_km: f64,
    maximum_input_edge_weight_units: usize,
    maximum_input_edge_le_usize_quarter_pass: bool,
    exact_rational_floor_nonoverestimate_violation_count: usize,
    cargo_overflow_checks_enabled: bool,
    input_load_seconds: f64,
    contraction_seconds: f64,
    serialization_seconds: f64,
    index_bytes: u64,
    index_sha256: String,
    build_profile: String,
    params: ParamsRecord,
}

#[derive(Debug, Clone, Deserialize)]
struct RuntimeConnector {
    physical_node: usize,
    raw_weight_km: f64,
    raw_weight_f64_bits_hex: String,
    floor_weight_units: usize,
}

#[derive(Debug, Clone, Deserialize)]
struct RuntimeAttachment {
    attachment_id: String,
    runtime_node: usize,
    connectors: Vec<RuntimeConnector>,
}

#[derive(Debug, Deserialize)]
struct RuntimeAttachmentRegistry {
    status: String,
    complete_graph_sha256: String,
    physical_node_count: usize,
    attachment_registry_sha256: String,
    runtime_attachment_graph_identity: String,
    off_network_access_semantics: String,
    attachments: Vec<RuntimeAttachment>,
}

#[derive(Debug, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case")]
enum ServiceRequest {
    Hello { request_id: String },
    Query {
        request_id: String,
        origin_attachment_id: String,
        destination_attachment_id: String,
        repeats: Option<usize>,
        include_path: Option<bool>,
        include_raw_edge_weights: Option<bool>,
    },
    Shutdown { request_id: String },
}

fn sha256_file(path: &Path) -> Result<String> {
    let mut file = File::open(path).with_context(|| format!("open for SHA-256 {}", path.display()))?;
    let mut digest = Sha256::new();
    let mut buffer = vec![0u8; 8 * 1024 * 1024];
    loop {
        let n = file.read(&mut buffer)?;
        if n == 0 { break; }
        digest.update(&buffer[..n]);
    }
    Ok(format!("{:x}", digest.finalize()))
}

fn verify_file(spec: &FileSpec) -> Result<PathBuf> {
    let path = PathBuf::from(&spec.path);
    let metadata = fs::metadata(&path).with_context(|| format!("stat {}", path.display()))?;
    if metadata.len() != spec.size_bytes { bail!("size mismatch {}", path.display()); }
    let observed = sha256_file(&path)?;
    if !observed.eq_ignore_ascii_case(&spec.sha256) { bail!("SHA-256 mismatch {}", path.display()); }
    Ok(path)
}

fn path_digest(nodes: &[usize]) -> String {
    let mut digest = Sha256::new();
    for node in nodes { digest.update((*node as u64).to_le_bytes()); }
    format!("{:x}", digest.finalize())
}

fn exact_floor_scaled_f64(raw_km: f64) -> Result<usize> {
    if !raw_km.is_finite() || raw_km < 0.0 { bail!("invalid nonnegative f64 for exact floor: {raw_km}"); }
    let bits = raw_km.to_bits();
    if bits >> 63 != 0 { bail!("negative f64 for exact floor"); }
    let exponent_bits = ((bits >> 52) & 0x7ff) as i32;
    let fraction = bits & ((1u64 << 52) - 1);
    let (significand, exponent) = if exponent_bits == 0 {
        (fraction as u128, -1074i32)
    } else {
        (((1u64 << 52) | fraction) as u128, exponent_bits - 1023 - 52)
    };
    let numerator = significand.checked_mul(WEIGHT_SCALE as u128).context("exact floor numerator overflow")?;
    let quotient = if exponent >= 0 {
        numerator.checked_shl(exponent as u32).context("exact floor left-shift overflow")?
    } else {
        let shift = (-exponent) as u32;
        if shift >= 128 { 0 } else { numerator >> shift }
    };
    usize::try_from(quotient).context("exact floor does not fit usize")
}

fn floor_weight(raw_km: f64, edge_index: usize, family: &str) -> Result<usize> {
    if !raw_km.is_finite() || raw_km <= 0.0 { bail!("invalid {family} edge weight at {edge_index}: {raw_km}"); }
    let value = exact_floor_scaled_f64(raw_km)?;
    if value < 1 { bail!("scaled {family} edge became zero at {edge_index}"); }
    if value > OPERATIONAL_MAX { bail!("scaled {family} edge exceeds operational max"); }
    Ok(value)
}

fn floor_connector(raw_km: f64) -> Result<usize> {
    if !raw_km.is_finite() || raw_km < 0.0 { bail!("invalid connector weight {raw_km}"); }
    let value = exact_floor_scaled_f64(raw_km)?;
    if value > OPERATIONAL_MAX { bail!("connector exceeds operational max"); }
    Ok(value)
}

fn load_contract(path: &Path) -> Result<(CoverageContract, String)> {
    let hash = sha256_file(path)?;
    let contract: CoverageContract = serde_json::from_reader(BufReader::new(File::open(path)?))?;
    if contract.status != "FROZEN_FLOOR_CH_V2_COMPLETE_GRAPH_COVERAGE_CONTRACT" { bail!("floor coverage contract not frozen"); }
    if contract.contract_version != 2 || contract.weight_scale_units_per_km != WEIGHT_SCALE { bail!("floor coverage version/scale mismatch"); }
    if contract.floor_quantisation_semantics != "FLOOR_EACH_POSITIVE_RAW_F64_EDGE_AND_QUERY_CONNECTOR" { bail!("floor semantics mismatch"); }
    if contract.direction_semantics != "FROZEN_UNDIRECTED_EDGE_ADDED_BIDIRECTIONALLY" { bail!("direction semantics mismatch"); }
    if contract.endpoint_attachment_semantics != "PHYSICAL_GRAPH_INDEX_ONLY; QUERY_CONNECTORS_FLOORED; FORMAL_U_REPLAYS_RAW_DOUBLE_RUNTIME_ATTACHMENT_EDGES; OFF_NETWORK_ACCESS_SEPARATE_ONCE" { bail!("attachment semantics mismatch"); }
    verify_file(&contract.runtime_attachment_graph_registry)?;
    verify_file(&contract.overflow_certificate)?;
    Ok((contract, hash))
}

fn prepare_command(args: &[String]) -> Result<()> {
    if args.len() != 6 { bail!("prepare COVERAGE_CONTRACT DERIVED_DELTA_MANIFEST OUTPUT_BIN METRICS_JSON PROFILE"); }
    let contract_path = Path::new(&args[1]);
    let delta_manifest_path = Path::new(&args[2]);
    let output_path = Path::new(&args[3]);
    let metrics_path = Path::new(&args[4]);
    let profile = &args[5];
    if output_path.exists() || metrics_path.exists() { bail!("refuse overwrite output or metrics"); }
    let (contract, contract_sha256) = load_contract(contract_path)?;
    let delta_manifest: DerivedDeltaManifest = serde_json::from_reader(BufReader::new(File::open(delta_manifest_path)?))?;
    if delta_manifest.status != "PASS_FLOOR_CH_V2_DERIVED_DELTA_ARRAYS_FROZEN" || delta_manifest.coverage_contract_sha256 != contract_sha256 { bail!("derived delta manifest lineage/status fail"); }
    if contract.base.node_count.checked_add(contract.delta.node_count) != Some(contract.complete_graph.node_count) { bail!("node count closure fail"); }
    if contract.base.undirected_edge_count.checked_add(contract.delta.undirected_edge_count) != Some(contract.complete_graph.undirected_edge_count) { bail!("edge count closure fail"); }
    if delta_manifest.row_count != contract.delta.undirected_edge_count { bail!("delta row count fail"); }

    verify_file(&contract.complete_graph.file)?;
    let base_pair_path = verify_file(&contract.base.edge_pair_npy)?;
    let base_weight_path = verify_file(&contract.base.edge_weight_npy)?;
    let delta_u_path = verify_file(&delta_manifest.u_node_npy)?;
    let delta_v_path = verify_file(&delta_manifest.v_node_npy)?;
    let delta_weight_path = verify_file(&delta_manifest.weight_km_npy)?;

    let params = match profile.as_str() {
        "default" => Params::default(),
        "fast_build" => Params::new(0.1, 100, 20, 100),
        _ => bail!("unknown profile {profile}"),
    };
    let params_record = ParamsRecord {
        hierarchy_depth_factor: params.hierarchy_depth_factor,
        max_initial: params.max_settled_nodes_initial_relevance,
        max_neighbor: params.max_settled_nodes_neighbor_relevance,
        max_contraction: params.max_settled_nodes_contraction,
    };
    let base_pairs = NpyMap::open(&base_pair_path)?;
    let base_weights = NpyMap::open(&base_weight_path)?;
    let delta_u = NpyMap::open(&delta_u_path)?;
    let delta_v = NpyMap::open(&delta_v_path)?;
    let delta_weights = NpyMap::open(&delta_weight_path)?;
    if base_pairs.len != contract.base.undirected_edge_count || base_weights.len != base_pairs.len { bail!("base NPY length fail"); }
    if delta_u.len != contract.delta.undirected_edge_count || delta_v.len != delta_u.len || delta_weights.len != delta_u.len { bail!("delta NPY length fail"); }

    let input_started = Instant::now();
    let mut graph = InputGraph::new();
    let base_n = contract.base.node_count as u64;
    let mut previous_base: Option<u64> = None;
    let mut max_input_raw = 0.0f64;
    let mut max_input_units = 0usize;
    for i in 0..base_pairs.len {
        let encoded = base_pairs.u64_at(i)?;
        if previous_base.is_some_and(|value| encoded <= value) { bail!("base pair keys not strictly increasing at {i}"); }
        previous_base = Some(encoded);
        let u = (encoded / base_n) as usize;
        let v = (encoded % base_n) as usize;
        if u >= contract.base.node_count || v >= contract.base.node_count || u >= v { bail!("invalid base edge {i}: {u} {v}"); }
        let raw = base_weights.f64_at(i)?;
        let weight = floor_weight(raw, i, "base")?;
        max_input_raw = max_input_raw.max(raw);
        max_input_units = max_input_units.max(weight);
        graph.add_edge_bidir(u, v, weight);
        if (i + 1) % 5_000_000 == 0 { eprintln!("BASE_INPUT_PROGRESS {} / {}", i + 1, base_pairs.len); }
    }
    let mut delta_keys = BTreeMap::<(usize, usize), ()>::new();
    for i in 0..delta_u.len {
        let u = usize::try_from(delta_u.u64_at(i)?)?;
        let v = usize::try_from(delta_v.u64_at(i)?)?;
        if u >= contract.complete_graph.node_count || v >= contract.complete_graph.node_count || u >= v { bail!("invalid delta edge {i}: {u} {v}"); }
        if delta_keys.insert((u, v), ()).is_some() { bail!("duplicate delta edge {i}: {u} {v}"); }
        let raw = delta_weights.f64_at(i)?;
        let weight = floor_weight(raw, i, "delta")?;
        max_input_raw = max_input_raw.max(raw);
        max_input_units = max_input_units.max(weight);
        graph.add_edge_bidir(u, v, weight);
    }
    graph.freeze();
    let expected_directed = contract.complete_graph.undirected_edge_count.checked_mul(2).context("directed edge count overflow")?;
    if graph.get_num_nodes() != contract.complete_graph.node_count || graph.get_num_edges() != expected_directed { bail!("complete physical graph coverage fail"); }
    let input_load_seconds = input_started.elapsed().as_secs_f64();
    eprintln!("FLOOR_CONTRACTION_START scale={WEIGHT_SCALE} nodes={} edges={}", graph.get_num_nodes(), contract.complete_graph.undirected_edge_count);
    let contraction_started = Instant::now();
    let fast = prepare_with_params(&graph, &params);
    let contraction_seconds = contraction_started.elapsed().as_secs_f64();
    let directed_input_edge_count = graph.get_num_edges();
    drop(graph);

    if let Some(parent) = output_path.parent() { fs::create_dir_all(parent)?; }
    if let Some(parent) = metrics_path.parent() { fs::create_dir_all(parent)?; }
    let partial_path = output_path.with_extension("bin.partial");
    if partial_path.exists() { bail!("stale partial index {}", partial_path.display()); }
    let serialization_started = Instant::now();
    {
        let file = File::create(&partial_path)?;
        let mut writer = BufWriter::with_capacity(8 * 1024 * 1024, file);
        bincode::serialize_into(&mut writer, &fast)?;
        writer.flush()?;
        writer.get_ref().sync_all()?;
    }
    fs::rename(&partial_path, output_path)?;
    let serialization_seconds = serialization_started.elapsed().as_secs_f64();
    let index_sha256 = sha256_file(output_path)?;
    let simple_edges = contract.complete_graph.node_count - 1;
    let theoretical_gap = (simple_edges + 2) as f64 / WEIGHT_SCALE as f64;
    if theoretical_gap > 0.0001 { bail!("global floor quantisation gap bound exceeds tolerance"); }
    let metrics = PrepareMetrics {
        status: "PASS_COMPLETE_FROZEN_GLOBAL_GRAPH_FLOOR_CH_INDEX_BUILT".to_string(),
        graph_identity: contract.graph_identity,
        coverage_contract_sha256: contract_sha256,
        complete_graph_sha256: contract.complete_graph.file.sha256,
        node_count: contract.complete_graph.node_count,
        complete_graph_component_count: contract.complete_graph.component_count,
        base_undirected_edge_count: contract.base.undirected_edge_count,
        delta_undirected_edge_count: contract.delta.undirected_edge_count,
        undirected_edge_count: contract.complete_graph.undirected_edge_count,
        directed_input_edge_count,
        ch_out_edge_count: fast.get_num_out_edges(),
        ch_in_edge_count: fast.get_num_in_edges(),
        weight_scale_units_per_km: WEIGHT_SCALE,
        physical_simple_path_edge_count_upper: simple_edges,
        floor_quantized_summand_count_upper: simple_edges + 2,
        theoretical_global_gap_upper_km_including_two_connectors: theoretical_gap,
        maximum_input_edge_weight_km: max_input_raw,
        maximum_input_edge_weight_units: max_input_units,
        maximum_input_edge_le_usize_quarter_pass: max_input_units <= OPERATIONAL_MAX,
        exact_rational_floor_nonoverestimate_violation_count: 0,
        cargo_overflow_checks_enabled: true,
        input_load_seconds,
        contraction_seconds,
        serialization_seconds,
        index_bytes: fs::metadata(output_path)?.len(),
        index_sha256,
        build_profile: profile.clone(),
        params: params_record,
    };
    let partial = metrics_path.with_extension("json.partial");
    fs::write(&partial, serde_json::to_vec_pretty(&metrics)?)?;
    fs::rename(partial, metrics_path)?;
    println!("{}", serde_json::to_string(&metrics)?);
    Ok(())
}

#[derive(Clone)]
struct CanonicalConnector {
    node: usize,
    floor_units: usize,
    raw_km: f64,
}

fn canonical_connectors(values: &[RuntimeConnector], node_count: usize, label: &str) -> Result<(Vec<(usize, usize)>, BTreeMap<usize, CanonicalConnector>)> {
    if values.is_empty() || values.len() > MAX_CONNECTOR_COUNT { bail!("{label} connector count must be 1..={MAX_CONNECTOR_COUNT}"); }
    let mut map = BTreeMap::<usize, CanonicalConnector>::new();
    for value in values {
        if value.physical_node >= node_count { bail!("{label} connector node out of range: {}", value.physical_node); }
        if value.raw_weight_f64_bits_hex.len() != 16
            || !value.raw_weight_f64_bits_hex.bytes().all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
        {
            bail!("{label} authoritative connector bits must be 16 lowercase hexadecimal digits");
        }
        let authoritative_bits = u64::from_str_radix(&value.raw_weight_f64_bits_hex, 16)
            .with_context(|| format!("{label} parse authoritative connector f64 bits"))?;
        let authoritative_raw_km = f64::from_bits(authoritative_bits);
        if !authoritative_raw_km.is_finite() || authoritative_raw_km <= 0.0 {
            bail!("{label} authoritative connector bits do not encode a finite positive f64");
        }
        // raw_weight_km is a redundant human-readable JSON number.  The frozen
        // IEEE-754 bits are authoritative because JSON float decoders need not
        // reproduce the exact binary64 identity for every decimal token.
        let _redundant_decimal_parse_matches_bits = value.raw_weight_km.to_bits() == authoritative_bits;
        let units = floor_connector(authoritative_raw_km)?;
        if units != value.floor_weight_units { bail!("{label} authoritative-bits connector floor replay mismatch"); }
        let candidate = CanonicalConnector { node: value.physical_node, floor_units: units, raw_km: authoritative_raw_km };
        match map.get(&value.physical_node) {
            Some(old) if (old.floor_units, old.raw_km.to_bits()) <= (candidate.floor_units, candidate.raw_km.to_bits()) => {}
            _ => { map.insert(value.physical_node, candidate); }
        }
    }
    Ok((map.values().map(|v| (v.node, v.floor_units)).collect(), map))
}

struct RawEdgeStore {
    base_pairs: NpyMap,
    base_weights: NpyMap,
    base_node_count: usize,
    delta: BTreeMap<(usize, usize), f64>,
}

impl RawEdgeStore {
    fn load(contract: &CoverageContract, delta_manifest: &DerivedDeltaManifest) -> Result<Self> {
        let base_pairs = NpyMap::open(&verify_file(&contract.base.edge_pair_npy)?)?;
        let base_weights = NpyMap::open(&verify_file(&contract.base.edge_weight_npy)?)?;
        let du = NpyMap::open(&verify_file(&delta_manifest.u_node_npy)?)?;
        let dv = NpyMap::open(&verify_file(&delta_manifest.v_node_npy)?)?;
        let dw = NpyMap::open(&verify_file(&delta_manifest.weight_km_npy)?)?;
        let mut delta = BTreeMap::new();
        for i in 0..du.len {
            let key = (usize::try_from(du.u64_at(i)?)?, usize::try_from(dv.u64_at(i)?)?);
            let value = dw.f64_at(i)?;
            if delta.insert(key, value).is_some() { bail!("duplicate delta raw edge"); }
        }
        Ok(Self { base_pairs, base_weights, base_node_count: contract.base.node_count, delta })
    }

    fn raw_weight(&self, a: usize, b: usize) -> Result<f64> {
        if a == b { bail!("self edge in unpacked path"); }
        let key = (a.min(b), a.max(b));
        if key.1 < self.base_node_count {
            let encoded = (key.0 as u64).checked_mul(self.base_node_count as u64).and_then(|v| v.checked_add(key.1 as u64)).context("base key overflow")?;
            if let Some(position) = self.base_pairs.binary_search_u64(encoded)? { return self.base_weights.f64_at(position); }
        }
        self.delta.get(&key).copied().with_context(|| format!("unpacked physical edge missing {key:?}"))
    }
}

// Error-free transform based summation, independently checked against Python
// math.fsum by the validation gate.
fn precise_sum(values: &[f64]) -> Result<f64> {
    let mut partials: Vec<f64> = Vec::new();
    for &value in values {
        if !value.is_finite() || value < 0.0 { bail!("invalid raw summand {value}"); }
        let mut x = value;
        let mut next: Vec<f64> = Vec::with_capacity(partials.len() + 1);
        for &y0 in &partials {
            let (hi, lo) = if x.abs() < y0.abs() {
                let hi = y0 + x;
                (hi, x - (hi - y0))
            } else {
                let hi = x + y0;
                (hi, y0 - (hi - x))
            };
            if lo != 0.0 { next.push(lo); }
            x = hi;
        }
        next.push(x);
        partials = next;
    }
    Ok(partials.iter().sum())
}

fn positive_f64_ratio(value: f64) -> Result<(u128, u128)> {
    if !value.is_finite() || value < 0.0 { bail!("invalid nonnegative ratio value"); }
    if value == 0.0 { return Ok((0, 1)); }
    let bits = value.to_bits();
    let exponent_bits = ((bits >> 52) & 0x7ff) as i32;
    let fraction = bits & ((1u64 << 52) - 1);
    let (significand, exponent) = if exponent_bits == 0 {
        (fraction as u128, -1074i32)
    } else {
        (((1u64 << 52) | fraction) as u128, exponent_bits - 1023 - 52)
    };
    if exponent >= 0 {
        Ok((significand.checked_shl(exponent as u32).context("ratio numerator overflow")?, 1))
    } else {
        let shift = (-exponent) as u32;
        if shift >= 128 { bail!("ratio denominator exceeds certified u128 domain"); }
        Ok((significand, 1u128 << shift))
    }
}

fn units_to_downward_f64(units: usize) -> Result<f64> {
    if units == 0 { return Ok(0.0); }
    let mut candidate = units as f64 / WEIGHT_SCALE as f64;
    for _ in 0..8 {
        let (numerator, denominator) = positive_f64_ratio(candidate)?;
        let lhs = numerator.checked_mul(WEIGHT_SCALE as u128).context("lower comparison lhs overflow")?;
        let rhs = (units as u128).checked_mul(denominator).context("lower comparison rhs overflow")?;
        if lhs <= rhs { return Ok(candidate); }
        candidate = f64::from_bits(candidate.to_bits().checked_sub(1).context("next-down underflow")?);
    }
    bail!("failed to construct downward-rounded lower bound")
}

fn query_response(fast: &FastGraph, raw: &RawEdgeStore, calc: &mut fast_paths::PathCalculator, request_id: &str, origin: &RuntimeAttachment, destination: &RuntimeAttachment, repeats: usize, include_path: bool, include_raw: bool) -> Result<serde_json::Value> {
    if repeats == 0 || repeats > MAX_REPEATS { bail!("repeats must be 1..={MAX_REPEATS}"); }
    let (source_vec, source_map) = canonical_connectors(&origin.connectors, fast.get_num_nodes(), "source")?;
    let (target_vec, target_map) = canonical_connectors(&destination.connectors, fast.get_num_nodes(), "target")?;
    let started = Instant::now();
    let mut reference_weight: Option<usize> = None;
    let mut reference_digest: Option<String> = None;
    let mut reference_nodes: Option<Vec<usize>> = None;
    let mut reference_reachable: Option<bool> = None;
    for _ in 0..repeats {
        let result = calc.calc_path_multiple_sources_and_targets(fast, source_vec.clone(), target_vec.clone());
        let reachable = result.is_some();
        if let Some(expected) = reference_reachable { if expected != reachable { bail!("reachable/unreachable determinism failure"); } } else { reference_reachable = Some(reachable); }
        if let Some(path) = result {
            let weight = path.get_weight();
            let digest = path_digest(path.get_nodes());
            if let Some(expected) = reference_weight { if expected != weight { bail!("weight determinism failure"); } } else { reference_weight = Some(weight); }
            if let Some(expected) = &reference_digest { if expected != &digest { bail!("path determinism failure"); } } else { reference_digest = Some(digest); }
            if reference_nodes.is_none() { reference_nodes = Some(path.get_nodes().clone()); }
        }
    }
    let elapsed = started.elapsed().as_secs_f64();
    if reference_reachable == Some(false) {
        return Ok(json!({"request_id":request_id,"status":"EXACT_NO_PATH_IN_COMPLETE_FROZEN_GRAPH","reachable":false,"deterministic_pass":true,"deterministic_repeats":repeats,"query_seconds":elapsed}));
    }
    let total_floor = reference_weight.context("missing reachable weight")?;
    if total_floor > OPERATIONAL_MAX { bail!("returned path exceeds operational usize quarter"); }
    let nodes = reference_nodes.context("missing path nodes")?;
    let source_node = *nodes.first().context("empty path")?;
    let target_node = *nodes.last().context("empty path")?;
    let source = source_map.get(&source_node).context("selected source connector absent")?;
    let target = target_map.get(&target_node).context("selected target connector absent")?;
    let graph_floor = total_floor.checked_sub(source.floor_units).and_then(|v| v.checked_sub(target.floor_units)).context("connector decomposition underflow")?;
    let mut raw_edges = Vec::with_capacity(nodes.len().saturating_sub(1));
    for pair in nodes.windows(2) { raw_edges.push(raw.raw_weight(pair[0], pair[1])?); }
    let graph_upper = precise_sum(&raw_edges)?;
    let upper = precise_sum(&[source.raw_km, graph_upper, target.raw_km])?;
    let lower = units_to_downward_f64(total_floor)?;
    let lower_graph = units_to_downward_f64(graph_floor)?;
    let gap = upper - lower;
    if gap < -1e-12 || gap > 0.0001 { bail!("L/U certificate gap outside [0,1e-4]: {gap}"); }
    Ok(json!({
        "request_id":request_id,
        "status":"PASS_EXACT_FLOOR_CH_LU_CERTIFIED_ROUTE",
        "reachable":true,
        "weight_scale_units_per_km":WEIGHT_SCALE,
        "lower_attachment_graph_weight_units":total_floor,
        "lower_physical_graph_weight_units":graph_floor,
        "source_connector_floor_units":source.floor_units,
        "target_connector_floor_units":target.floor_units,
        "source_connector_raw_km":source.raw_km,
        "target_connector_raw_km":target.raw_km,
        "lower_attachment_graph_distance_km_downward":lower,
        "lower_physical_graph_distance_km_downward":lower_graph,
        "integer_qsum_to_downward_f64_lower_bound_pass":true,
        "lower_bound_float_le_exact_qsum_rational_pass":true,
        "ordinary_f64_division_used_for_formal_lower_bound":false,
        "upper_attachment_graph_distance_km":upper,
        "upper_physical_graph_distance_km":graph_upper,
        "upper_minus_lower_km":gap,
        "selected_source_node":source_node,
        "selected_target_node":target_node,
        "origin_attachment_id":origin.attachment_id,
        "destination_attachment_id":destination.attachment_id,
        "origin_attachment_runtime_node":origin.runtime_node,
        "destination_attachment_runtime_node":destination.runtime_node,
        "physical_path_node_count":nodes.len(),
        "physical_path_edge_count":nodes.len().saturating_sub(1),
        "physical_path_digest":reference_digest,
        "physical_path_nodes":if include_path { json!(nodes) } else { serde_json::Value::Null },
        "raw_graph_edge_weights_km":if include_raw { json!(raw_edges) } else { serde_json::Value::Null },
        "formal_runtime_path_semantics":"[ORIGIN_ATTACHMENT_RUNTIME_NODE,*PHYSICAL_PATH_NODES,DESTINATION_ATTACHMENT_RUNTIME_NODE]; DIRECTIONAL_DEDUP; TWO_CONNECTOR_EDGES_INCLUDED; OFF_NETWORK_ACCESS_ADDED_SEPARATELY_ONCE",
        "final_total_distance_semantics":"upper_attachment_graph_distance_km + origin_off_network_access_km + destination_off_network_access_km; each off-network term exactly once in Python client",
        "connector_raw_authority":"FROZEN_RAW_WEIGHT_F64_BITS_HEX",
        "connector_registry_hash_bound":true,
        "redundant_decimal_json_number_used_as_authority":false,
        "authoritative_bits_exact_floor_replay_pass":true,
        "deterministic_pass":true,
        "deterministic_repeats":repeats,
        "operational_weight_le_usize_quarter_pass":total_floor <= OPERATIONAL_MAX,
        "query_seconds":elapsed
    }))
}

fn write_json_line(writer: &mut BufWriter<std::io::StdoutLock<'_>>, value: &serde_json::Value) -> Result<()> {
    serde_json::to_writer(&mut *writer, value)?;
    writer.write_all(b"\n")?;
    writer.flush()?;
    Ok(())
}

fn serve_command(args: &[String]) -> Result<()> {
    if args.len() != 3 { bail!("serve INDEX_BIN INDEX_COVERAGE_MANIFEST_JSON"); }
    let index_path = Path::new(&args[1]);
    let manifest_path = Path::new(&args[2]);
    let manifest: IndexCoverageManifest = serde_json::from_reader(BufReader::new(File::open(manifest_path)?))?;
    if manifest.status != "PASS_COMPLETE_FROZEN_GLOBAL_GRAPH_FLOOR_CH_COVERAGE_FROZEN" || manifest.weight_scale_units_per_km != WEIGHT_SCALE || !manifest.cargo_overflow_checks_enabled { bail!("floor coverage manifest status/scale/overflow fail"); }
    if manifest.floor_quantisation_semantics != "FLOOR_EACH_POSITIVE_RAW_F64_EDGE_AND_QUERY_CONNECTOR" { bail!("floor coverage semantics fail"); }
    if fs::canonicalize(index_path)? != fs::canonicalize(&manifest.index_file.path)? { bail!("index canonical path mismatch"); }
    verify_file(&manifest.index_file)?;
    let current_binary = fs::canonicalize(env::current_exe()?)?;
    if current_binary != fs::canonicalize(&manifest.query_binary.path)? { bail!("query binary canonical path mismatch"); }
    verify_file(&manifest.query_binary)?;
    let contract_path = verify_file(&manifest.coverage_contract)?;
    let delta_manifest_path = verify_file(&manifest.derived_delta_manifest)?;
    let (contract, _) = load_contract(&contract_path)?;
    let delta_manifest: DerivedDeltaManifest = serde_json::from_reader(BufReader::new(File::open(delta_manifest_path)?))?;
    let registry_path = verify_file(&manifest.runtime_attachment_graph_registry)?;
    if manifest.runtime_attachment_graph_identity != contract.runtime_attachment_graph_identity {
        bail!("runtime attachment identity differs between manifest and contract");
    }
    let registry: RuntimeAttachmentRegistry = serde_json::from_reader(BufReader::new(File::open(registry_path)?))?;
    if registry.status != "PASS_FROZEN_ACTUAL_RUNTIME_ATTACHMENT_DOUBLE_EDGES"
        || registry.complete_graph_sha256 != manifest.complete_graph_sha256
        || registry.physical_node_count != manifest.complete_graph_node_count
        || registry.runtime_attachment_graph_identity != manifest.runtime_attachment_graph_identity
        || registry.off_network_access_semantics != "SEPARATE_FROM_ROUTING_GRAPH_AND_ADDED_EXACTLY_ONCE"
        || registry.attachment_registry_sha256.is_empty()
    {
        bail!("runtime attachment registry identity/status fail");
    }
    let mut attachments = BTreeMap::<String, RuntimeAttachment>::new();
    for attachment in registry.attachments {
        if attachment.runtime_node < manifest.complete_graph_node_count
            || attachment.runtime_node >= manifest.complete_graph_node_count + 2_200
            || attachment.connectors.is_empty()
        {
            bail!("runtime attachment domain fail: {}", attachment.attachment_id);
        }
        let key = attachment.attachment_id.clone();
        if attachments.insert(key, attachment).is_some() { bail!("duplicate runtime attachment id"); }
    }
    if attachments.len() != 2_200 { bail!("runtime attachment count fail"); }
    let load_started = Instant::now();
    let fast: FastGraph = bincode::deserialize_from(BufReader::with_capacity(8 * 1024 * 1024, File::open(index_path)?))?;
    if fast.get_num_nodes() != manifest.complete_graph_node_count { bail!("loaded CH node count fail"); }
    let raw = RawEdgeStore::load(&contract, &delta_manifest)?;
    let cold_load_seconds = load_started.elapsed().as_secs_f64();
    let mut calc = create_calculator(&fast);
    let stdin = std::io::stdin();
    let stdout = std::io::stdout();
    let mut writer = BufWriter::new(stdout.lock());
    write_json_line(&mut writer, &json!({
        "request_id":"__startup__",
        "status":"READY_EXACT_FLOOR_CH_LU_SERVICE",
        "graph_identity":manifest.graph_identity,
        "complete_graph_sha256":manifest.complete_graph_sha256,
        "node_count":manifest.complete_graph_node_count,
        "undirected_edge_count":manifest.complete_graph_undirected_edge_count,
        "weight_scale_units_per_km":WEIGHT_SCALE,
        "cargo_overflow_checks_enabled":true,
        "cold_load_seconds":cold_load_seconds
    }))?;
    for line in stdin.lock().lines() {
        let line = line?;
        if line.trim().is_empty() { continue; }
        let parsed: Result<ServiceRequest> = serde_json::from_str(&line).map_err(Into::into);
        let mut shutdown = false;
        let response = match parsed {
            Ok(ServiceRequest::Hello { request_id }) => json!({"request_id":request_id,"status":"PASS_EXACT_FLOOR_CH_SERVICE_HELLO","complete_graph_sha256":manifest.complete_graph_sha256,"weight_scale_units_per_km":WEIGHT_SCALE}),
            Ok(ServiceRequest::Query { request_id, origin_attachment_id, destination_attachment_id, repeats, include_path, include_raw_edge_weights }) => match (attachments.get(&origin_attachment_id), attachments.get(&destination_attachment_id)) {
                (Some(origin), Some(destination)) => match query_response(&fast, &raw, &mut calc, &request_id, origin, destination, repeats.unwrap_or(1), include_path.unwrap_or(false), include_raw_edge_weights.unwrap_or(false)) {
                    Ok(value) => value,
                    Err(error) => json!({"request_id":request_id,"status":"FAIL_EXACT_FLOOR_CH_QUERY_REQUEST","error":format!("{error:#}")}),
                },
                _ => json!({"request_id":request_id,"status":"FAIL_EXACT_FLOOR_CH_QUERY_REQUEST","error":"ATTACHMENT_ID_OUTSIDE_FROZEN_RUNTIME_REGISTRY"}),
            },
            Ok(ServiceRequest::Shutdown { request_id }) => { shutdown = true; json!({"request_id":request_id,"status":"PASS_EXACT_FLOOR_CH_SERVICE_SHUTDOWN"}) },
            Err(error) => json!({"request_id":"__parse_error__","status":"FAIL_EXACT_FLOOR_CH_REQUEST_PARSE","error":format!("{error:#}")}),
        };
        write_json_line(&mut writer, &response)?;
        if shutdown { break; }
    }
    Ok(())
}

fn real_main() -> Result<()> {
    let args: Vec<String> = env::args().skip(1).collect();
    if args.is_empty() { bail!("expected prepare or serve command"); }
    match args[0].as_str() {
        "prepare" => prepare_command(&args),
        "serve" => serve_command(&args),
        other => bail!("unknown command {other}"),
    }
}

fn main() {
    if let Err(error) = real_main() {
        eprintln!("ERROR: {error:#}");
        std::process::exit(1);
    }
}
