from release_paths import release_root
from pathlib import Path
import hashlib, json, os, re, signal, subprocess, time
import psutil
from controls import AtomStore, PressureGate
from live_guard import tree_snapshot

def verify_bindings(bindings):
    for r in bindings:
        p = Path(r['path'])
        st = p.stat()
        current = [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]
        if r.get('verified_large_stat') == current:
            continue
        with p.open('rb') as f:
            got = hashlib.file_digest(f, 'sha256').hexdigest()
        after = p.stat()
        if current != [after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns]:
            raise ValueError('BOUND_INPUT_MUTATED_DURING_CHECK')
        if got != r['sha256'] or st.st_size != r['bytes']:
            raise ValueError('BOUND_FILE_HASH_CHANGED:' + str(p))

def recoverable(snapshot, policy):
    full = float(re.search('full avg10=([0-9.]+)', snapshot['psi']).group(1))
    return snapshot['available_bytes'] >= policy['host_available_start_gib'] * 2 ** 30 and snapshot['disk_free_bytes'] >= policy['disk_soft_gib'] * 2 ** 30 and (full < policy['psi_recovery_percent'])

def run(command, *, control_directory, policy, bindings, verify_checkpoints, poll_seconds=5.0, max_resource_restarts=3, recovery_seconds=60.0, max_wait_seconds=3600.0, snapshot=tree_snapshot):
    control = Path(control_directory)
    control.mkdir(parents=True, exist_ok=True)
    ownership = AtomStore(control, {'schema': 'I7_SINGLE_SUPERVISOR_1'})
    events = []
    restarts = 0

    def event(**row):
        events.append(dict(monotonic=time.monotonic(), **row))
        with (control / 'events.jsonl').open('a') as f:
            f.write(json.dumps(events[-1], sort_keys=True) + '\n')
            f.flush()
            os.fsync(f.fileno())
    with ownership.writer():
        invocation = control / ('invocation_' + str(time.time_ns()))
        invocation.mkdir(exist_ok=False)
        while True:
            recovered_since = None
            waiting = time.monotonic()
            while True:
                now = time.monotonic()
                h = snapshot()
                recovered_since = (now if recovered_since is None else recovered_since) if recoverable(h, policy) else None
                if recovered_since is not None and now - recovered_since >= recovery_seconds:
                    break
                if now - waiting >= max_wait_seconds:
                    event(state='PAUSED_EXTERNAL_RESOURCE_RECOVERY_TIMEOUT')
                    return dict(status='PAUSED_EXTERNAL_RESOURCE', events=events, restarts=restarts)
                time.sleep(poll_seconds)
            verify_bindings(bindings)
            checkpoint_report = verify_checkpoints()
            event(state='VERIFIED_READY_TO_SPAWN', checkpoints=checkpoint_report)
            with (invocation / f'worker_{restarts:03d}.stdout.log').open('xb') as stdout, (invocation / f'worker_{restarts:03d}.stderr.log').open('xb') as stderr:
                worker = subprocess.Popen(command, stdout=stdout, stderr=stderr, start_new_session=True)
                pid = worker.pid
                created = psutil.Process(pid).create_time()
                gate = PressureGate(policy)
                baseline_oom = snapshot()['host_oom_kill_count']
                hard = None
                event(state='RUNNING', pid=pid, created=created)
                while worker.poll() is None:
                    try:
                        h = snapshot(pid)
                    except psutil.NoSuchProcess:
                        break
                    h['oom_delta'] = h['host_oom_kill_count'] - baseline_oom
                    state = gate.assess(h, time.monotonic())
                    if state.startswith('ABORT_'):
                        hard = state
                        if psutil.Process(pid).create_time() != created:
                            raise RuntimeError('PID_IDENTITY_CHANGED')
                        os.killpg(pid, signal.SIGTERM)
                        try:
                            worker.wait(timeout=policy['hard_exit_grace_seconds'])
                        except subprocess.TimeoutExpired:
                            os.killpg(pid, signal.SIGKILL)
                            worker.wait()
                        break
                    time.sleep(poll_seconds)
                code = worker.wait()
            survivors = []
            for proc in psutil.process_iter(['pid', 'status']):
                try:
                    if os.getsid(proc.pid) == pid and proc.status() != psutil.STATUS_ZOMBIE:
                        survivors.append(proc.pid)
                except (ProcessLookupError, PermissionError, psutil.NoSuchProcess):
                    pass
            if survivors:
                event(state='BLOCKED_RESIDUAL_WRITERS', pids=survivors)
                return dict(status='BLOCKED_RESIDUAL_WRITERS', events=events, restarts=restarts)
            event(state='WORKER_EXITED', exit_code=code, hard_gate=hard)
            verify_bindings(bindings)
            checkpoint_report = verify_checkpoints()
            if code == 0 and hard is None:
                event(state='COMPLETE', checkpoints=checkpoint_report)
                return dict(status='PASS_COMPLETE_CHECKPOINT_WORKFLOW', events=events, restarts=restarts)
            if code != 75 and hard is None:
                return dict(status='BLOCKED_NONRESOURCE_ENGINEERING_EXIT', exit_code=code, events=events, restarts=restarts)
            if restarts >= max_resource_restarts:
                return dict(status='PAUSED_RESOURCE_RESTART_LIMIT', events=events, restarts=restarts)
            restarts += 1
            event(state='WAIT_STABLE_RESOURCE_RECOVERY', restart=restarts)
