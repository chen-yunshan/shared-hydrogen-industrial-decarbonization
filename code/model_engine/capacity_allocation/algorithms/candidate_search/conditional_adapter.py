from release_paths import release_root
from pathlib import Path
from copy import deepcopy
import math, sys, importlib.util, resource
from readiness import record, T3
from controls import digest
HERE = Path(__file__).resolve().parent

def load_private(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m

class ConditionalBoundAdapter:

    def __init__(self, baseline):
        self.baseline = baseline
        self.raw = baseline.raw
        self.P = baseline.P
        self.contract = baseline.contract
        self.seal = baseline.seal
        self.identity = digest([record(HERE / n) for n in ('conditional_adapter.py', 'affine_activation_bound.py', 'affine_A_bound.py', 'audit_activation_bound.py')] + [record(T3 / n) for n in ('conditional_raw_solver.py', 'verify_conditional_certificate.py', 'conditional_cost_bounds.py', 'certified_outer_search.py')])
        import conditional_cost_bounds as old
        from functools import lru_cache
        if not hasattr(old.verify_motor_order, 'cache_info'):
            old.verify_motor_order = lru_cache(maxsize=1)(old.verify_motor_order)
        from affine_activation_bound import ActivationAffineBounder
        from audit_activation_bound import AuditedActivationBounder
        self.solver = load_private('certified_activation_affine_solver', T3 / 'conditional_raw_solver.py')
        self.solver.RouteBounder = ActivationAffineBounder
        self.verifier = load_private('certified_activation_affine_verifier', T3 / 'verify_conditional_certificate.py')
        self.verifier.RouteBounder = AuditedActivationBounder

    def price(self, *args, **kw):
        return self.baseline.price(*args, **kw)

    def wrap_verified(self, result):
        if not result['status'].startswith('CANDIDATE_PASS'):
            raise ValueError('UNFINISHED_CERTIFICATE')
        verification = self.verifier.verify(self.raw, result)
        return dict(status='PASS_CONDITIONAL_ACTUAL_RAW_SELECTION', accepted=True, certificate=result, verification=verification, release_manifest_sha256=self.seal['manifest_sha256'], execution_bound_contract_sha256=self.identity, formal_global_execution=False)

    def solve_A(self, problem, *, seconds=900.0, rss_gib=4.0, max_iterations=160, seed=None):
        if not math.isfinite(seconds) or seconds <= 0 or (not math.isfinite(rss_gib)) or (rss_gib <= 0) or (max_iterations <= 0):
            raise ValueError('INVALID_PREFROZEN_RESOURCE_BUDGET')
        result = self.solver.solve(self.raw, deepcopy(problem), seconds=seconds, rss_gib=rss_gib, max_iterations=max_iterations, seed=seed)
        if not result['status'].startswith('CANDIDATE_PASS'):
            return dict(status=result['status'], accepted=False, certificate=result, formal_global_execution=False)
        if result['total_wall_seconds'] > seconds or result['peak_rss_kib'] > rss_gib * 1024 ** 2:
            return dict(status='UNRESOLVED_RESOURCE', accepted=False, certificate=result, formal_global_execution=False)
        return self.wrap_verified(result)

    def resume_completed(self, envelope, problem):
        if 'execution_bound_contract_sha256' not in envelope:
            return self.baseline.resume_completed(envelope, problem)
        if not envelope.get('accepted') or envelope['execution_bound_contract_sha256'] != self.identity or envelope['release_manifest_sha256'] != self.seal['manifest_sha256']:
            raise ValueError('CHECKPOINT_EXECUTION_BOUND_IDENTITY')
        from recourse_feasibility import construct
        actual = construct(self.raw, deepcopy(problem))['problem']
        if digest(actual) != digest(envelope['certificate']['problem']):
            raise ValueError('CHECKPOINT_INPUT_MISMATCH')
        self.verifier.verify(self.raw, envelope['certificate'])
        return envelope
