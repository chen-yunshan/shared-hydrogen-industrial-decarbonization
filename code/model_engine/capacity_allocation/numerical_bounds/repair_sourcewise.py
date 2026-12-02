from types import FunctionType
import time
import hybrid_sourcewise as original
from readiness import initialize
from current_rss_A import install as current_rss
from zero_face_activation_adapter import ZeroFaceActivationAdapter
from coupled_pipe_bound import CoupledPipeAdapter
API = None

def init_worker(regime):
    global API
    _, _, base = initialize()
    from exact_memo import install
    install(base)
    API = current_rss(CoupledPipeAdapter(base, regime))

def work(job):
    problem, seconds, rss, nodes = job
    t = time.monotonic()
    cpu = time.process_time()
    envelope = API.solve_A(problem, seconds=seconds, rss_gib=rss, max_iterations=nodes // 32)
    return dict(envelope=envelope, wall_seconds=time.monotonic() - t, cpu_seconds=time.process_time() - cpu)

class ProofRegistry:

    def __init__(self, base, regime, allow_previous=False):
        if allow_previous:
            raise ValueError('FORMAL_REPAIR_DOES_NOT_ACCEPT_ENGINEERING_PROOF_PROMOTION')
        old = current_rss(ZeroFaceActivationAdapter(base, regime))
        new = current_rss(CoupledPipeAdapter(base, regime))
        self.selected = new
        self.raw = new.raw
        self.contract = new.contract
        self.rule = new.rule
        self.regime = regime
        self.verifiers = {old.identity: old, new.identity: new}

    def resume_completed(self, envelope, problem):
        identity = envelope.get('execution_bound_contract_sha256')
        if identity not in self.verifiers:
            raise ValueError('UNREGISTERED_REPAIR_PROOF_IDENTITY')
        return self.verifiers[identity].resume_completed(envelope, problem)
_old = original.solve_sources
solve_sources = FunctionType(_old.__code__, dict(_old.__globals__, ProofRegistry=ProofRegistry, init_worker=init_worker, work=work), _old.__name__, _old.__defaults__, _old.__closure__)
solve_sources.__kwdefaults__ = _old.__kwdefaults__
