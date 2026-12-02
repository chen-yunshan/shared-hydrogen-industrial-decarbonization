"""Exact road-query process and physical-path digest."""
from __future__ import annotations
from pathlib import Path
from typing import Any
import atexit, hashlib, json, os, select, struct, subprocess, threading, time
DISTANCE_CROSS_ENGINE_TOLERANCE_KM = 1e-4
FLOOR_SERVICE_READY = "READY_EXACT_FLOOR_CH_LU_SERVICE"
FLOOR_QUERY_PASS = "PASS_EXACT_FLOOR_CH_LU_CERTIFIED_ROUTE"
FLOOR_SHUTDOWN_PASS = "PASS_EXACT_FLOOR_CH_SERVICE_SHUTDOWN"

class PersistentExactFloorCHService:
    """Persistent exact road routing with integer lower and raw-weight upper distances."""

    def _read_response(self, timeout: float, phase: str) -> dict[str, Any]:
        if self.process.stdout is None:
            raise RuntimeError('V2_CH_SERVICE_STDOUT_MISSING')
        ready, _, _ = select.select([self.process.stdout], [], [], timeout)
        if not ready:
            raise RuntimeError(f'V2_CH_SERVICE_{phase.upper()}_TIMEOUT:{timeout}')
        line = self.process.stdout.readline()
        if not line:
            code = self.process.poll()
            raise RuntimeError(f'V2_CH_SERVICE_{phase.upper()}_EOF:exit={code}')
        try:
            value = json.loads(line)
        except json.JSONDecodeError as error:
            raise RuntimeError(f'V2_CH_SERVICE_{phase.upper()}_JSON_FAIL') from error
        if not isinstance(value, dict):
            raise RuntimeError(f'V2_CH_SERVICE_{phase.upper()}_OBJECT_FAIL')
        return value

    def __init__(self, runtime: dict[str, Any], stderr_path: Path):
        self.runtime = runtime
        self.lock = threading.RLock()
        self.closed = False
        self.sequence = 0
        self.stderr_path = stderr_path
        stderr_path.parent.mkdir(parents=True, exist_ok=True)
        self.stderr_handle = stderr_path.open('ab', buffering=0)
        started = time.perf_counter()
        self.process = subprocess.Popen([str(runtime['binary_path']), 'serve', str(runtime['index_path']), str(runtime['index_manifest_path'])], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.stderr_handle, text=True, bufsize=1, start_new_session=False)
        try:
            startup = self._read_response(float(os.environ.get('HYDROGEN_ROAD_STARTUP_TIMEOUT_SECONDS', '900')), 'startup')
        except Exception:
            self.close()
            raise
        if startup.get('request_id') != '__startup__' or startup.get('status') != FLOOR_SERVICE_READY or startup.get('complete_graph_sha256') != runtime['complete_graph_sha256'] or (int(startup.get('node_count', -1)) != runtime['node_count']) or (int(startup.get('undirected_edge_count', -1)) != runtime['undirected_edge_count']) or (int(startup.get('weight_scale_units_per_km', -1)) != runtime['weight_scale_units_per_km']) or (startup.get('cargo_overflow_checks_enabled') is not True):
            self.close()
            raise RuntimeError(f'V2_FLOOR_SERVICE_STARTUP_IDENTITY_FAIL:{startup}')
        self.startup = startup
        self.startup_wall_seconds = time.perf_counter() - started
        atexit.register(self.close)

    def query(self, request: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            if self.closed or self.process.poll() is not None:
                raise RuntimeError(f'V2_FLOOR_SERVICE_NOT_RUNNING:exit={self.process.poll()}')
            self.sequence += 1
            assert self.process.stdin is not None
            self.process.stdin.write(json.dumps(request, sort_keys=True, separators=(',', ':')) + '\n')
            self.process.stdin.flush()
            result = self._read_response(float(os.environ.get('HYDROGEN_ROAD_QUERY_TIMEOUT_SECONDS', '600')), 'query')
            if result.get('request_id') != request.get('request_id'):
                raise RuntimeError('V2_FLOOR_SERVICE_RESPONSE_REQUEST_ID_FAIL')
            if result.get('status') not in {FLOOR_QUERY_PASS, 'EXACT_NO_PATH_IN_COMPLETE_FROZEN_GRAPH'}:
                raise RuntimeError(f"V2_FLOOR_SERVICE_QUERY_HARD_FAIL:{result.get('status')}:{result.get('error', '')}")
            if result.get('deterministic_pass') is not True or int(result.get('deterministic_repeats', -1)) != int(request.get('repeats', 1)):
                raise RuntimeError('V2_FLOOR_QUERY_DETERMINISM_FAIL')
            return result

    def close(self) -> None:
        with self.lock:
            if self.closed:
                return
            self.closed = True
            try:
                graceful = False
                if self.process.poll() is None and self.process.stdin is not None:
                    self.process.stdin.write(json.dumps({'op': 'shutdown', 'request_id': '__python_floor_shutdown__'}) + '\n')
                    self.process.stdin.flush()
                    try:
                        response = self._read_response(10.0, 'shutdown')
                        graceful = response.get('request_id') == '__python_floor_shutdown__' and response.get('status') == FLOOR_SHUTDOWN_PASS
                    except Exception:
                        pass
                if graceful and self.process.poll() is None:
                    try:
                        self.process.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        graceful = False
                if not graceful and self.process.poll() is None:
                    self.process.terminate()
                try:
                    self.process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=15)
            finally:
                for handle in (self.process.stdin, self.process.stdout):
                    if handle is not None:
                        try:
                            handle.close()
                        except Exception:
                            pass
                self.stderr_handle.close()

def _floor_service_physical_path_digest(path: list[int]) -> str:
    """Hash physical node identifiers using unsigned 64-bit little-endian words."""
    return hashlib.sha256(b''.join((struct.pack('<Q', int(node)) for node in path))).hexdigest()
