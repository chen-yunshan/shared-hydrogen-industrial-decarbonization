"""Render Figure 2 from its archived figure data."""
from pathlib import Path
import importlib.util
import json
import hashlib
import numpy as np
import pandas as pd
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle
from matplotlib.colors import Normalize, ListedColormap
from PIL import Image
from palette_transform import soften, cost_colormap

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
FIGURE_NAME = "figure_2"
from figure_support import figure_paths, configure_font, export_figure
DATA, OUT, QA, DER = figure_paths(PROJECT, FIGURE_NAME)
FONT, FONT_FAMILY = configure_font()
ROOT = HERE
MM=1/25.4
WIDTH,HEIGHT=180.,158.
PROD=soften('#6F4C9B', .88)
DIST=soften('#5B3F95', .88)
TRANS=soften('#E69F00', .82)
INK='#202020'
GREY='#727272'
IQR=soften('#9985BF', .88)
interval_marks={}
COST_CMAP=cost_colormap()
NORM=Normalize(2,12)
mpl.rcParams.update({'font.family':FONT_FAMILY,'font.size':6.5,'axes.titlesize':7,'axes.labelsize':6.5,
    'xtick.labelsize':6,'ytick.labelsize':6,'legend.fontsize':6,'axes.linewidth':.6,
    'xtick.major.width':.5,'ytick.major.width':.5,'xtick.major.size':2,'ytick.major.size':2,
    'xtick.minor.visible':False,'ytick.minor.visible':False,'lines.linewidth':.8,
    'axes.spines.top':False,'axes.spines.right':False,'axes.grid':False,
    'text.color':INK,'axes.labelcolor':INK,'xtick.color':INK,'ytick.color':INK,
    'svg.fonttype':'none','pdf.fonttype':42,'ps.fonttype':42,'savefig.facecolor':'white'})

all_d=pd.read_csv(DATA/'all_facilities.csv')
d=pd.read_csv(DATA/'finite_cost_facilities.csv')
fig=plt.figure(figsize=(WIDTH*MM,HEIGHT*MM),facecolor='white',dpi=150)
axes={}

def ax_mm(name,x,y,w,h):
    ax=fig.add_axes([x/WIDTH,y/HEIGHT,w/WIDTH,h/HEIGHT])
    axes[name]=ax
    return ax

def heading(letter,title,x,y):
    fig.text(x/WIDTH,y/HEIGHT,letter,fontsize=8,fontweight='bold',va='baseline')

def style(ax,axis='x'):
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.tick_params(direction='out',pad=2)
    if axis=='x': ax.spines['left'].set_visible(False);ax.tick_params(axis='y',length=0)

heading('a','',3,155)
ax=ax_mm('a',7.5,41,165,165*4360/7016)
georef_file=PROJECT/'assets/basemap/map_georeference.py'
if not georef_file.exists():
    raise RuntimeError('Official basemap georeference is required before drawing panel a.')
spec=importlib.util.spec_from_file_location('map_georeference',georef_file)
geo=importlib.util.module_from_spec(spec);spec.loader.exec_module(geo)
im_w,im_h=7016,4961
geo.draw_basemap(ax,include_continental_boundary=False,land='#F4F5F6',coast='#C2C8CD',boundary='#A4ADB5',graticule='#E9ECEF')
px,py=geo.lonlat_to_pixel(d.lon.to_numpy(),d.lat.to_numpy())
order=np.argsort(-d.total_usd2024_kg.to_numpy())
points=ax.scatter(np.asarray(px)[order],np.asarray(py)[order],c=d.total_usd2024_kg.to_numpy()[order],cmap=COST_CMAP,norm=NORM,s=6.0,edgecolor='#555555',linewidth=.25,zorder=3)
missing=all_d.loc[all_d.reference_status.eq('no_eligible_route')]
mx,my=geo.lonlat_to_pixel(missing.lon.to_numpy(),missing.lat.to_numpy())
ax.scatter(mx,my,s=14,marker='X',facecolor='white',edgecolor=INK,linewidth=.5,zorder=5)
# Local distance scale follows the original map's curved parallel.
lat_scale=-45.
radius=6378137/np.sqrt(1-0.00669437999014*np.sin(np.deg2rad(lat_scale))**2)
delta_lon=np.rad2deg(3000000/(radius*np.cos(np.deg2rad(lat_scale))))
slon=np.linspace(200,200+delta_lon,40)
sx,sy=geo.lonlat_to_pixel(slon,np.full_like(slon,lat_scale))
ax.plot(sx,sy,color=INK,lw=.7,zorder=4)
for xx,yy in [(sx[0],sy[0]),(sx[-1],sy[-1])]:ax.plot([xx,xx],[yy-45,yy+45],color=INK,lw=.5,zorder=4)
ax.text(np.mean(sx),np.mean(sy)+155,'3,000 km at 45° S',ha='center',va='top',fontsize=5.5,zorder=5)
nx,ny=geo.lonlat_to_pixel([175,175],[55,70])
ax.annotate('',xy=(nx[1],ny[1]),xytext=(nx[0],ny[0]),arrowprops={'arrowstyle':'-|>','lw':.6,'color':INK,'mutation_scale':6},zorder=5)
ax.text(nx[1],ny[1]-95,'N',ha='center',fontsize=6,zorder=5)
for ll,lab in [(0,'0°'),(-60,'60° S')]:
    xx,yy=geo.lonlat_to_pixel(-29,ll)
    ax.text(xx-40,yy,lab,ha='right',va='center',fontsize=5.5,color=GREY,zorder=5)
ax.set_xlim(0,im_w);ax.set_ylim(4760,400);ax.axis('off')
# Trim only blank source-page margins: all land, coast and graticule paths remain.
cbax=ax_mm('colorbar',40,150.5,65,2.3)
cb=fig.colorbar(points,cax=cbax,orientation='horizontal',ticks=[2,4,6,8,10,12]);cb.outline.set_linewidth(.5)
cb.solids.set_rasterized(False)
cb.ax.tick_params(labelsize=5.5,pad=1,length=1.5)
fig.text(40/WIDTH,155/HEIGHT,'Reference delivery cost (2024 US$/kg)',fontsize=6)
fig.legend(handles=[Line2D([],[],marker='X',color='none',markerfacecolor='white',markeredgecolor=INK,markeredgewidth=.5,markersize=4,label='No eligible candidate (n = 5)')],loc='center left',bbox_to_anchor=(115/WIDTH,154/HEIGHT),fontsize=5.8,frameon=False,handletextpad=.35,borderaxespad=0)

heading('b','',3,39)
ax=ax_mm('b',13,10,36,26)
ecdf=pd.read_csv(DATA/'reference_cost_ecdf.csv')
ax.step(ecdf.reference_cost_usd2024_kg,ecdf.cumulative_facility_percent,where='post',color=DIST,lw=1)
p=(d.total_usd2024_kg.lt(5)).mean()*100
median=d.total_usd2024_kg.median()
ax.plot([0,5,5],[p,p,0],color=GREY,lw=.5,ls=(0,(2,2)))
ax.scatter([5],[p],s=9,color=DIST,zorder=5)
ax.text(1,31,f'{p:.1f}% below 5',fontsize=5.7)
ax.text(.04,.96,f'n = {len(d):,}',ha='left',va='top',transform=ax.transAxes,fontsize=5.7)
ax.text(.04,.76,f'Median: {median:.2f}',ha='left',va='top',transform=ax.transAxes,fontsize=5.7)
ax.set(xlim=(0,12),ylim=(0,103),xticks=[0,4,8,12],yticks=[0,50,100],xlabel='Reference cost (2024 US$/kg)',ylabel='Facilities (%)')
ax.xaxis.label.set_size(5.8);ax.yaxis.label.set_size(6)
style(ax,axis='both')

heading('c','',57,39)
ax=ax_mm('c',77,10,36,26)
countries=pd.read_csv(DATA/'country_cost_summary.csv')
cn={'China':'CHN','Japan':'JPN','India':'IND','Germany':'DEU','United States':'USA','Russia':'RUS'}
country_arrays=[d.loc[d.country_iso3.eq(cn[n]),'total_usd2024_kg'].to_numpy() for n in countries.group]

def intervalplot(ax,frame,arrays,labels,panel):
    ax.set_ylim(.5,len(frame)+.5)
    ax.invert_yaxis()
    axis_height_pt=ax.get_position().height*HEIGHT*72/25.4
    band_height=2.2/axis_height_pt*len(frame)
    marks=[]
    for y,(row,values) in enumerate(zip(frame.itertuples(),arrays),1):
        assert len(values)==int(row.n)
        ax.plot([row.whisker_low,row.whisker_high],[y,y],color=GREY,lw=.6,solid_capstyle='butt',zorder=1)
        ax.add_patch(Rectangle((row.q25,y-band_height/2),row.q75-row.q25,band_height,
            facecolor=IQR,edgecolor='none',linewidth=0,zorder=2))
        outliers=values[(values<row.whisker_low)|(values>row.whisker_high)]
        ax.plot(outliers,np.full(len(outliers),y),'o',markersize=1.3,markerfacecolor='white',
            markeredgecolor=GREY,markeredgewidth=.3,zorder=3)
        ax.plot(row.median,y,'o',color=DIST,markersize=2.4,markeredgewidth=0,zorder=4)
        marks.append({'group':row.group,'n':int(row.n),'q25':float(row.q25),'median':float(row.median),
            'q75':float(row.q75),'whisker_low':float(row.whisker_low),'whisker_high':float(row.whisker_high),
            'outliers':[float(v) for v in outliers]})
    ax.set_yticks(range(1,len(frame)+1),labels)
    ax.set(xlim=(0,12),xticks=[0,4,8,12]);style(ax)
    interval_marks[panel]=marks

labels=[f"{'US' if name=='United States' else name} ({int(n)})" for name,n in zip(countries.group,countries.n)]
intervalplot(ax,countries,country_arrays,labels,'c')
ax.set_xlabel('Reference cost (2024 US$/kg)',fontsize=5.8)
ax.tick_params(axis='y',labelsize=5.8)

heading('d','',120,39)
ax=ax_mm('d',145,10,32,26)
sectors=pd.read_csv(DATA/'sector_cost_summary.csv')
sn={'Methanol':'methanol','Ammonia':'ammonia','Refining':'refining','Direct reduced iron':'dri'}
short_sector={'Direct reduced iron':'Direct reduced\niron'}
labels=[f"{short_sector.get(name,name)} ({int(n)})" for name,n in zip(sectors.group,sectors.n)]
intervalplot(ax,sectors,[d.loc[d.sector.eq(sn[n]),'total_usd2024_kg'].to_numpy() for n in sectors.group],labels,'d')
ax.set_xlabel('Reference cost (2024 US$/kg)',fontsize=6)

heading('e','',45.5,82)
ax_e=ax_mm('e',51,66,22,14)
heading('f','',111,101)
ax_f=ax_mm('f',118.5,79.5,22,21)

def stack(ax,frame,group_labels,ylabel):
    y=np.arange(len(frame))
    ax.barh(y,frame.production_with_loss_mean,color=PROD,height=.65,linewidth=.3,edgecolor='white')
    ax.barh(y,frame.transport_mean,left=frame.production_with_loss_mean,color=TRANS,height=.65,linewidth=.3,edgecolor='white')
    for yy,row in zip(y,frame.itertuples()):
        ax.text(row.total_mean+.28,yy,f'{row.total_mean:.2f}',ha='left',va='center',fontsize=5.5)
    ax.set(xlim=(0,15),ylim=(len(frame)-.5,-.5),xticks=[0,5,10,15],yticks=y,yticklabels=group_labels)
    ax.set_xlabel('Mean cost\n(2024 US$/kg)',fontsize=5.5,labelpad=1.3)
    style(ax)
    ax.tick_params(axis='x',labelsize=5.5,pad=1.2)
    ax.tick_params(axis='y',labelsize=5.5,pad=1.5)
    # Compact white plotting cores keep graticules quiet; surrounding map is intact.
    ax.set_facecolor('white')
    for text in [*ax.get_xticklabels(), *ax.get_yticklabels(), ax.xaxis.label]:
        text.set_bbox({'facecolor':'white','edgecolor':'none','pad':.25})

e=pd.read_csv(DATA/'cost_group_components.csv')
f=pd.read_csv(DATA/'country_cost_components.csv')
stack(ax_e,e,e.group.tolist(),'Mean cost (2024 US$/kg)')
stack(ax_f,f,['China','Japan','India','Germany','US','Russia'],'Mean cost (2024 US$/kg)')
ax_e.tick_params(axis='x',labelsize=5.5)
ax_f.tick_params(axis='x',labelsize=5.5)
fig.legend(handles=[Patch(facecolor=PROD,label='Production, including route losses'),Patch(facecolor=TRANS,label='Full transport chain')],loc='center',bbox_to_anchor=(90/WIDTH,145.5/HEIGHT),ncol=2,frameon=False,fontsize=5.8,handlelength=1.2,handletextpad=.5,columnspacing=1.5,borderaxespad=0)

fig.canvas.draw()
renderer=fig.canvas.get_renderer()
texts=[]
for artist in fig.findobj(mpl.text.Text):
    if not artist.get_visible() or not artist.get_text():continue
    bb=artist.get_window_extent(renderer)
    texts.append({'text':artist.get_text(),'fontsize_pt':artist.get_fontsize(),'bbox_px':[float(v) for v in bb.extents]})
qa={'width_mm':WIDTH,'height_mm':HEIGHT,'caption_reserve_mm':210-HEIGHT,'backend':'Python / matplotlib',
    'font':FONT_FAMILY,'min_editable_font_pt':min(t['fontsize_pt'] for t in texts),'panel_labels':['a','b','c','d','e','f'],
    'data_counts':{'all':len(all_d),'finite':len(d),'no_candidate':len(missing)},'colour_space':'RGB',
    'palette':{'reference_cost':'plasma, 0–90% of native colour range, HSV saturation × 0.88; HSV value and alpha unchanged','distribution':DIST,'interquartile_interval':IQR,'production':PROD,'transport':TRANS},
    'text_elements':texts,'map_georeference_status':'Original geographic boundary geometry retained; original labels removed, colours restyled; facilities registered to original graticule. See assets/basemap/map_config.json.'}
qa['axes_tight_bbox_mm']={name:[float(v)*25.4/fig.dpi for v in a.get_tightbbox(renderer).extents]
    for name,a in axes.items()}
qa['map_axes_mm']=[7.5,41,165,165*4360/7016]
qa['composition_bar_counts']={'e':len(e),'f':len(f)}
qa['inset_axes_mm']={'e':[51,66,22,14],'f':[118.5,79.5,22,21]}
qa['inset_row_pitch_mm']={'e':14/len(e),'f':21/len(f)}
qa['inset_opaque_footprints_mm']={}
for name,inset_ax in [('e',ax_e),('f',ax_f)]:
    bb=inset_ax.get_window_extent(renderer)
    footprints=[[float(v)*25.4/fig.dpi for v in bb.extents]]
    for text in [*inset_ax.get_xticklabels(),*inset_ax.get_yticklabels(),inset_ax.xaxis.label]:
        if text.get_bbox_patch() is not None:
            bb=text.get_bbox_patch().get_window_extent(renderer)
            footprints.append([float(v)*25.4/fig.dpi for v in bb.extents])
    qa['inset_opaque_footprints_mm'][name]=footprints
export_figure(fig, OUT, 'Figure2', preview_dpi=300)
(QA/'layout_checks.json').write_text(json.dumps(qa,ensure_ascii=False,indent=2))
(QA/'interval_marks.json').write_text(json.dumps(interval_marks,ensure_ascii=False,indent=2))
plt.close(fig)
print('Exported Figure 2 at 180 × 158 mm, with 52 mm reserved for the caption.')
