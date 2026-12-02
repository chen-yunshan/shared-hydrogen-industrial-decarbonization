from release_paths import release_root
import json
import os
from pathlib import Path
import tempfile
from nh3_asu import digest, POLICY

def address(raw, request):
    return digest({'namespace': POLICY['release_id'], 'dependency_hash': raw.dependency_hash, 'request': request})

def cached_evaluate(raw, request, root):
    from executor import evaluate_request, HERE
    root = Path(root).resolve()
    if root.is_relative_to(HERE):
        raise ValueError('CACHE_MUST_BE_OUTSIDE_SEALED_PACKAGE')
    k = address(raw, request)
    directory = root / POLICY['release_id'] / raw.dependency_hash / k[:2]
    path = directory / (k + '.json')
    if path.exists():
        envelope = json.loads(path.read_text())
        r = envelope['result']
        if envelope['address'] != k or envelope['sha256'] != digest(r) or r['request_hash'] != digest(request) or (r['formula_dependency_hash'] != raw.dependency_hash) or (r['release_id'] != POLICY['release_id']):
            raise ValueError('CACHE_INTEGRITY_CONFLICT')
        return (r, True)
    result = evaluate_request(raw, request)
    if result['status'] != 'EVALUATED_RAW':
        return (result, False)
    envelope = {'address': k, 'sha256': digest(result), 'result': result}
    directory.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.pending-', dir=directory)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(envelope, f, sort_keys=True, ensure_ascii=False, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, path)
        except FileExistsError:
            if json.loads(path.read_text()) != envelope:
                raise ValueError('CACHE_CONCURRENT_FIELD_CONFLICT')
        dfd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        os.unlink(tmp)
    return (result, False)
