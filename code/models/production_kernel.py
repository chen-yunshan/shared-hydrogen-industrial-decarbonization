"""Production-cost interface using the archived project input records."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import hashlib
import json
from production import evaluate_production
from compression import compressor_design

ROOT = Path(__file__).resolve().parents[2]


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode()).hexdigest()


class ProductionCostKernel:
    """Calculate production cost on demand from the released baseline inputs."""

    def __init__(self, *, validation_only=True, input_path=None):
        path = Path(input_path) if input_path else ROOT/'data/reference_model/production_evidence.json'
        evidence = json.loads(path.read_text())
        records = {(r['input']['source_id'], r['input']['scenario']): deepcopy(r['input'])
                   for r in evidence['production_evidence']}
        if len(records) != 286 or len({key[0] for key in records}) != 143:
            raise ValueError('Expected 143 projects in both technology cases')
        self.inputs = SimpleNamespace(records=records,
            catalog_hash=fingerprint([records[k] for k in sorted(records)]))
        self._records = deepcopy(records)
        self.kernel = compressor_design
        self.identity = {
            'input_catalog_sha256': self.inputs.catalog_hash,
            'production_formula_sha256': hashlib.sha256((Path(__file__).parent/'production.py').read_bytes()).hexdigest(),
            'compressor_formula_sha256': hashlib.sha256((Path(__file__).parent/'compression.py').read_bytes()).hexdigest(),
        }
        self.identity_hash = fingerprint(self.identity)
        self.cache = {}

    def evaluate(self, supply_id, scenario):
        key = (supply_id, scenario)
        record = self._records[key]
        if self.inputs.records[key] != record:
            raise ValueError('Production inputs changed after initialization')
        if key not in self.cache:
            value = evaluate_production(record['row'], record['parameters'],
                record['power'], self.kernel, diagnostic_only=True)
            self.cache[key] = {
                'supply_id': supply_id, 'scenario': scenario,
                'technology_effective': value['technology'],
                'lcoh_full_usd2024_kg': value['lcoh_full_usd2024_kg'],
                'input_gross_kg_y': value['input_gross_kg_y'],
                'plant_gate_kg_y': value['plant_gate_kg_y'],
                'model_available_kg_y': value['model_available_kg_y'],
                'annual_component_costs_usd2024_y': value['annual_component_costs_usd2024_y'],
                'arithmetic_evidence': value,
            }
        return deepcopy(self.cache[key])
