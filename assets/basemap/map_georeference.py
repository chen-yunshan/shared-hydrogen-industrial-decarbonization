"""Original GS(2020)4392 map geometry and graticule-derived overlay transform.
Coordinates returned by lonlat_to_pixel use the source JPG's upper-left origin
(7016 x 4961). No map boundary is reprojected or reconstructed.
Official projection parameters are not supplied in the source EPS.
"""
from pathlib import Path
import json
import numpy as np
from scipy.interpolate import RectBivariateSpline
ROOT=Path(__file__).parent
C=json.loads((ROOT/'map_config.json').read_text())
_SCALE=np.array([C['pixel_width']/C['pdf_width'],C['pixel_height']/C['pdf_height']])
_FX=RectBivariateSpline(C['latitude_nodes'],C['longitude_delta_nodes'],C['pdf_x'],s=0)
_FY=RectBivariateSpline(C['latitude_nodes'],C['longitude_delta_nodes'],C['pdf_y'],s=0)

def lonlat_to_pixel(lon,lat):
    lon,lat=np.broadcast_arrays(np.asarray(lon,dtype=float),np.asarray(lat,dtype=float))
    if np.any(abs(lat)>75):raise ValueError('Validated graticule interpolation is restricted to 75 S–75 N.')
    delta=(lon-150+180)%360-180
    return _FX.ev(lat,delta)*_SCALE[0],_FY.ev(lat,delta)*_SCALE[1]

def lonlat_to_pdf(lon,lat):
    x,y=lonlat_to_pixel(lon,lat);return x/_SCALE[0],y/_SCALE[1]

def _path(record):
    from matplotlib.path import Path as MPath
    vertices=[];codes=[];last=None;sub_start=None
    def begin(p):
        nonlocal last,sub_start
        if last is None or not np.allclose(last,p,atol=1e-6):
            vertices.append(p);codes.append(MPath.MOVETO);sub_start=p
        last=p
    for item in record['items']:
        typ=item[0]
        if typ=='l':
            begin(item[1]);vertices.append(item[2]);codes.append(MPath.LINETO);last=item[2]
        elif typ=='c':
            begin(item[1]);vertices.extend(item[2:]);codes.extend([MPath.CURVE4]*3);last=item[-1]
        elif typ=='re':
            x0,y0,x1,y1=item[1];p=[[x0,y0],[x1,y0],[x1,y1],[x0,y1],[x0,y0]];vertices.extend(p);codes.extend([MPath.MOVETO,MPath.LINETO,MPath.LINETO,MPath.LINETO,MPath.CLOSEPOLY]);last=None
        elif typ=='qu':
            p=item[1];vertices.extend(p+[p[0]]);codes.extend([MPath.MOVETO,MPath.LINETO,MPath.LINETO,MPath.LINETO,MPath.CLOSEPOLY]);last=None
    if record['closePath'] and last is not None and sub_start is not None:
        vertices.append(sub_start);codes.append(MPath.CLOSEPOLY)
    return MPath(np.asarray(vertices)*_SCALE,np.asarray(codes))

def draw_basemap(ax,include_graticule=True,include_continental_boundary=True,
                 land='#f0f1f2',coast='#b7bdc2',boundary='#959da4',graticule='#e4e7e9'):
    """Draw original path geometry in source-JPG pixel coordinates; no label remnants.
    All source islands, including the 31 point island symbols, are retained.
    Fonts and source legend are replaced by the parent figure's own 6pt labels.
    """
    from matplotlib.patches import PathPatch
    geometry = ROOT.parents[1] / 'data/external/basemap/map_paths.json'
    if not geometry.exists():
        raise FileNotFoundError('Run python code/figures/prepare_basemap.py to obtain the cited official map.')
    data=json.loads(geometry.read_text())
    for r in data['paths']:
        kind=r['kind'];fill=r['source_fill'];face='none';edge='none';lw=0.25;ls='solid';z=0
        if kind=='land':face=land
        elif kind=='coastline':
            edge=coast
            if fill is not None:
                face='white' if (fill[0]>.6 and fill[0]<.9) else land
        elif kind=='island_symbol':face=coast;edge='none'
        elif kind=='boundary':edge=boundary;lw=.5;z=1
        elif kind=='continental_boundary':
            if not include_continental_boundary:continue
            edge=coast;ls=(0,(2,1));z=1
        elif kind=='graticule':
            if not include_graticule:continue
            edge=graticule;z=.5
        ax.add_patch(PathPatch(_path(r),facecolor=face,edgecolor=edge,lw=lw,linestyle=ls,zorder=z,joinstyle='round',capstyle='round'))
    ax.set_xlim(0,C['pixel_width']);ax.set_ylim(C['pixel_height'],0);ax.set_aspect('equal');ax.axis('off')
    return ax
