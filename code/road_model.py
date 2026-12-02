"""Portable inputs and runtime configuration for exact road routing."""
from __future__ import annotations
from pathlib import Path
import hashlib
import importlib.util
import json
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/roads'


def _load(path):
    return json.loads(Path(path).read_text())


def _save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n')


def _sha(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _config():
    config = _load(DATA / 'manifest.json')
    return config, {record['key']: record for record in config['files']}


def get_attachment_table():
    _, files = _config()
    return ROOT / files['attachments']['path']


def get_graph_path():
    _, files = _config()
    return ROOT / files['graph']['path']


def check_inputs(full_hash=False, check_binary=True):
    """Check packaged road files without loading a graph or starting a service."""
    config, files = _config()
    for key, record in files.items():
        path = ROOT / record['path']
        if not path.is_file() or path.stat().st_size != record['size_bytes']:
            raise ValueError(f'Missing or incorrect road input {key}: {path}')
        if (full_hash or record['size_bytes'] < 2_000_000) and _sha(path) != record['sha256']:
            raise ValueError(f'Road input checksum mismatch: {key}')
    binary = ROOT / 'bin/hydrogen-road-router'
    if check_binary and not binary.is_file():
        raise FileNotFoundError('Run python code/build_road_router.py before complete model computation.')
    return {'files_checked': len(files), 'complete_hash_check': full_hash,
            'attachment_count': config['attachment_count'], 'node_count': config['node_count'],
            'edge_count': config['edge_count'], 'binary_present': binary.is_file(), 'routing_started': False}


def build_runtime(output_dir=None):
    """Return the road service module and its file-bound runtime configuration.

    This prepares manifests and checks connector weights. The Rust service is
    started only when the caller instantiates PersistentExactFloorCHService.
    """
    check_inputs()
    config, files = _config()
    target = Path(output_dir) if output_dir is not None else ROOT / 'results/road_runtime'
    if not target.is_absolute():
        target = ROOT / target
    target.mkdir(parents=True, exist_ok=True)
    binary = ROOT / 'bin/hydrogen-road-router'

    def spec(key):
        record = files[key]
        return {'path': str((ROOT / record['path']).resolve()),
                'size_bytes': record['size_bytes'], 'sha256': record['sha256']}

    def generated_spec(path):
        return {'path': str(path.resolve()), 'size_bytes': path.stat().st_size, 'sha256': _sha(path)}

    contract = {
        'status': 'FROZEN_FLOOR_CH_V2_COMPLETE_GRAPH_COVERAGE_CONTRACT',
        'contract_version': 2,
        'graph_identity': config['graph_identity'],
        'weight_scale_units_per_km': config['weight_scale_units_per_km'],
        'floor_quantisation_semantics': 'FLOOR_EACH_POSITIVE_RAW_F64_EDGE_AND_QUERY_CONNECTOR',
        'complete_graph': {'file': spec('graph'), 'node_count': config['node_count'], 'undirected_edge_count': config['edge_count'],
                           'component_count': config['component_count']},
        'base': {'node_count': config['base_node_count'], 'undirected_edge_count': config['base_edge_count'],
                 'edge_pair_npy': spec('base_pairs'), 'edge_weight_npy': spec('base_weights')},
        'delta': {'node_count': config['delta_node_count'], 'undirected_edge_count': config['delta_edge_count']},
        'runtime_attachment_graph_registry': spec('runtime_attachments'),
        'runtime_attachment_graph_identity': config['runtime_attachment_graph_identity'],
        'overflow_certificate': spec('overflow_bounds'),
        'endpoint_attachment_semantics': 'PHYSICAL_GRAPH_INDEX_ONLY; QUERY_CONNECTORS_FLOORED; FORMAL_U_REPLAYS_RAW_DOUBLE_RUNTIME_ATTACHMENT_EDGES; OFF_NETWORK_ACCESS_SEPARATE_ONCE',
        'direction_semantics': 'FROZEN_UNDIRECTED_EDGE_ADDED_BIDIRECTIONALLY'}
    contract_path = target / 'coverage.json'
    _save(contract_path, contract)
    delta = {'status': 'PASS_FLOOR_CH_V2_DERIVED_DELTA_ARRAYS_FROZEN',
             'coverage_contract_sha256': _sha(contract_path), 'row_count': config['delta_edge_count'],
             'u_node_npy': spec('delta_u'), 'v_node_npy': spec('delta_v'), 'weight_km_npy': spec('delta_weights')}
    delta_path = target / 'delta.json'
    _save(delta_path, delta)
    manifest = {'status': 'PASS_COMPLETE_FROZEN_GLOBAL_GRAPH_FLOOR_CH_COVERAGE_FROZEN',
                'graph_identity': config['graph_identity'], 'complete_graph_sha256': files['graph']['sha256'],
                'complete_graph_node_count': config['node_count'], 'complete_graph_undirected_edge_count': config['edge_count'],
                'weight_scale_units_per_km': config['weight_scale_units_per_km'],
                'floor_quantisation_semantics': contract['floor_quantisation_semantics'],
                'cargo_overflow_checks_enabled': True, 'index_file': spec('index'),
                'query_binary': generated_spec(binary), 'coverage_contract': generated_spec(contract_path),
                'derived_delta_manifest': generated_spec(delta_path),
                'runtime_attachment_graph_registry': spec('runtime_attachments'),
                'runtime_attachment_graph_identity': config['runtime_attachment_graph_identity'],
                'build_profile': config['build_profile']}
    manifest_path = target / 'index.json'
    _save(manifest_path, manifest)
    registry = _load(ROOT / files['runtime_attachments']['path'])
    attachments = {row['attachment_id']: row for row in registry['attachments']}
    if len(attachments) != config['attachment_count']:
        raise ValueError('Road endpoint count differs from the archived input.')
    for row in attachments.values():
        for connector in row['connectors']:
            weight = struct.unpack('>d', bytes.fromhex(connector['raw_weight_f64_bits_hex']))[0]
            numerator, denominator = weight.as_integer_ratio()
            if numerator * config['weight_scale_units_per_km'] // denominator != connector['floor_weight_units']:
                raise ValueError('Connector integer and floating-point weights disagree.')
            connector['_authoritative_raw_weight_km'] = weight
    source = ROOT / 'code/road_query_service.py'
    module_name = 'hydrogen_road_query_service'
    module_spec = importlib.util.spec_from_file_location(module_name, source)
    module = importlib.util.module_from_spec(module_spec)
    sys.modules[module_name] = module
    module_spec.loader.exec_module(module)
    runtime = dict(binary_path=binary, binary_sha256=_sha(binary),
                   index_path=ROOT / files['index']['path'], index_sha256=files['index']['sha256'],
                   index_manifest_path=manifest_path, complete_graph_sha256=files['graph']['sha256'],
                   node_count=config['node_count'], undirected_edge_count=config['edge_count'],
                   weight_scale_units_per_km=config['weight_scale_units_per_km'],
                   attachment_registry_sha256=files['attachments']['sha256'],
                   runtime_attachment_registry_sha256=files['runtime_attachments']['sha256'],
                   attachment_map=attachments)
    return module, runtime


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--full-hash', action='store_true')
    parser.add_argument('--without-binary', action='store_true')
    args = parser.parse_args()
    print(json.dumps(check_inputs(args.full_hash, not args.without_binary), indent=2))
