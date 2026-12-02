"""Render Figure 5 from its archived figure data."""
from pathlib import Path
import sys, os, json, importlib.util, contextlib, io
import numpy as np
import pandas as pd
from scipy.stats import gaussian_kde
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle, Patch
from matplotlib.colors import LogNorm, Normalize, ListedColormap, rgb_to_hsv, hsv_to_rgb
from matplotlib.transforms import Bbox
from PIL import Image
HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
FIGURE_NAME = "figure_5"
from figure_support import figure_paths, configure_font, export_figure
DATA, OUT, QA, DER = figure_paths(PROJECT, FIGURE_NAME)
FONT, FONT_FAMILY = configure_font()
ROOT = HERE
sys.path.insert(0,str(HERE/'vendor'))
from nature_style import panel,apply_style,landed_report,clean_axes,palette_report,export_legend
W=180.; H=158.; MM=1/25.4
ps=panel(180,height_mm=158,body_pt=7);apply_style(ps)
mpl.rcParams.update({'font.family':FONT_FAMILY,'font.sans-serif':[FONT_FAMILY],'font.size':6.5,'axes.labelsize':6.5,'xtick.labelsize':6,'ytick.labelsize':6,'legend.fontsize':6,'axes.linewidth':.6,'xtick.major.width':.5,'ytick.major.width':.5,'xtick.major.size':2,'ytick.major.size':2,'lines.linewidth':.8,'savefig.bbox':None,'svg.fonttype':'none','pdf.fonttype':42,'savefig.facecolor':'white','mathtext.cal':FONT_FAMILY,'mathtext.sf':FONT_FAMILY,'mathtext.tt':FONT_FAMILY,'mathtext.fontset':'custom','mathtext.rm':FONT_FAMILY,'mathtext.it':FONT_FAMILY + ':italic','mathtext.bf':FONT_FAMILY + ':bold'})
INK='#303840'; GREY='#7D848C'; LIGHT='#C4C9CE'; BLUE='#4C78A8'; ORANGE='#C17C63'; PURPLE='#8B7AA8'; ZERO='#E1E5E8'
ALK='ALK';PEM='PEM'
fac=pd.read_csv(DATA/'reference_cost_boundary_comparison.csv')
common=pd.read_csv(DATA/'paired_reference_costs.csv')
coverage=pd.read_csv(DATA/'scale_coverage.csv')
cohorts=pd.read_csv(DATA/'transport_scale_cohorts.csv',dtype={'membership_pattern':str})
trans=pd.read_csv(DATA/'allocation_boundary_comparison.csv')
service=pd.read_csv(DATA/'service_comparison.csv')
mosaic=pd.read_csv(DATA/'scale_country_composition.csv',dtype={'membership_pattern':str})
assert len(fac)==len(cohorts)==len(trans)==1148 and len(common)==676 and len(service)==98
fig=plt.figure(figsize=ps.figsize,dpi=150,facecolor='white')
axes={};owners={};extra={k:[] for k in 'abcdef'};legend_specs=[];map_points=[];map_annotations=[]
def axmm(key,x,y,w,h,owner=None):
 owner = owner or key
 ax=fig.add_axes([x/W,y/H,w/W,h/H],zorder=2 if key in ['b','c'] else 1);axes[key]=ax;owners[key]=owner
 clean_axes(ax,grid_axis=None);ax.tick_params(direction='out',pad=2);return ax
def txt(k,x,y,s,**kwargs):
 t=fig.text(x/W,y/H,s,**kwargs);extra[k].append(t);return t
def label(k,x,y):return txt(k,x,y,k,fontsize=8,fontweight='bold',ha='left',va='baseline')
def legend(k,handles,x,y,ncol=1,fontsize=6):
 lg=fig.legend(handles=handles,loc='center',bbox_to_anchor=(x/W,y/H),ncol=ncol,frameon=False,fontsize=fontsize,handletextpad=.3,columnspacing=.75,handlelength=.9,borderpad=0)
 legend_specs.append((k,handles,ncol,lg));return lg
# e. Absolute reductions: a positive-only half violin, raw rug and unweighted quartiles.
label('e',2,47);ax=axmm('e',9,15,60,28)
values=(common.cost_C0-common.cost_C1).to_numpy();pos=values[values>0]
assert len(pos)==286 and (values==0).sum()==390
kde=gaussian_kde(pos,bw_method='scott');grid=np.linspace(0,8,801)
density=kde(grid)+kde(-grid);height=density/density.max()
ax.fill_between(grid,0,height,color='#D2DFEA',lw=0,zorder=1)
ax.plot(grid,height,c=BLUE,lw=.85,zorder=2)
ax.plot(pos,np.full(len(pos),-.075),'|',c=BLUE,ms=2.7,mew=.35,alpha=.55,zorder=3)
q25,med,q75=np.quantile(pos,[.25,.5,.75])
ax.plot([q25,q75],[.14,.14],c=INK,lw=1.25,zorder=4)
ax.plot(med,.14,'o',ms=3.1,c=INK,mec='white',mew=.35,zorder=5)
ax.text(4.8,.87,'286 lower cost\n390 unchanged',fontsize=6.5,ha='left',va='top',linespacing=1.35)
ax.text(med,.29,'2.25',fontsize=6.3,ha='center',va='bottom')
ax.set(xlim=(0,8),ylim=(-.15,1.1),xticks=[0,2,4,6,8],yticks=[],xlabel=r'Cost reduction (USD$_{2024}$ kg$^{-1}$)')
ax.spines['left'].set_visible(False);ax.xaxis.labelpad=2
pd.DataFrame({'reduction_usd2024_kg':grid,'positive_subgroup_density':density,'display_height':height}).to_csv(DER/'e_positive_density.csv',index=False)
(DER/'e_density_method.json').write_text(json.dumps({'positive_n':286,'zero_n':390,'kde':'Gaussian, Scott factor from positive observations; f(x)+f(-x) on x >= 0','scott_factor':float(kde.factor),'kernel_sd_usd2024_kg':float(np.sqrt(kde.covariance[0,0])),'quartiles':list(np.quantile(pos,[.25,.5,.75])),'weighted':False},indent=2))
# c. All twelve demand coverage observations; colour encodes coverage, not scenario.
label('c',91.5,106);ax=axmm('c',98,87,30,15)
colx=[0,1,2.35,3.35];rows=[];norm=Normalize(0,100);cmap=mpl.colormaps['Blues']
for j,(sc,boundary) in enumerate([(ALK,'C0'),(ALK,'C1'),(PEM,'C0'),(PEM,'C1')]):
 for i,q in enumerate([10,30,100]):
  v=float(coverage.loc[(coverage.scenario==sc)&(coverage.boundary==boundary)&(coverage.q_ref_kt_y==q),'demand_weighted_coverage_pct'].iloc[0]);x=colx[j];y=2-i
  ax.add_patch(Rectangle((x,y),1,1,fc=cmap(norm(v)),ec='white',lw=.8))
  ax.text(x+.5,y+.5,f'{v:.1f}',ha='center',va='center',fontsize=5.8,color='white' if v>65 else INK)
  rows.append({'technology':sc,'boundary':boundary,'reference_scale_kt_y':q,'demand_within_gate_pct':v})
ax.set(xlim=(0,4.35),ylim=(0,3),xticks=np.array(colx)+.5,xticklabels=['C0','C1','C0','C1'],yticks=[2.5,1.5,.5],yticklabels=['10','30','100'])
ax.xaxis.tick_top();ax.tick_params(length=0,pad=1.5);ax.spines[['left','bottom']].set_visible(False)
txt('c',104.9,106.5,'ALK',ha='center',fontsize=6.5);txt('c',121.1,106.5,'PEM',ha='center',fontsize=6.5)
txt('c',91.5,94.5,r'Scale (kt yr$^{-1}$)',rotation=90,ha='center',va='center',fontsize=6)
txt('c',113,83,'Demand within threshold (%)',ha='center',fontsize=6.5)
pd.DataFrame(rows).to_csv(DER/'c_coverage_tiles.csv',index=False)
# a. Largest panel: the unchanged official base geometry and every facility marker.
label('a',2,152.5);mapw=152.;maph=mapw*4360/7016
ax=axmm('a',2,54,mapw,maph);ax.set_zorder(0)
spec=importlib.util.spec_from_file_location('map_georeference',PROJECT/'assets/basemap/map_georeference.py');geo=importlib.util.module_from_spec(spec);spec.loader.exec_module(geo)
geo.draw_basemap(ax,include_continental_boundary=False,land='#F3F4F4',coast='#BEC4C9',boundary='#A3ABB2',graticule='#E8ECEF')
cats=[('common_unchanged','Unchanged (390)',LIGHT,'o','#9DA6AE'),('common_lower_cost','Lower cost (286)',BLUE,'o','#365573'),('new_reference_access','Newly reachable (467)',ORANGE,'^','#8B5747'),('no_reference_access','No candidate (5)','white','X',INK)]
handles=[]
for zi,(key,desc,col,marker,edge) in enumerate(cats,2):
 z=fac[fac.boundary_change.eq(key)];xx,yy=geo.lonlat_to_pixel(z.lon.to_numpy(),z.lat.to_numpy())
 ax.scatter(xx,yy,s=9,marker=marker,c=col,edgecolors=edge,linewidths=.25,zorder=zi);map_points.extend(zip(xx,yy))
 handles.append(Line2D([],[],ls='',marker=marker,mfc=col,mec=edge,mew=.4,ms=3.1,label=desc))
legend('a',[handles[i] for i in [2,1,0,3]],81,153.1,4,6)
lat=-60.;radius=6378137/np.sqrt(1-.00669437999014*np.sin(np.deg2rad(lat))**2);dl=np.rad2deg(3000000/(radius*np.cos(np.deg2rad(lat))))
xx,yy=geo.lonlat_to_pixel(np.linspace(180,180+dl,40),np.full(40,lat));ax.plot(xx,yy,lw=.7,c=INK,zorder=6)
for x,y in [(xx[0],yy[0]),(xx[-1],yy[-1])]:ax.plot([x,x],[y-45,y+45],lw=.5,c=INK,zorder=6)
map_annotations.append(ax.text(np.mean(xx),np.mean(yy)+150,'3,000 km at 60° S',ha='center',va='top',fontsize=6,zorder=6))
xx,yy=geo.lonlat_to_pixel([175,175],[55,70]);ax.annotate('',xy=(xx[1],yy[1]),xytext=(xx[0],yy[0]),arrowprops={'arrowstyle':'-|>','lw':.6,'color':INK,'mutation_scale':6},zorder=6)
map_annotations.append(ax.text(xx[1],yy[1]-100,'N',ha='center',fontsize=6,zorder=6));ax.set_xlim(0,7016);ax.set_ylim(4760,400);ax.axis('off')
# d. Paired facility heatmap. Same rows in both columns; all 98 facilities retained.
label('d',152,152.5);ax=axmm('d',154,15,14,54+152*4360/7016-15)
sv=service[['service_pct_C0','service_pct_C1']].to_numpy(float)
masked=np.ma.masked_where(sv==0,sv)
service_rgb=pd.read_csv(DATA/'service_palette.csv')[['r','g','b']].to_numpy()
assert service_rgb.shape==(256,3)
cm=ListedColormap(service_rgb,name='service_BuPu');cm.set_bad(ZERO);ln=LogNorm(.01,100,clip=True)
linear=np.where(service_rgb<=.04045,service_rgb/12.92,((service_rgb+.055)/1.055)**2.4);luminance=linear@np.array([.2126,.7152,.0722])
assert np.all(np.diff(luminance)<=1e-12)
pd.DataFrame({'position':np.linspace(0,1,256),'r':service_rgb[:,0],'g':service_rgb[:,1],'b':service_rgb[:,2],'relative_luminance':luminance}).to_csv(DER/'d_display_palette.csv',index=False)
mesh=ax.pcolormesh(np.arange(3),np.arange(99),masked,cmap=cm,norm=ln,edgecolors='white',linewidth=.27,rasterized=False,shading='flat')
ax.set(xlim=(0,2),ylim=(98,0),xticks=[.5,1.5],xticklabels=['C0','C1'],yticks=[]);ax.xaxis.tick_top();ax.tick_params(length=0,pad=2);ax.spines[['left','bottom']].set_visible(False)
for top,bot,s in [(0,82,'Both\n82'),(82,94,'C1 only\n12'),(94,98,'C0 only\n4')]:
 ax.plot([2.2,2.38,2.38,2.2],[top+.3,top+.3,bot-.3,bot-.3],c='#9AA2A9',lw=.5,clip_on=False)
 ax.text(3.10,(top+bot)/2,s,ha='center',va='center',fontsize=5.5 if top else 6,linespacing=1.2,clip_on=False)
for y in [82,94]:ax.plot([0,2],[y,y],c='white',lw=1.25,zorder=4)
changed_shared=(service.group_number==1)&(service.delta_net_kg_y.abs()>service.net_change_tolerance_kg_y)
assert int(changed_shared.sum())==9
ax.plot(np.full(9,-.28),service.loc[changed_shared,'row_index']-.5,'o',c=INK,ms=1.8,mec='white',mew=.25,clip_on=False)
service.loc[changed_shared,['row_index','demand_id','delta_net_kg_y','net_change_tolerance_kg_y']].to_csv(DER/'d_changed_shared_rows.csv',index=False)
cax=axmm('d_colorbar',144,7,32,1.9,owner='d');cb=fig.colorbar(mesh,cax=cax,orientation='horizontal',ticks=[.01,.1,1,10,100]);cb.ax.set_xticklabels(['≤0.01','0.1','1','10','100']);cb.ax.tick_params(length=1.5,pad=1,labelsize=5.5);cb.outline.set_linewidth(.4);cb.solids.set_rasterized(False);cb.solids.set_edgecolor('face')
txt('d',160,11.1,'Demand supplied (%)',ha='center',fontsize=6)
zax=axmm('d_zero',141.5,37,3,2,owner='d');zax.add_patch(Rectangle((0,0),1,1,fc=ZERO,ec='white',lw=.25));zax.axis('off');txt('d',145.5,37.9,'0',ha='left',va='center',fontsize=6)
txt('d',142,30.5,'●',ha='center',va='center',fontsize=5.5)
txt('d',148,30.5,'Changed\nin both',ha='center',va='center',fontsize=5.5,linespacing=1.1)
# f. A proportional mosaic: width is scale-cohort count, area is country-cohort count.
label('f',74,47);ax=axmm('f',83,15,55,28)
country_order=['CHN','USA','RUS','IRN','IND','CAN','Other'];country_colors={'CHN':BLUE,'USA':ORANGE,'RUS':PURPLE,'IRN':'#9DBBD0','IND':'#C1A0AC','CAN':'#D4B46A','Other':'#D5D5D2'}
for r in mosaic.itertuples():
 if r.country_count==0:continue
 ax.add_patch(Rectangle((r.x_left,r.y_bottom),r.x_right-r.x_left,r.y_top-r.y_bottom,fc=country_colors[r.country],ec='white',lw=.35))
 physical_w=(r.x_right-r.x_left)*55;physical_h=(r.y_top-r.y_bottom)*28
 if physical_w>=7.6 and physical_h>=5:
  name=r.country if r.country!='Other' else 'Other';color='white' if r.country in ['CHN'] else INK
  ax.text((r.x_left+r.x_right)/2,(r.y_bottom+r.y_top)/2,f'{name}\n{r.country_count}',ha='center',va='center',fontsize=6,color=color,linespacing=1.05)
 elif physical_w>=15 and physical_h>=2.5 and r.country in ['RUS','IRN']:
  color=INK
  ax.text((r.x_left+r.x_right)/2,(r.y_bottom+r.y_top)/2,f'{r.country} {r.country_count}',ha='center',va='center',fontsize=5.8,color=color)
centers=[];cohort_counts=[];cohort_labels=['All\nscales','30 + 100','100\nonly','None']
for k in ['111','011','001','000']:
 z=mosaic[mosaic.membership_pattern==k].iloc[0];centers.append((z.x_left+z.x_right)/2);cohort_counts.append(int(z.cohort_count));ax.text(centers[-1],1.04,str(int(z.cohort_count)),ha='center',va='bottom',fontsize=6.5)
ax.set(xlim=(0,1),ylim=(0,1),xticks=centers,xticklabels=cohort_labels,yticks=[0,.5,1],yticklabels=['0','50','100'],ylabel='Country share (%)');ax.tick_params(length=0,pad=2);ax.yaxis.labelpad=1;ax.spines[['left','bottom']].set_visible(False)
legend('f',[Patch(fc=country_colors[k],label=k) for k in country_order],110.5,3.1,7,5.8)
# b. Signed gross components and the net balance of allocated delivery.
label('b',32,94);ax=axmm('b',38,74,24,17)
masks=[~trans.served_C0&trans.served_C1,trans.served_C0&trans.served_C1,trans.served_C0&~trans.served_C1]
vals=[float(trans.loc[m,'delta_net_kg_y'].sum()/1e6) for m in masks];total=float(trans.delta_net_kg_y.sum()/1e6);steps=np.r_[0,np.cumsum(vals)];ns=[int(m.sum()) for m in masks];cols=[ORANGE,BLUE,PURPLE,'#3F4A56']
assert ns==[12,82,4] and abs(sum(vals)-total)<1e-9
for i,v in enumerate(vals+[total]):
 start,end=(steps[i],steps[i+1]) if i<3 else (0,total)
 ax.bar(i,abs(end-start),bottom=min(start,end),width=.62,color=cols[i],lw=0,zorder=3)
 ax.text(i,max(start,end)+.17,f'{v:+.2f}',ha='center',va='bottom',fontsize=5.6,color=INK)
 if i<2:ax.plot([i+.31,i+1-.31],[end,end],c='#A0A6AC',lw=.6,zorder=2)
ax.axhline(0,c=INK,lw=.6);ax.set(xlim=(-.58,3.58),ylim=(0,9.3),yticks=[0,3,6,9],xticks=range(4),xticklabels=['C1\nonly','Both','C0\nonly','Net'],ylabel=r'$\Delta$ delivery (kt yr$^{-1}$)');ax.tick_params(axis='x',length=0,pad=2,labelsize=6);ax.yaxis.labelpad=1;ax.yaxis.label.set_size(5.7);ax.tick_params(labelsize=5.7)
pd.DataFrame({'component':['newly_supplied','supplied_both','no_longer_supplied','net'],'change_kt_y':vals+[total],'start':list(steps[:3])+[0.],'end':list(steps[1:])+[total]}).to_csv(DER/'b_waterfall.csv',index=False)
# Physical-size and overlap checks.
fig.canvas.draw();renderer=fig.canvas.get_renderer();texts=[]
for t in fig.findobj(mpl.text.Text):
 if not t.get_visible() or not t.get_text():continue
 bb=t.get_window_extent(renderer);texts.append({'text':t.get_text(),'fontsize_pt':t.get_fontsize(),'bbox_mm':[float(v)*25.4/fig.dpi for v in bb.extents]})
outside=[t for t in texts if min(t['bbox_mm'][:2])<-.1 or t['bbox_mm'][2]>W+.1 or t['bbox_mm'][3]>H+.1]
xy=axes['a'].transData.transform(np.array(map_points));margin_px=(np.sqrt(9)/2+.3)/72*fig.dpi;occ=[]
objects=[(k,a) for k,a in axes.items() if k!='a']+[(t.get_text(),t) for t in map_annotations]+[(f'legend_{k}',lg) for k,_,_,lg in legend_specs]+[(f'text_{k}_{i}',t) for k,ts in extra.items() for i,t in enumerate(ts)]
for key,obj in objects:
 bb=obj.get_tightbbox(renderer) if hasattr(obj,'get_tightbbox') else obj.get_window_extent(renderer)
 if bb is None:continue
 n=int(((xy[:,0]>=bb.x0-margin_px)&(xy[:,0]<=bb.x1+margin_px)&(xy[:,1]>=bb.y0-margin_px)&(xy[:,1]<=bb.y1+margin_px)).sum());occ.append({'object':key,'facility_markers_overlapped':n})
buf=io.StringIO()
with contextlib.redirect_stdout(buf):landed,nviol=landed_report(fig,ps);pal=palette_report(list(country_colors.values()),name='Mosaic countries; labels provide redundant identification')
(QA/'craft_style_report.txt').write_text(buf.getvalue())
qa={'width_mm':W,'height_mm':H,'caption_reserve_mm':30,'total_height_mm':H+30,'font':FONT_FAMILY,'min_font_pt':min(t['fontsize_pt'] for t in texts),'text_outside_canvas':outside,'texts':texts,'map_occlusion':occ,'map_mm':[mapw,maph],'map_bottom_mm':54,'service_bottom_mm':15,'service_palette':{'base':'ColorBrewer BuPu','palette_file':'data/figures/figure_5/service_palette.csv','shared_with':'Figure4d/e/f','luminance_nonincreasing':bool(np.all(np.diff(luminance)<=1e-12)),'normalization':'LogNorm','vmin_pct':.01,'vmax_pct':100,'clip_positive_below_vmin':True,'zero_separate':True,'positive_below_vmin_cells':int(((sv>0)&(sv<.01)).sum())},'inset_panels':['b','c'],'axes_bounds_mm':{k:[float(a.get_position().x0*W),float(a.get_position().y0*H),float(a.get_position().width*W),float(a.get_position().height*H)] for k,a in axes.items()},'panel_areas_mm2':{k:float(a.get_position().width*W*a.get_position().height*H) for k,a in axes.items() if k in 'abcdef'},'landed_violations':nviol,'full_coverage_rows':len(coverage),'cohort_counts':cohort_counts,'paired_service_n':98,'map_facility_n':len(map_points),'net_change_kt_y':total}
(QA/'layout_checks.json').write_text(json.dumps(qa,ensure_ascii=False,indent=2))
export_figure(fig, OUT, 'Figure5', preview_dpi=300)
plt.close(fig)
print(json.dumps({'outside':outside,'occlusion':occ,'net_change':total,'landed_violations':nviol},ensure_ascii=False))
