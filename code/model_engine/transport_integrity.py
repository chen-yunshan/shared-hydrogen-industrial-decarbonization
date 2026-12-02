from pathlib import Path
import hashlib
import json
from release_paths import release_root

def verify_files(include_reference=False):
    root = release_root()
    manifest = json.loads((root / 'config/transport_files.json').read_text())
    checked = []
    for row in manifest['files']:
        if row['group'] == 'reference' and (not include_reference):
            continue
        path = root / row['path']
        if not path.is_file():
            raise FileNotFoundError(row['path'])
        if path.stat().st_size != row['bytes']:
            raise ValueError('File size differs from the release manifest: ' + row['path'])
        with path.open('rb') as handle:
            digest = hashlib.file_digest(handle, 'sha256').hexdigest()
        if digest != row['sha256']:
            raise ValueError('File checksum differs from the release manifest: ' + row['path'])
        checked.append(row['path'])
    return {'files_checked': len(checked), 'reference_inputs_checked': include_reference}
