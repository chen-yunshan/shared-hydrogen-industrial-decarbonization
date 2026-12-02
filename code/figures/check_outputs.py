#!/usr/bin/env python3
"""Check archived plotting tables, export dimensions and recorded image hashes."""
from pathlib import Path
import argparse
import hashlib
import json
import xml.etree.ElementTree as ET
import numpy as np
from PIL import Image
import fitz


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--require-identical', action='store_true', help='Require exact preview pixels, for the recorded font and environment.')
    parser.add_argument('--require-full-exports', action='store_true', help='Check RGB 600 dpi PNG/TIFF and editable vector SVG/PDF exports.')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    output = args.output_dir or root / 'results' / 'figures'
    if not output.is_absolute(): output = root / output
    manifest = json.loads((root / 'data/figures/manifest.json').read_text())
    for record in manifest:
        assert hashlib.sha256((root / record['file']).read_bytes()).hexdigest() == record['sha256'], record['file']
    report = {'input_tables_checked': len(manifest), 'figures': []}
    references = json.loads((root / 'reference/figures/manifest.json').read_text())
    for reference in references:
        folder = output / reference['figure']
        with Image.open(folder / reference['preview_file']) as image:
            image = image.convert('RGB')
            assert list(image.size) == reference['preview_pixels'], reference['figure']
            digest = hashlib.sha256(image.tobytes()).hexdigest()
        with fitz.open(folder / reference['pdf_file']) as pdf:
            size = list(pdf[0].rect)
            pdf_images = sum(len(page.get_images()) for page in pdf)
        assert np.allclose(reference['pdf_rectangle_points'], size, atol=1e-5), reference['figure']
        identical = digest == reference['preview_rgb_sha256']
        if args.require_identical: assert identical, reference['figure']
        record = {'figure': reference['figure'], 'pdf_size_points': size[2:],
            'reference_pixels_identical': identical, 'preview_rgb_sha256': digest}
        if args.require_full_exports:
            raster_hashes = []
            for key in ('png_file', 'tiff_file'):
                with Image.open(folder / reference[key]) as raster:
                    assert raster.mode == 'RGB', (reference['figure'], key, raster.mode)
                    assert list(raster.size) == reference['png_pixels'], (reference['figure'], key)
                    assert np.allclose(raster.info.get('dpi', (0, 0)), [600, 600], atol=0.1), (reference['figure'], key)
                    raster_hashes.append(hashlib.sha256(raster.tobytes()).hexdigest())
            assert raster_hashes[0] == raster_hashes[1], reference['figure']
            full_identical = raster_hashes[0] == reference['png_rgb_sha256']
            if args.require_identical:
                assert full_identical, (reference['figure'], '600 dpi pixels')
            svg = ET.parse(folder / reference['svg_file']).getroot()
            svg_images = sum(element.tag.rsplit('}', 1)[-1] == 'image' for element in svg.iter())
            svg_text = sum(element.tag.rsplit('}', 1)[-1] == 'text' for element in svg.iter())
            assert svg_images == 0 and pdf_images == 0, reference['figure']
            assert svg_text > 0, reference['figure']
            record['full_exports'] = {'rgb_600dpi_png_tiff': True,
                'png_tiff_pixels_identical': True, 'png_rgb_sha256': raster_hashes[0],
                'reference_pixels_identical': full_identical,
                'svg_text_elements': svg_text, 'svg_images': svg_images, 'pdf_images': pdf_images}
        report['figures'].append(record)
    target = output / 'reproduction_checks.json'
    target.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))

if __name__ == '__main__':
    main()
