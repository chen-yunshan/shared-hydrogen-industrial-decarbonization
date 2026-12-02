#!/usr/bin/env python3
"""Download the cited standard map and prepare its unchanged vector geometry."""
from pathlib import Path
import argparse
import collections
import hashlib
import json
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
import fitz

URL = 'https://bzdt-sbsm.obs.cn-north-4.myhuaweicloud.com/prototype/4/4o28b0625501ad13015501ad2bfc0446b.zip'
ZIP_SHA256 = '7cdae3a1439bf72630eb72c7ba8c32ff7c2ad0e9bea489c924e5b7490d1e2aff'
GEOMETRY_SHA256 = '969f8613315bda352e6cf70daffa1293e80cf5b43998d78cac2759b160393ed4'


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extract_geometry(pdf):
    """Select geographic objects by the original map's exact drawing styles."""
    with fitz.open(pdf) as document:
        page = document[0]
        drawings = page.get_drawings()
        if len(drawings) != 5187:
            raise RuntimeError('Unexpected vector-object count. Check Ghostscript and PyMuPDF versions.')
        shapes = []
        for i, drawing in enumerate(drawings):
            colour, fill, width = drawing['color'], drawing['fill'], drawing['width']
            kind = None
            if fill == (1., 1., 1.) and i < 4680: kind = 'land'
            if fill and abs(fill[0] - .97051954) < 1e-5: kind = 'land'
            if colour and abs(colour[0]) < 1e-8 and abs(colour[1] - .68093383) < 1e-5 and width is not None and abs(width - .397843) < 1e-5: kind = 'coastline'
            if colour and abs(colour[0] - .34427404) < 1e-5 and width is not None and abs(width - .745967) < 1e-5: kind = 'boundary'
            if colour and abs(colour[0] - .93041885) < 1e-5 and fill is None and width is not None and abs(width - .596773) < 1e-5: kind = 'continental_boundary'
            if 4665 <= i <= 4820 and colour and abs(colour[1] - .68093383) < 1e-5 and width is not None and abs(width - .497299) < 1e-5: kind = 'graticule'
            if 4634 <= i <= 4664: kind = 'island_symbol'
            if i >= 5180: kind = None
            if kind is None: continue
            items = []
            for item in drawing['items']:
                if item[0] in ('l', 'c'): items.append([item[0]] + [list(point) for point in item[1:]])
                elif item[0] == 're': items.append(['re', list(item[1]), item[2]])
                elif item[0] == 'qu': items.append(['qu', [list(point) for point in [item[1].ul, item[1].ur, item[1].lr, item[1].ll]]])
            shapes.append(dict(source_index=i, kind=kind, items=items, source_fill=fill,
                               source_color=colour, closePath=drawing['closePath'], even_odd=drawing['even_odd']))
        return dict(pdf_width=page.rect.width, pdf_height=page.rect.height, paths=shapes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, help='Use the cited ZIP downloaded from the official source.')
    parser.add_argument('--ghostscript', default='gs', help='Ghostscript executable; default gs.')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    out = root / 'data/external/basemap'
    out.mkdir(parents=True, exist_ok=True)
    executable = shutil.which(args.ghostscript)
    if not executable:
        raise SystemExit('Ghostscript is required to read the official EPS. Install it and rerun this command.')
    with tempfile.TemporaryDirectory(prefix='standard-map-') as temporary:
        temporary = Path(temporary)
        archive = args.archive.expanduser().resolve() if args.archive else temporary / 'standard_map.zip'
        if not args.archive:
            request = urllib.request.Request(URL, headers={'User-Agent': 'Scientific-figure-reproduction/1.0'})
            with urllib.request.urlopen(request, timeout=90) as response, archive.open('wb') as stream:
                shutil.copyfileobj(response, stream)
        if sha256(archive) != ZIP_SHA256:
            raise RuntimeError('The official ZIP does not match the recorded version. No geometry was written.')
        with zipfile.ZipFile(archive) as z:
            entries = [name for name in z.namelist() if name.lower().endswith('.eps')]
            if len(entries) != 1: raise RuntimeError('Expected one EPS in the official archive.')
            eps = temporary / 'world_standard_map.eps'
            eps.write_bytes(z.read(entries[0]))
        pdf = temporary / 'world_standard_map.pdf'
        subprocess.run([executable, '-dSAFER', '-dBATCH', '-dNOPAUSE', '-dEPSCrop', '-sDEVICE=pdfwrite',
                        '-sOutputFile=' + str(pdf), str(eps)], check=True, stdout=subprocess.DEVNULL)
        geometry = extract_geometry(pdf)
        encoded = json.dumps(geometry, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
        digest = hashlib.sha256(encoded).hexdigest()
        if digest != GEOMETRY_SHA256:
            raise RuntimeError('Converted geometry differs from the manuscript geometry. Check the converter versions.')
        target = out / 'map_paths.json'
        target.write_bytes(encoded + b'\n')
        counts = dict(collections.Counter(p['kind'] for p in geometry['paths']))
        record = dict(source_url=URL, source_archive_sha256=ZIP_SHA256, canonical_geometry_sha256=digest,
                      review_number='GS(2020)4392', geometry_counts=counts,
                      ghostscript_version=subprocess.check_output([executable, '--version'], text=True).strip(),
                      pymupdf_version=fitz.VersionBind)
        (out / 'preparation.json').write_text(json.dumps(record, indent=2) + '\n')
    print('Prepared data/external/basemap/map_paths.json from the official source.')

if __name__ == '__main__':
    main()
