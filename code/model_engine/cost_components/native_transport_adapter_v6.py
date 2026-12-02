from release_paths import release_root
from dataclasses import asdict, dataclass
from collections import OrderedDict
import csv
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import sys
from reference_scale_search_v6 import fingerprint
HERE = Path(__file__).resolve().parent
ROOT = release_root()
STEPS = ROOT / 'code/model_engine/native'
SOURCES = {'transport_parameters/transport_cost_evaluator.py': 'd287e76bf970725974a9d6b0a764e4cc8e88820aa28598da7fd88b5e419d163a', 'source_native_models/source_native_models.py': '16cfd33fa9be50f05a18ccee768a3182e859a4eeebbf6ac96a8aa8622d568764', 'source_native_models_v2/source_native_models_v2.py': 'a8c7f8341a40207231f0bfa7e3cdbd18acd8a966d03087f9aa5384b77b66fd91', 'source_native_models_v3/source_native_models_v3.py': 'ebdae0ca836b5ceb2a22133efe2d2326bccd30322552cbdd6b1f798a95774646', 'source_native_models_v3_1/source_native_models_v3_1.py': '9420033f6ca89859645fe4db7d1956f70414e3e8a50da01b7ad2390473b225d9', 'source_native_models_v3_2/source_native_models_v3_2.py': '2054598019ddf4916aa1dd45a74fecd2147dea1b27c0722b4e25ab6e1f498136', 'source_native_models_v3_3/source_native_models_v3_3.py': '4937c5be8387d0fc631bc942a5203aa53b1ecbf6685556b8e90048d87ff84edc'}
V33_DIR = STEPS / 'source_native_models_v3_3'
SEAL_SHA = '6bb6c688461a3017508c9b1e001776e46c0c9edad2e147e68fed11375ecbeebd'
OPTIONS = {'NH3_ROAD': ('NATIVE_ROAD',), 'LOHC_ROAD': ('NATIVE_ROAD',), 'NH3_SEA_CHAIN': ('SMALL_38000_M3', 'MEDIUM_85000_M3', 'LARGE_160000_M3'), 'LH2_SEA_CHAIN': ('BULK_B_FIXED_4200T', 'BULK_A_FIXED_8700T'), 'LOHC_SEA_CHAIN': ('A', 'B')}
COST_FIELDS = ('annualized_capital_reporting_currency_y', 'fixed_om_reporting_currency_y', 'variable_om_reporting_currency_y', 'energy_reporting_currency_y', 'replacement_reporting_currency_y')

class NativeContractError(ValueError):
    pass

def sha(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()

def check(condition, message):
    if not condition:
        raise NativeContractError(message)

def load_verified_native():
    name = 'hydrogen_native_transport'
    spec = importlib.util.spec_from_file_location(name, V33_DIR / 'source_native_models_v3_3.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module

@dataclass(frozen=True)
class NativeInputs:
    mode: str
    net_h2_kg_y: float
    one_way_distance_km: float
    origin_electricity_usd2024_kwh: float
    destination_electricity_usd2024_kwh: float
    route_identity_hash: str

    def __post_init__(self):
        check(self.mode in OPTIONS, 'UNINTEGRATED_MODE')
        for name in ('net_h2_kg_y', 'one_way_distance_km', 'origin_electricity_usd2024_kwh', 'destination_electricity_usd2024_kwh'):
            value = getattr(self, name)
            check(isinstance(value, (float, int)) and (not isinstance(value, bool)) and math.isfinite(value) and (value >= 0), 'INVALID_INPUT:' + name)
        value = self.route_identity_hash
        check(isinstance(value, str) and len(value) == 64 and all((c in '0123456789abcdef' for c in value)), 'INVALID_ROUTE_IDENTITY_HASH')

def validate_native_result(raw, inputs):
    check(raw['reporting_currency'] == 'USD2024', 'WRONG_CURRENCY')
    check(raw['hydrogen_production_cost_included'] is False, 'PRODUCTION_DOUBLE_COUNT')
    check(raw['delivered_h2_kg_y'] == inputs.net_h2_kg_y, 'WRONG_REFERENCE_FLOW')
    check(math.isfinite(raw['upstream_h2_kg_y']) and raw['upstream_h2_kg_y'] >= inputs.net_h2_kg_y, 'NATIVE_MASS_BOUNDARY_FAIL')
    check(math.isclose(raw['chain_recovery'], inputs.net_h2_kg_y / raw['upstream_h2_kg_y'], rel_tol=1e-12, abs_tol=0), 'NATIVE_RECOVERY_FAIL')
    rows = raw['component_ledger']
    keys = set()
    for row in rows:
        key = row['component_id']
        check(key not in keys, 'DUPLICATE_COMPONENT_ID')
        keys.add(key)
        for field in COST_FIELDS + ('capex_reporting_currency', 'annual_total_reporting_currency_y', 'input_flow_kg_y', 'output_flow_kg_y'):
            check(math.isfinite(row[field]) and row[field] >= 0, 'INVALID_COMPONENT_VALUE:' + key + ':' + field)
        check(isinstance(row['equipment_count'], int) and row['equipment_count'] >= 0, 'NONINTEGER_EQUIPMENT')
        check(math.isclose(math.fsum((row[f] for f in COST_FIELDS)), row['annual_total_reporting_currency_y'], rel_tol=1e-12, abs_tol=1e-08), 'COMPONENT_COST_SUM_FAIL')
    check(math.isclose(math.fsum((r['annual_total_reporting_currency_y'] for r in rows)), raw['annual_total_cost'], rel_tol=1e-12, abs_tol=1e-08), 'CHAIN_COST_SUM_FAIL')
    check(math.isclose(raw['annual_total_cost'] / inputs.net_h2_kg_y, raw['unit_cost_per_kg_h2'], rel_tol=1e-12, abs_tol=0), 'UNIT_COST_FAIL')

class NativeAdapter:

    def __init__(self, max_cache_entries=256):
        check(isinstance(max_cache_entries, int) and max_cache_entries > 0, 'INVALID_CACHE_BUDGET')
        self.native = load_verified_native()
        self.dependency_hash = fingerprint({'source_hashes': SOURCES, 'V33_seal': SEAL_SHA, 'adapter_source': sha(Path(__file__))})
        self.max_cache_entries = max_cache_entries
        self.cache = OrderedDict()
        self.hits = 0
        self.misses = 0

    def options(self, inputs):
        key = 'NATIVE-' + fingerprint({'inputs': asdict(inputs), 'dependencies': self.dependency_hash, 'heat_case': 'ELECTRIC', 'fuel': 'SOURCE_NATIVE', 'WACC': 0.076})
        if key in self.cache:
            self.hits += 1
            self.cache.move_to_end(key)
            return json.loads(self.cache[key])
        self.misses += 1
        common = {'native_input_key': key, 'dependency_hash': self.dependency_hash, 'inputs': asdict(inputs), 'formal_eight_mode_certified': False, 'nonzero_land_access_included': False}
        if inputs.net_h2_kg_y == 0:
            result = {**common, 'status': 'INACTIVE_ZERO_FLOW', 'options': [], 'annual_transport_cost_usd2024_y': 0.0, 'upstream_h2_kg_y': 0.0}
        else:
            result = {**common, 'status': 'PASS_NATIVE_OPTIONS_ONLY_NOT_FULL_ROUTE_COST', 'options': []}
            for rank, option in enumerate(OPTIONS[inputs.mode]):
                try:
                    raw = self._call(inputs, option)
                    validate_native_result(raw, inputs)
                except (OverflowError, ZeroDivisionError, ValueError) as exc:
                    if isinstance(exc, NativeContractError):
                        raise
                    result['status'] = 'cost_method_unresolved'
                    result['options'].append({'option_id': option, 'status': 'cost_method_unresolved', 'reason': type(exc).__name__ + ':' + str(exc)})
                    continue
                result['options'].append({'option_id': option, 'source_tie_rank': rank, 'option_key': key + ':' + option, 'status': 'EVALUATED_NATIVE_COMPONENT_SCOPE', 'net_delivery_kg_y': raw['delivered_h2_kg_y'], 'upstream_h2_kg_y': raw['upstream_h2_kg_y'], 'annual_transport_cost_usd2024_y': raw['annual_total_cost'], 'native_evidence': raw})
        self.cache[key] = json.dumps(result, ensure_ascii=False, sort_keys=True, allow_nan=False)
        while len(self.cache) > self.max_cache_entries:
            self.cache.popitem(last=False)
        return json.loads(self.cache[key])

    def _call(self, inputs, option):
        n = self.native
        q = inputs.net_h2_kg_y
        d = inputs.one_way_distance_km
        origin = inputs.origin_electricity_usd2024_kwh
        destination = inputs.destination_electricity_usd2024_kwh
        old_flag = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            if inputs.mode == 'NH3_ROAD':
                return n.nh3_option2_road_chain(q, d, origin, destination)
            if inputs.mode == 'LOHC_ROAD':
                return n.jrc_dbt_road_chain(q, d, origin, destination)
            if inputs.mode == 'NH3_SEA_CHAIN':
                return n.nh3_option2_sea_chain(q, d, origin, destination, forced_ship_id=option)
            if inputs.mode == 'LH2_SEA_CHAIN':
                return n.lh2_jrc_bulk_sea_chain(q, d, origin, destination, forced_vessel_id=option)
            return n.jrc_dbt_chain(q, d, heat_case='ELECTRIC', origin_electricity_per_kwh=origin, destination_electricity_per_kwh=destination, forced_jrc_case=option)
        finally:
            sys.dont_write_bytecode = old_flag
