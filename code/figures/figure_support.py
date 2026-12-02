"""Shared paths and font selection for manuscript figures."""
from pathlib import Path
import os
import warnings
from matplotlib import font_manager


def figure_paths(project, name):
    """Keep packaged inputs read-only and place all generated files under results."""
    data = project / 'data' / 'figures' / name
    base = Path(os.environ.get('FIGURE_OUTPUT_DIR', project / 'results' / 'figures'))
    if not base.is_absolute():
        base = project / base
    output = base / name
    checks = output / 'checks'
    derived = output / 'derived'
    for folder in [output, checks, derived, output / 'panels', output / 'legends']:
        folder.mkdir(parents=True, exist_ok=True)
    return data, output, checks, derived


def configure_font():
    """Use Arial when available, with an explicit open-font alternative."""
    directory = os.environ.get('FIGURE_FONT_DIR')
    if directory:
        directory = Path(directory).expanduser()
        if not directory.is_dir():
            raise FileNotFoundError('FIGURE_FONT_DIR must identify a font directory.')
        for font in sorted(directory.rglob('*.ttf')):
            font_manager.fontManager.addfont(str(font))
    requested = os.environ.get('FIGURE_FONT')
    candidates = [requested] if requested else ['Arial', 'Liberation Sans', 'DejaVu Sans']
    for family in candidates:
        try:
            filename = font_manager.findfont(family, fallback_to_default=False)
        except ValueError:
            continue
        if family != 'Arial':
            warnings.warn(f'Using {family}. The manuscript figures use Arial; glyph metrics may differ.')
        return filename, family
    raise RuntimeError('Install Arial or Liberation Sans, or set FIGURE_FONT and FIGURE_FONT_DIR.')


def export_figure(fig, output, stem, preview_dpi=300):
    """Export the fixed-size canvas without changing its layout."""
    from PIL import Image
    quick = os.environ.get('FIGURE_QUICK') == '1'
    fig.savefig(output / f'{stem}.pdf', dpi=600, bbox_inches=None)
    fig.savefig(output / f'{stem}_preview.png', dpi=preview_dpi, bbox_inches=None)
    if not quick:
        fig.savefig(output / f'{stem}.svg', dpi=600, bbox_inches=None)
        png = output / f'{stem}_600dpi.png'
        fig.savefig(png, dpi=600, bbox_inches=None)
        with Image.open(png) as im:
            rgb = im.convert('RGB')
            rgb.save(png, dpi=(600, 600))
            rgb.save(output / f'{stem}_600dpi.tiff',
                     compression='tiff_lzw', dpi=(600, 600))
