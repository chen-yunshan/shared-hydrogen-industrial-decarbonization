"""Render Figure 3 from its archived figure data."""
from pathlib import Path
import json, hashlib, os
import numpy as np
import pandas as pd
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.colors import Normalize, ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle, PathPatch
from matplotlib.path import Path as MplPath
from matplotlib.ticker import FixedLocator, FixedFormatter, NullLocator
from PIL import Image
from palette_transform import soften, cost_colormap

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
FIGURE_NAME = "figure_3"
from figure_support import figure_paths, configure_font, export_figure
DATA, OUT, QA, DER = figure_paths(PROJECT, FIGURE_NAME)
FONT, FONT_FAMILY = configure_font()
ROOT = HERE
W,H=180.,170.; MM=1/25.4
INK='#222222'; GREY='#727272'; LIGHT='#D3CCDFFF'
PURPLE=soften('#5B3F95', .88); LILAC=soften('#9985BF', .88); BLUE=soften('#0072B2', .88); GOLD=soften('#E69F00', .82)
COST=cost_colormap()
NORM=Normalize(2,12)
mpl.rcParams.update({'font.family':FONT_FAMILY,'font.size':6.5,'axes.labelsize':6.5,
    'xtick.labelsize':6,'ytick.labelsize':6,'legend.fontsize':6,'axes.linewidth':.6,
    'xtick.major.width':.5,'ytick.major.width':.5,'xtick.major.size':2,'ytick.major.size':2,
    'lines.linewidth':.8,'axes.spines.top':False,'axes.spines.right':False,
    'axes.grid':False,'text.color':INK,'axes.labelcolor':INK,'xtick.color':INK,'ytick.color':INK,
    'svg.fonttype':'none','pdf.fonttype':42,'ps.fonttype':42,'savefig.facecolor':'white',
    'mathtext.fontset':'custom','mathtext.rm':FONT_FAMILY,'mathtext.it':FONT_FAMILY + ':italic','mathtext.bf':FONT_FAMILY + ':bold'})
d=pd.read_csv(DATA/'connected_facilities.csv')
countries=pd.read_csv(DATA/'country_summary.csv')
response=pd.read_csv(DATA/'threshold_response.csv')
supply=pd.read_csv(DATA/'candidate_supply_projects.csv')
edges=pd.read_csv(DATA/'candidate_connections.csv')
edges=edges[edges.scenario_id.eq('ALK')].copy()
assert len(d)==482 and len(supply)==38 and len(edges)==5162
assert not edges.duplicated(['supply_id','demand_id']).any()
GATE=float(d.threshold_usd2024_kg.iloc[0])
order=countries.group.tolist()
country_rows=[]
for code in order+['Other']:
    z=d[d.country_iso3.eq(code)] if code!='Other' else d[~d.country_iso3.isin(order)]
    country_rows.append({'country':code,'n':len(z),'ratio_ge1':int(z.potential_supply_to_demand_ratio.ge(1).sum()),
        'ratio_below1':int(z.potential_supply_to_demand_ratio.lt(1).sum()),
        'country_count':int(z.country_iso3.nunique()),
        'ratio_p25':z.potential_supply_to_demand_ratio.quantile(.25),
        'ratio_median':z.potential_supply_to_demand_ratio.median(),
        'ratio_p75':z.potential_supply_to_demand_ratio.quantile(.75)})
country=pd.DataFrame(country_rows)
assert country.n.sum()==482 and country.ratio_ge1.sum()==174
pd.testing.assert_frame_equal(country, pd.read_csv(DATA/'country_supply_comparison.csv'), check_dtype=False, rtol=1e-12, atol=1e-12)
sort_d=d.copy();sort_d['block']=sort_d.country_iso3.map({c:i for i,c in enumerate(order)}).fillna(6)
sort_d=sort_d.sort_values(['block','country_iso3','reference_cost_usd2024_kg','demand_id']).reset_index(drop=True)
sort_s=supply.copy();sort_s['block']=~sort_s.country_iso3.eq('CHN')
sort_s=sort_s.sort_values(['block','reachable_demand_count','supply_id'],ascending=[True,False,True]).reset_index(drop=True)
mat=np.zeros((len(sort_s),len(sort_d)),dtype=np.uint8)
di={v:i for i,v in enumerate(sort_d.demand_id)};si={v:i for i,v in enumerate(sort_s.supply_id)}
for r in edges.itertuples():mat[si[r.supply_id],di[r.demand_id]]=1
assert mat.sum()==5162
assert np.array_equal(mat, pd.read_csv(DATA/'connection_matrix.csv', index_col=0).to_numpy())
pd.testing.assert_frame_equal(sort_d[['demand_id','country_iso3','reference_cost_usd2024_kg','block']], pd.read_csv(DATA/'facility_order.csv', index_col=0), check_names=False, check_dtype=False, rtol=1e-12, atol=1e-12)
pd.testing.assert_frame_equal(sort_s[['supply_id','country_iso3','model_available_kt_y','reachable_demand_count']], pd.read_csv(DATA/'project_order.csv', index_col=0), check_names=False, check_dtype=False, rtol=1e-12, atol=1e-12)
fig=plt.figure(figsize=(W*MM,H*MM),dpi=150,facecolor='white'); axes={}
def axmm(name,x,y,w,h):
    a=fig.add_axes([x/W,y/H,w/W,h/H]);axes[name]=a;a.tick_params(direction='out',pad=2);return a
def label(s,x,y):fig.text(x/W,y/H,s,fontsize=8,fontweight='bold',ha='left',va='baseline')
def logticks(a,axis,vals,labels):
    o=a.xaxis if axis=='x' else a.yaxis;o.set_major_locator(FixedLocator(vals));o.set_major_formatter(FixedFormatter(labels));o.set_minor_locator(NullLocator())
def scatter(a,x,y,size):
    for yes,m in [(False,'o'),(True,'^')]:
        z=d[d.potential_supply_to_demand_ratio.ge(1).eq(yes)]
        a.scatter(z[x],z[y],c=z.reference_cost_usd2024_kg,cmap=COST,norm=NORM,s=size,
          marker=m,edgecolor='#454545',linewidth=.25,alpha=.85,zorder=3)

label('a',2,166)
a=axmm('a',16,105,106,57)
a.set_yscale('log');a.axhspan(1,3000,color='#F7F6FA',zorder=0)
a.axhline(1,c=GREY,lw=.6,ls=(0,(3,2)));a.axvline(GATE,c=GREY,lw=.5,ls=(0,(2,2)))
scatter(a,'reference_cost_usd2024_kg','potential_supply_to_demand_ratio',11)
a.set(xlim=(2.5,7.85),ylim=(7e-6,3000),xticks=[3,4,5,6,7],
    xlabel='Minimum reference delivery cost (2024 US$/kg)',ylabel='Potential supply / demand')
logticks(a,'y',[1e-5,1e-3,.1,1,10,1000],[r'$10^{-5}$',r'$10^{-3}$',r'$10^{-1}$','1',r'$10^{1}$',r'$10^{3}$'])
associations=pd.read_csv(DATA/'rank_correlations.csv')
rho=float(associations.loc[associations.scenario_id.eq('ALK') & associations.threshold_label.eq('p50') & associations.x.eq('reference_cost_usd2024_kg') & associations.y.eq('potential_supply_to_demand_ratio'),'spearman_rho'].item())
rho_label=f'{rho:.3f}'.replace('-', '−')
fig.text(16/W,164.5/H,f'482 facilities; rank correlation = {rho_label}',va='center',fontsize=6.5)
a.text(.98,.975,'P50 = 7.57',transform=a.transAxes,ha='right',va='top',fontsize=6)

label('b',129,166)
b=axmm('b',144,116,31,46)
b.set_yscale('log');scatter(b,'reachable_supply_count','potential_supply_kt_y',7.2)
b.set(xlim=(0,20),ylim=(.0005,120),xticks=[1,10,19],xlabel='Candidate supply projects',ylabel='Potential supply (kt/yr)')
logticks(b,'y',[.001,.1,10,100],['0.001','0.1','10','100'])
b.xaxis.label.set_size(5.8)

# Aligned country comparisons, using the same seven rows and clearly distinct x-units.
label('c',2,96)
c=axmm('c_composition',31,62,37,29)
for i,r in enumerate(country.itertuples()):
    share=100*r.ratio_ge1/r.n
    c.barh(i,share,color=GOLD,height=.66,lw=0)
    c.barh(i,100-share,left=share,color=LIGHT,height=.66,lw=0)
    c.text(max(share/2,5),i,str(r.ratio_ge1),ha='center',va='center',fontsize=6)
c.set(ylim=(6.6,-.6),xlim=(0,100),xticks=[0,50,100],
    yticks=range(7),yticklabels=[f'{r.country} ({r.n})' for r in country.itertuples()],xlabel='Share of facilities (%)')
c.tick_params(axis='y',length=0,labelsize=6);c.spines['left'].set_visible(False)
c.xaxis.label.set_size(6)
fig.legend(handles=[Patch(facecolor=GOLD,label='Ratio ≥ 1'),Patch(facecolor=LIGHT,label='Ratio < 1')],
    loc='center',bbox_to_anchor=(49.5/W,51.7/H),ncol=2,frameon=False,fontsize=5.5,
    handlelength=.9,handletextpad=.3,columnspacing=.7)
cr=axmm('c_ratio',85,62,37,29);cr.set_xscale('log')
for i,r in enumerate(country.itertuples()):
    cr.fill_betweenx([i-.11,i+.11],r.ratio_p25,r.ratio_p75,color=LILAC,linewidth=0)
    cr.plot(r.ratio_median,i,'o',c=PURPLE,ms=2.7,mew=0)
cr.axvline(1,c=GREY,lw=.5,ls=(0,(2,2)))
cr.set(ylim=(6.6,-.6),xlim=(2e-5,7),yticks=[],xlabel='Potential supply / demand')
cr.spines['left'].set_visible(False);cr.xaxis.label.set_size(6)
logticks(cr,'x',[.0001,.01,1],[r'$10^{-4}$',r'$10^{-2}$','1'])

label('d',129,96)
dd=axmm('d',144,62,31,29)
for scenario,ls,m in [('ALK','-','o'),('PEM','--','s')]:
    z=response[response.scenario_id.eq(scenario)].sort_values('threshold_usd2024_kg')
    for field,col in [('connected_facility_count',PURPLE),('potential_ratio_ge_one_count',GOLD)]:
        dd.plot(z.threshold_usd2024_kg,z[field],c=col,lw=.8,ls=ls,marker=m,ms=2.3,
            mfc=col if ls=='-' else 'white',mew=.5)
dd.axvline(GATE,c=GREY,lw=.5,ls=(0,(2,2)))
dd.set(xlim=(3.9,9.85),ylim=(0,1200),xticks=[4,6,8,10],yticks=[0,600,1200],
      xlabel='Cost threshold (2024 US$/kg)',ylabel='Demand facilities')
dd.xaxis.label.set_size(5.8)
dd.legend(handles=[Line2D([],[],c=GREY,marker='o',ms=2.3,lw=.8,label='ALK'),
    Line2D([],[],c=GREY,marker='s',ms=2.3,lw=.8,ls='--',mfc='white',label='PEM')],
    loc='upper left',fontsize=5.5,frameon=False,handlelength=1.1,handletextpad=.3,labelspacing=.15,borderpad=.1)
fig.legend(handles=[Line2D([],[],c=PURPLE,lw=1,label='Any candidate'),Line2D([],[],c=GOLD,lw=1,label='Ratio ≥ 1')],
    loc='center',bbox_to_anchor=(154/W,51.7/H),ncol=2,frameon=False,fontsize=5.5,handlelength=.8,handletextpad=.25,columnspacing=.6)

# Complete shared-source matrix then source-level capacity.
label('e',2,47)
e=axmm('e',16,22,106,20)
# Exact vector cell geometry; merge adjacent active cells within each row.
# The background plus purple runs preserves every original 0/1 cell.
e.add_patch(Rectangle((-.5,-.5),482,38,facecolor='#F5F3F8',
    edgecolor='none',linewidth=0,antialiased=False,zorder=0))
matrix_cells=[]
for row,values in enumerate(mat):
    transitions=np.diff(np.r_[0,values.astype(int),0])
    for start,stop in zip(np.flatnonzero(transitions==1),np.flatnonzero(transitions==-1)):
        matrix_cells.append([(start-.5,row-.5),(stop-.5,row-.5),
                             (stop-.5,row+.5),(start-.5,row+.5)])
# One compound fill avoids viewer antialias seams at shared rectangle edges.
e.add_patch(PathPatch(MplPath.make_compound_path_from_polys(np.asarray(matrix_cells)),
    facecolor=PURPLE,edgecolor='none',linewidth=0,antialiased=False,zorder=0))
e.set_xlim(-.5,481.5);e.set_ylim(37.5,-.5)
e.set(yticks=[0,9,19,29,37],yticklabels=['1','10','20','30','38'],ylabel='Supply project index')
blocks=[]
for k in range(7):
    idx=np.where(sort_d.block.to_numpy()==k)[0]
    if not len(idx):continue
    lo,hi=idx[0]-.5,idx[-1]+.5
    e.axvline(hi,c='white',lw=.5)
    blocks.append((lo,hi,order[k] if k<6 else 'Other'))
e.set_xticks([(lo+hi)/2 for lo,hi,n in blocks]);e.set_xticklabels([n for lo,hi,n in blocks],rotation=90,fontsize=5.5)
e.tick_params(axis='x',length=0,pad=2)
e.set_xlabel('482 demand facilities, grouped by country',fontsize=6)
e.axhline(21.5,c=INK,lw=.5)
e.text(.99,1.025,'5,162 candidate connections',transform=e.transAxes,ha='right',va='bottom',fontsize=6)
e.text(-.015,1.025,'China: rows 1–22',transform=e.transAxes,ha='left',va='bottom',fontsize=5.5)

label('f',129,47)
f=axmm('f',144,16,31,27);f.set_xscale('log');f.set_yscale('log')
for yes,col in [(False,GREY),(True,BLUE)]:
    z=supply[supply.country_iso3.eq('CHN').eq(yes)]
    f.scatter(z.reachable_demand_count,z.model_available_kt_y,s=14,facecolor=col,
        marker='o' if yes else 's',edgecolor='white',lw=.3)
f.set(xlim=(.7,600),ylim=(.00045,80),xlabel='Candidate demand facilities',ylabel='Supply capacity (kt/yr)')
f.xaxis.label.set_size(5.5)
logticks(f,'x',[1,10,100],['1','10','100']);logticks(f,'y',[.001,.1,10],['0.001','0.1','10'])
f.text(.04,.96,'32/38 shared',transform=f.transAxes,ha='left',va='top',fontsize=6)
fig.legend(handles=[Line2D([],[],ls='',marker='o',mfc=BLUE,mew=0,ms=3,label='China'),
    Line2D([],[],ls='',marker='s',mfc=GREY,mew=0,ms=3,label='Elsewhere')],loc='center',
    bbox_to_anchor=(156/W,46.8/H),ncol=2,fontsize=5.5,frameon=False,handletextpad=.25,columnspacing=.6)

# One shared continuous cost key; shape is defined directly below it.
cbax=axmm('cost_colourbar',26,4.7,52,1.8)
cb=fig.colorbar(mpl.cm.ScalarMappable(norm=NORM,cmap=COST),cax=cbax,orientation='horizontal',ticks=[2,4,6,8,10,12])
cb.outline.set_linewidth(.5);cb.solids.set_rasterized(False)
# Cover vector cell antialias seams with each cell's own face colour.
cb.solids.set_edgecolor('face')
cb.ax.tick_params(labelsize=5.5,pad=1,length=1)
fig.text(81/W,5.1/H,'Reference cost (2024 US$/kg)',ha='left',va='center',fontsize=5.5)
fig.legend(handles=[Line2D([],[],ls='',marker='o',mfc=GREY,mec=INK,mew=.25,ms=3,label='Ratio < 1'),
    Line2D([],[],ls='',marker='^',mfc=GREY,mec=INK,mew=.25,ms=3,label='Ratio ≥ 1')],
    loc='center',bbox_to_anchor=(145/W,5/H),ncol=2,fontsize=5.5,frameon=False,handletextpad=.25,columnspacing=.6)

fig.canvas.draw();renderer=fig.canvas.get_renderer();texts=[]
for t in fig.findobj(mpl.text.Text):
    if t.get_visible() and t.get_text():
        texts.append({'text':t.get_text(),'font_pt':t.get_fontsize(),
          'bbox_mm':(np.array(t.get_window_extent(renderer).extents)*25.4/fig.dpi).tolist()})
qa={'size_mm':[W,H],'min_font_pt':min(t['font_pt'] for t in texts),'max_body_font_pt':max(t['font_pt'] for t in texts if t['text'] not in list('abcdef')),
    'panel_labels':list('abcdef'),'titles':False,'font':FONT_FAMILY,'texts':texts,
    'axes_tight_bbox_mm':{n:(np.array(a.get_tightbbox(renderer).extents)*25.4/fig.dpi).tolist() for n,a in axes.items()},
    'data_counts':{'facilities':len(d),'projects':len(supply),'connections':int(mat.sum()),'ratio_ge1':174},
    'matrix_sort':'columns: six leading countries then other ISO3, cost and stable identifier; rows: China then other countries, descending candidate count and stable identifier',
    'statistics':'Descriptive quantiles and Spearman rank correlations.'}
(QA/'layout_checks.json').write_text(json.dumps(qa,ensure_ascii=False,indent=2))
export_figure(fig, OUT, 'Figure3', preview_dpi=300)
plt.close(fig)
print('Figure3 exported',OUT)
