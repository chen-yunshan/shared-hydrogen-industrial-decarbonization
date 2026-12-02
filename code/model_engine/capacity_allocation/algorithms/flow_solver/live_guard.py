from release_paths import release_root
from pathlib import Path
import json, os, threading, time
import psutil
from controls import PressureGate
from readiness import host

def tree_snapshot(pid=None):
    root = psutil.Process(pid or os.getpid())
    members = [root] + root.children(recursive=True)
    h = host()
    rss = swap = hwm = 0
    processes = []
    for proc in members:
        try:
            data = Path('/proc/' + str(proc.pid) + '/status').read_text()
            values = {line.split(':')[0]: int(line.split()[1]) * 1024 for line in data.splitlines() if line.startswith(('VmRSS:', 'VmSwap:', 'VmHWM:'))}
            rss += values.get('VmRSS', 0)
            swap += values.get('VmSwap', 0)
            hwm += values.get('VmHWM', 0)
            processes.append(dict(pid=proc.pid, start_time=proc.create_time(), rss=values.get('VmRSS', 0), swap=values.get('VmSwap', 0)))
        except (ProcessLookupError, FileNotFoundError, psutil.NoSuchProcess):
            continue
    h['task'] = dict(VmRSS=rss, VmSwap=swap, VmHWM=hwm)
    h['processes'] = processes
    h['rss_accounting'] = 'conservative process-tree sum; shared pages may be counted twice'
    h['host_oom_kill_count'] = next((int(x.split()[1]) for x in Path('/proc/vmstat').read_text().splitlines() if x.startswith('oom_kill ')))
    return h

class LiveGuard:

    def __init__(self, policy, log_path, *, seconds):
        self.policy = policy
        self.path = Path(log_path)
        self.seconds = seconds
        self.gate = PressureGate(policy)
        self.hard = None
        self.soft = False
        self.peak = 0
        self.max_swap = 0
        self.samples = 0
        self.closed = threading.Event()
        self.started = time.monotonic()
        self.thread = None

    def __enter__(self):
        initial = tree_snapshot()
        self.initial_oom = initial['host_oom_kill_count']
        if initial['available_bytes'] < self.policy['host_available_start_gib'] * 2 ** 30:
            raise RuntimeError('UNRESOLVED_EXTERNAL_RESOURCE_START_MEMORY')
        self.peak = initial['task']['VmRSS']
        self.max_swap = initial['task']['VmSwap']
        initial['oom_delta'] = 0
        state = self.gate.assess(initial, time.monotonic())
        if state.startswith('ABORT_'):
            raise RuntimeError(state)
        self.soft = state == 'EXIT_AFTER_ATOMIC_CHECKPOINT'
        self.log = self.path.open('x')
        self.log.write(json.dumps(dict(elapsed_seconds=0.0, state=state, snapshot=initial)) + '\n')
        self.log.flush()
        self.samples = 1
        self.thread = threading.Thread(target=self._monitor, daemon=True)
        self.thread.start()
        return self

    def _monitor(self):
        while not self.closed.is_set():
            try:
                snapshot = tree_snapshot()
                snapshot['oom_delta'] = snapshot['host_oom_kill_count'] - self.initial_oom
                state = self.gate.assess(snapshot, time.monotonic())
                if time.monotonic() - self.started > self.seconds:
                    state = 'ABORT_UNCOMMITTED_WALL'
                self.peak = max(self.peak, snapshot['task']['VmRSS'])
                self.max_swap = max(self.max_swap, snapshot['task']['VmSwap'])
                self.samples += 1
                self.log.write(json.dumps(dict(elapsed_seconds=time.monotonic() - self.started, state=state, snapshot=snapshot), ensure_ascii=False) + '\n')
                self.log.flush()
                if state.startswith('ABORT_'):
                    self.hard = state
                    for proc in reversed(psutil.Process().children(recursive=True)):
                        try:
                            proc.terminate()
                        except psutil.NoSuchProcess:
                            pass
                    return
                if state == 'EXIT_AFTER_ATOMIC_CHECKPOINT':
                    self.soft = True
            except Exception as error:
                self.hard = 'RESOURCE_MONITOR_UNRESOLVED:' + repr(error)
                return
            self.closed.wait(0.5)

    def check(self, *, atomic_boundary=False):
        if self.hard:
            raise RuntimeError(self.hard)
        if atomic_boundary and self.soft:
            raise RuntimeError('SAFE_RESOURCE_PAUSE_AFTER_CHECKPOINT')

    def __exit__(self, *exc):
        self.closed.set()
        if self.thread:
            self.thread.join(timeout=2.0)
        if hasattr(self, 'log'):
            self.log.flush()
            os.fsync(self.log.fileno())
            self.log.close()
        if self.hard:
            raise RuntimeError(self.hard) from exc[1]

    def report(self):
        return dict(peak_tree_rss_bytes=self.peak, max_task_swap_bytes=self.max_swap, samples=self.samples, hard_gate=self.hard, soft_boundary_requested=self.soft, VmHWM_report_only=True)
