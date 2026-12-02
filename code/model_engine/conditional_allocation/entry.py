from release_paths import release_root
from copy import deepcopy
import hashlib, json, math, sys
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def preflight():
    from allocation_model import source_identity
    return {'manifest_sha256': source_identity()}

class ConditionalSelector:

    def __init__(self):
        self.seal = preflight()
        from reference_scenario_entry import ReferenceScenario
        self.P = ReferenceScenario()
        self.raw = self.P.raw
        self.contract = json.loads((HERE / 'release_contract.json').read_text())

    def price(self, request, *, supply_kg_y, demand_kg_y):
        x = self.P.price(request, supply_kg_y=supply_kg_y, demand_kg_y=demand_kg_y)
        x['active_release_contract_sha256'] = sha(HERE / 'release_contract.json')
        return x

    def solve_A(self, problem, *, seconds=90.0, rss_gib=2.0, max_iterations=160, seed=None):
        if not math.isfinite(seconds) or seconds <= 0 or (not math.isfinite(rss_gib)) or (rss_gib <= 0) or (max_iterations <= 0):
            raise ValueError('INVALID_PREFROZEN_RESOURCE_BUDGET')
        from conditional_raw_solver import solve
        from verify_conditional_certificate import verify
        result = solve(self.raw, deepcopy(problem), seconds=seconds, rss_gib=rss_gib, max_iterations=max_iterations, seed=seed)
        if not result['status'].startswith('CANDIDATE_PASS'):
            return dict(status=result['status'], accepted=False, certificate=result, formal_global_execution=False)
        if result['total_wall_seconds'] > seconds or result['peak_rss_kib'] > rss_gib * 1024 ** 2:
            return dict(status='UNRESOLVED_RESOURCE', accepted=False, certificate=result, formal_global_execution=False)
        verified = verify(self.raw, result)
        return dict(status='PASS_CONDITIONAL_ACTUAL_RAW_SELECTION', accepted=True, certificate=result, verification=verified, release_manifest_sha256=self.seal['manifest_sha256'], formal_global_execution=False)

    def resume_completed(self, envelope, problem):
        from verify_conditional_certificate import verify
        from actual_raw import digest
        if not envelope.get('accepted') or envelope['release_manifest_sha256'] != self.seal['manifest_sha256']:
            raise ValueError('CHECKPOINT_RELEASE_MISMATCH')
        from recourse_feasibility import construct
        p = construct(self.raw, deepcopy(problem))['problem']
        if digest(p) != digest(envelope['certificate']['problem']):
            raise ValueError('CHECKPOINT_INPUT_MISMATCH')
        verify(self.raw, envelope['certificate'])
        return envelope
