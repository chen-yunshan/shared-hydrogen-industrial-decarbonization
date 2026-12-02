from release_paths import release_root
import ast
import hashlib
import math
from pathlib import Path
from transport_fee_basis_v6 import operating_ledger, annualize_equipment, USD2022_TO_USD2024
HERE = Path(__file__).resolve().parent
ROOT = release_root()
SOURCE = ROOT / 'code/model_engine/native/transport_parameters/transport_cost_evaluator.py'
SOURCE_SHA = 'd287e76bf970725974a9d6b0a764e4cc8e88820aa28598da7fd88b5e419d163a'
WORKBOOK_SHA = '19074f1d87ecaf3d9e3fd23190131ee14aacc6c9deb1a0b2f83871b8fbe42b91'
PIPE_DIRECT_LABOR_USD2022_H = 40.32480888793533
PIPE_BASE_LABOR_H_Y = 8320.0

def load_diameter():
    source = SOURCE.read_bytes()
    nodes = [n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == '_panhandle_diameter']
    if len(nodes) != 1:
        raise RuntimeError('PIPE_KERNEL_NOT_UNIQUE')
    ns = {'exp': math.exp, 'log': math.log, 'ceil': math.ceil}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), 'exec'), ns)
    return ns['_panhandle_diameter']
DIAMETER = load_diameter()

def number(x, name):
    if isinstance(x, bool):
        raise ValueError('INVALID_PIPE_INPUT:' + name)
    x = float(x)
    if not math.isfinite(x) or x < 0:
        raise ValueError('INVALID_PIPE_INPUT:' + name)
    return x

def evaluate_pipe_body(net_pipe_exit_h2_kg_y, pipe_km):
    q = number(net_pipe_exit_h2_kg_y, 'flow')
    d = number(pipe_km, 'distance')
    base = {'model': 'PIPELINE_BODY_FEE_BASIS_REPAIR_V6', 'delivered_h2_kg_y': q, 'pipe_km': d, 'source_code_sha256': SOURCE_SHA, 'source_workbook_sha256': WORKBOOK_SHA, 'source_pressure_atm_abs': 68.0, 'exit_pressure_atm_abs': 48.0, 'compressor_or_dispatch_storage_included': False, 'formal_complete_chain_certified': False, 'fee_repair_scope': 'ADD_0_5PCT_INSTALLED_MAINTENANCE_AND_SOURCE_SCALED_LABOR_PLUS_50PCT_OVERHEAD'}
    if q == 0:
        return dict(base, status='INACTIVE_ZERO_FLOW', upstream_h2_kg_y=0.0, parallel_pipeline_count=0, annual_total_cost_usd2024_y=0.0, capex_usd2024=0.0, component_ledger=[])
    if d == 0:
        return dict(base, status='cost_method_unresolved', reason='INHERITED_POSITIVE_FLOW_PIPE_FORMULA_REQUIRES_POSITIVE_LENGTH')
    try:
        recovery = 0.979 ** (d / 1000.0)
        pin = q / recovery
        qday = pin / 365
        raw_total, _ = DIAMETER(qday, d)
        lines = max(1, math.ceil((raw_total / 42.0) ** (0.51 / 0.2016)))
        while DIAMETER(qday / lines, d)[0] > 42.0:
            lines += 1
        while lines > 1 and DIAMETER(qday / (lines - 1), d)[0] <= 42.0:
            lines -= 1
        raw, diam = DIAMETER(qday / lines, d)
        miles = d / 1.609344
        material_u = 5605 * diam ** 0.41642 / miles ** 0.06441 * (2.3562610229 / 1.5347122014)
        misc_u = 1.13 * 19211 / diam ** 0.14178 / miles ** 0.04697 * (1.7428449381 / 1.288124733)
        labor_u = 95295 / diam ** 0.53848 * miles ** 0.0307 * (1.1596858639 / 1.0952225131)
        land_per = 72634 / diam ** 1.07566 * miles ** 0.05284 * miles * diam * (1.7428449381 / 1.288124733)
        installed = lines * (material_u + misc_u + labor_u) * miles * diam
        land = lines * land_per
        routine_labor = PIPE_BASE_LABOR_H_Y * (qday / 100000) ** 0.25 * PIPE_DIRECT_LABOR_USD2022_H
        fees = operating_ledger('H2_PIPELINE', installed + land, installed, routine_labor)
        capex = (installed + land) * USD2022_TO_USD2024
        annual_cap = annualize_equipment([{'asset_id': 'NEW_PIPE_BODY_WITH_LAND_INHERITED_CRF_BOUNDARY', 'capex_usd2024': capex, 'life_years': 30}])['annual_capital_usd2024_y']
        annual = annual_cap + fees['annual_operating_cost_usd2024_y']
        if not all((math.isfinite(x) for x in (pin, raw_total, installed, land, capex, annual))):
            raise ValueError('NONFINITE_PIPE_RESULT')
    except (OverflowError, ZeroDivisionError, ValueError) as exc:
        return dict(base, status='cost_method_unresolved', reason='PIPE_MATHEMATICAL_DOMAIN:' + str(exc))
    return dict(base, status='EVALUATED_PIPE_BODY_NOT_FULL_CHAIN', upstream_h2_kg_y=pin, chain_recovery=recovery, raw_total_diameter_in=raw_total, per_line_raw_diameter_in=raw, standard_diameter_in=diam, parallel_pipeline_count=lines, installed_cost_usd2022=installed, land_cost_usd2022=land, routine_labor_usd2022_y=routine_labor, capex_usd2024=capex, annual_capital_usd2024_y=annual_cap, operating_ledger=fees, annual_total_cost_usd2024_y=annual, annual_cost_delta_vs_same_capital_2_1pct_only_usd2024_y=(0.005 * installed + 1.5 * routine_labor) * USD2022_TO_USD2024, land_finance_boundary='INHERITED_30YEAR_CRF_ON_LAND_AND_INSTALLED_CAPITAL_NOT_NEW_TERMINAL_SALVAGE_RULE')
