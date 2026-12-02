#!/usr/bin/env python3
"""Render Supplementary Figure 2 with Python, from the archived plot data only."""
from pathlib import Path
import json
import colorsys
import hashlib
import numpy as np
import pandas as pd
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from PIL import Image
import fitz

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
FIGURE_NAME = "supplementary_figure_2"
from figure_support import figure_paths, configure_font, export_figure
DATA, OUT, QA, DER = figure_paths(PROJECT, FIGURE_NAME)
FONT, FONT_FAMILY = configure_font()
ROOT = HERE
W,H=180.,153.
MM=1/25.4
def moderate_desaturation(hex_colour, factor):
    h, s, v = colorsys.rgb_to_hsv(*mpl.colors.to_rgb(hex_colour))
    return colorsys.hsv_to_rgb(h, s * factor, v)
INK='#202020'; GREY='#727272'; LIGHT='#C5CCD2'
BLUE=moderate_desaturation('#0072B2', .88)
ORANGE=moderate_desaturation('#E69F00', .82)
PURPLE=moderate_desaturation('#5B3F95', .88)
HOUR_COLORS={'BASELINE':GREY,'UNIFORM3750':ORANGE}
COUNTRY_COLORS={'CHN':BLUE,'USA':ORANGE,'DEU':PURPLE,'OTHER':LIGHT}
COUNTRY_NAMES={'CHN':'China','USA':'United States','DEU':'Germany','OTHER':'Other'}
mpl.rcParams.update({'font.family':FONT_FAMILY,'font.size':6.5,'axes.labelsize':6.5,
 'xtick.labelsize':6.5,'ytick.labelsize':6.5,'legend.fontsize':6.5,'axes.linewidth':.6,
 'xtick.major.width':.5,'ytick.major.width':.5,'xtick.major.size':2,'ytick.major.size':2,
 'lines.linewidth':.85,'axes.spines.top':False,'axes.spines.right':False,
 'axes.grid':False,'text.color':INK,'axes.labelcolor':INK,'xtick.color':INK,'ytick.color':INK,
 'svg.fonttype':'none','pdf.fonttype':42,'ps.fonttype':42,'savefig.facecolor':'white',
 'mathtext.fontset':'custom','mathtext.rm':FONT_FAMILY,'mathtext.it':FONT_FAMILY + ':italic','mathtext.bf':FONT_FAMILY + ':bold','mathtext.cal':FONT_FAMILY})
fig=plt.figure(figsize=(W*MM,H*MM),dpi=150,facecolor='white')
axes={}
def ax_mm(key,x,y,w,h):
    a=fig.add_axes([x/W,y/H,w/W,h/H]);axes[key]=a
    a.tick_params(direction='out',pad=2)
    return a
def label(letter,x,y):
    return fig.text(x/W,y/H,letter,fontsize=8,fontweight='bold',ha='left',va='baseline')

# A large distribution panel is divided into boundary facets, preserving all four configurations.
label('a',2,147)
fig.legend(handles=[Line2D([],[],color=GREY,lw=1,label='Baseline'),
                    Line2D([],[],color=ORANGE,lw=1,label='3,750 h')],
           loc='center left',bbox_to_anchor=(14/W,149/H),ncol=2,frameon=False,
           handlelength=1.7,handletextpad=.5,columnspacing=1.2,borderaxespad=0)
fig.legend(handles=[Line2D([],[],color=INK,lw=.85,label='ALK'),
                    Line2D([],[],color=INK,lw=.85,ls=(0,(3,1.6)),label='PEM')],
           loc='center left',bbox_to_anchor=(73/W,149/H),ncol=2,frameon=False,
           handlelength=1.7,handletextpad=.5,columnspacing=1.0,borderaxespad=0)
ecdf=pd.read_csv(DATA/'reference_cost_ecdf.csv')
for boundary,x in [('C0',15),('C1',70)]:
    ax=ax_mm('a_'+boundary,x,86,43,55)
    for tech,style in [('ALK','solid'),('PEM',(0,(3,1.6)))]:
        for hours in ['BASELINE','UNIFORM3750']:
            z=ecdf[(ecdf.technology==tech)&(ecdf.boundary_case==boundary)&(ecdf.hours_assumption==hours)]
            assert len(z)=={'C0':676,'C1':1143}[boundary]
            ax.step(np.r_[2,z.reference_cost_usd2024_kg.values,16],
                    np.r_[0,z.cumulative_facility_pct.values,100],where='post',
                    color=HOUR_COLORS[hours],ls=style,lw=.85)
    ax.set_xlim(2,16);ax.set_ylim(0,102);ax.set_xticks([4,8,12,16]);ax.set_yticks([0,25,50,75,100])
    ax.text(.04,.965,f'{boundary}  n = {676 if boundary=="C0" else "1,143"}',
            transform=ax.transAxes,va='top',fontsize=6.5)
    ax.grid(axis='y',lw=.35,color='#E8EBED',zorder=0)
    if boundary=='C0':ax.set_ylabel('Cumulative facilities (%)',labelpad=3)
    else:ax.tick_params(axis='y',labelleft=False)
fig.text(64/W,77/H,'Reference delivery cost (2024 USD kg$^{-1}$)',ha='center',fontsize=6.5)

label('b',121,147)
ax=ax_mm('b',138,93,36,43)
corr=pd.read_csv(DATA/'cost_supply_rank_correlation.csv')
groups=[('ALK','C0'),('ALK','C1'),('PEM','C0'),('PEM','C1')]
for i,(tech,boundary) in enumerate(groups):
    y=3-i;z=corr[(corr.technology==tech)&(corr.boundary_case==boundary)].set_index('sensitivity_id')
    v=[z.loc[h,'p50_cost_ratio_spearman'] for h in ['BASELINE','UNIFORM3750']]
    ax.plot(v,[y,y],color='#BCC3C8',lw=.8,zorder=1)
    ax.scatter(v[0],y,s=15,marker='o',facecolors='white',edgecolors=GREY,linewidths=.8,zorder=3)
    ax.scatter(v[1],y,s=16,marker='s',facecolors=ORANGE,edgecolors='white',linewidths=.3,zorder=4)
ax.set_yticks([3,2,1,0],['ALK C0','ALK C1','PEM C0','PEM C1'])
ax.set_ylim(-.5,3.5);ax.set_xlim(-.7,-.2);ax.set_xticks([-.7,-.5,-.3])
ax.set_xlabel('Spearman ρ',labelpad=4)
ax.spines['left'].set_visible(False);ax.tick_params(axis='y',length=0)

# Shared row geometry links country composition and cost-group concentration without repeated lists.
label('c',2,70)
label('d',106,70)
country=pd.read_csv(DATA/'country_net_delivery.csv')
low=pd.read_csv(DATA/'low_cost_concentration.csv')
axc=ax_mm('c',30,16,67,49)
axd=ax_mm('d',117,16,57,49)
ys=[7,6,4.7,3.7,2.4,1.4,.1,-.9]
row_order=[]
for tech,boundary in groups:
    row_order.extend([(tech,boundary,'BASELINE'),(tech,boundary,'UNIFORM3750')])
row_labels=[]
for j,((tech,boundary,hours),y) in enumerate(zip(row_order,ys)):
    if j%2==0:
        for ax in [axc,axd]:ax.axhspan(y-1.55,y+.55,color='#F4F5F6',zorder=0,lw=0)
    z=country[(country.technology==tech)&(country.boundary_case==boundary)&(country.sensitivity_id==hours)].set_index('country_group')
    left=0.
    for c in ['CHN','USA','DEU','OTHER']:
        value=z.loc[c,'net_share_pct']
        axc.barh(y,value,height=.62,left=left,color=COUNTRY_COLORS[c],edgecolor='white',linewidth=.35,zorder=2)
        left+=value
    assert abs(left-100)<1e-9
    r=low[(low.technology==tech)&(low.boundary_case==boundary)&(low.sensitivity_id==hours)].iloc[0]
    axd.plot([r.below10_facility_pct,r.below10_net_pct],[y,y],c='#9DA8B1',lw=.7,zorder=1)
    axd.scatter(r.below10_facility_pct,y,s=16,color=PURPLE,marker='o',edgecolors='white',linewidths=.3,zorder=3)
    axd.scatter(r.below10_net_pct,y,s=17,color=BLUE,marker='s',edgecolors='white',linewidths=.3,zorder=3)
    row_labels.append('Baseline' if hours=='BASELINE' else '3,750 h')
    if j%2==0:
        yc=(y+ys[j+1])/2
        # One technology/boundary label serves the two clearly aligned hour rows.
        axc.text(-37,yc,f'{tech}\n{boundary}',ha='center',va='center',linespacing=1.2,fontsize=6.5,clip_on=False)
for ax in [axc,axd]:
    ax.set_ylim(-1.65,7.65);ax.set_xlim(0,100);ax.set_xticks([0,25,50,75,100])
    ax.spines['left'].set_visible(False);ax.tick_params(axis='y',length=0)
axc.set_yticks(ys,row_labels);axd.set_yticks(ys,['']*len(ys))
axc.set_xlabel('Share of net delivery (%)',labelpad=4)
axd.set_xlabel('Share below 10 USD kg$^{-1}$ (%)',labelpad=4)
fig.legend(handles=[Patch(fc=COUNTRY_COLORS[k],label=COUNTRY_NAMES[k]) for k in ['CHN','USA','DEU','OTHER']],
           loc='center left',bbox_to_anchor=(16/W,70.5/H),ncol=4,frameon=False,
           handlelength=.8,handletextpad=.35,columnspacing=.65,borderaxespad=0,fontsize=6.5)
fig.legend(handles=[Line2D([],[],ls='',marker='o',mfc=PURPLE,mec='white',mew=.3,ms=3.5,label='Facilities'),
                    Line2D([],[],ls='',marker='s',mfc=BLUE,mec='white',mew=.3,ms=3.5,label='Net delivery')],
           loc='center left',bbox_to_anchor=(117/W,70.5/H),ncol=2,frameon=False,
           handlelength=.8,handletextpad=.4,columnspacing=.8,borderaxespad=0)

fig.canvas.draw()
renderer=fig.canvas.get_renderer()
texts=[t for t in fig.findobj(mpl.text.Text) if t.get_visible() and t.get_text().strip()]
outside=[]
fb=fig.bbox
for t in texts:
    box=t.get_window_extent(renderer)
    if box.x0<fb.x0-.1 or box.y0<fb.y0-.1 or box.x1>fb.x1+.1 or box.y1>fb.y1+.1:
        outside.append({'text':t.get_text(),'bbox':list(box.bounds)})
assert not outside,outside
stem = 'Supplementary_Figure2'
export_figure(fig, OUT, stem, preview_dpi=300)
# Keep the 600 dpi PNG available for document insertion.
pdf=fitz.open(OUT/(stem+'.pdf'))
size=[float(pdf[0].rect.width*25.4/72),float(pdf[0].rect.height*25.4/72)]
raster = None
if (OUT/(stem+'_600dpi.tiff')).exists():
    with Image.open(OUT/(stem+'_600dpi.tiff')) as im:
        raster={'mode':im.mode,'pixels':list(im.size),'dpi':[float(x) for x in im.info['dpi']]}
checks={'status':'PASS','canvas_mm':size,'panel_count':4,'boundary_facets_within_a':2,
        'all_four_technology_boundary_cases_in_all_panels':True,'all_two_hours_assumptions_in_all_panels':True,
        'font_family':FONT_FAMILY,'smallest_text_pt':min(t.get_fontsize() for t in texts),
        'panel_label_pt':8,'no_outside_text':not outside,'tiff':raster,
        'curve_range_includes_all_finite_costs':bool(ecdf.reference_cost_usd2024_kg.between(2,16).all()),
        'b_test':'Descriptive Spearman correlations only, no intervals or significance claims.',
        'd_facility_and_volume_denominators':'Served facility count and total net delivery within each configuration.',
        'source_data_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in DATA.glob('*.csv')},
        'exports':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.iterdir() if p.is_file()}}
(QA/'export_checks.json').write_text(json.dumps(checks,indent=2)+'\n')
print(json.dumps({'status':'PASS','canvas_mm':size,'smallest_text_pt':checks['smallest_text_pt'],'tiff':raster}))
