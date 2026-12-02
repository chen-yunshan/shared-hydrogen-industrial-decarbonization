"""Render Figure 4 from its archived figure data."""
from pathlib import Path
import os, json, hashlib, importlib.util, sys, io, contextlib
import numpy as np
import pandas as pd
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.colors import LogNorm, ListedColormap, rgb_to_hsv, hsv_to_rgb, to_rgb
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import FixedLocator, FixedFormatter, NullLocator
from PIL import Image

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
FIGURE_NAME = "figure_4"
from figure_support import figure_paths, configure_font, export_figure
DATA, OUT, QA, DER = figure_paths(PROJECT, FIGURE_NAME)
FONT, FONT_FAMILY = configure_font()
ROOT = HERE
for directory in [OUT,QA]: directory.mkdir(exist_ok=True)
W,H=180.,180.; MM=1/25.4
sys.path.insert(0,str(HERE/'vendor'))
from nature_style import panel, apply_style, landed_report, palette_report, export_legend, set_outdir
STYLE=panel(placed_mm=W,aspect=H/W,body_pt=6.5,draw_scale=1)
apply_style(STYLE)
# Fixed physical canvas overrides the vendor tight-bbox export default.
mpl.rcParams['savefig.bbox']=None
INK='#202020'; GREY='#727272'; LIGHT='#D5DADE'; UNEDGE='#BFC7CE'; SEREDGE='#363636'
FAC='#5B3F95'; NET='#0072B2'
def muted_accent(colour, saturation):
    hsv=rgb_to_hsv(to_rgb(colour)); hsv[1]*=saturation
    return tuple(hsv_to_rgb(hsv))
FAC, NET = [muted_accent(colour, .88) for colour in [FAC, NET]]
service_palette=pd.read_csv(PROJECT/'assets/palettes/service_palette.csv')
assert len(service_palette)==256
SERVICE_FLOOR=.01
CMAP=ListedColormap(service_palette[['r','g','b']].to_numpy(),name='BuPu_service'); NORM=LogNorm(SERVICE_FLOOR,100,clip=True)
ORDER=['refining','ammonia','methanol','dri']
NAMES={'refining':'Refining','ammonia':'Ammonia','methanol':'Methanol','dri':'DRI'}
SECTOR={'refining':'#4E79A7','ammonia':'#E3A141','methanol':'#B67CAB','dri':'#8C8D91'}
SECTOR['ammonia']=muted_accent(SECTOR['ammonia'], .92)
mpl.rcParams.update({'font.family':FONT_FAMILY,'font.size':6.5,'axes.labelsize':6.5,
 'xtick.labelsize':6,'ytick.labelsize':6,'legend.fontsize':6.2,'axes.linewidth':.6,
 'xtick.major.width':.5,'ytick.major.width':.5,'xtick.major.size':2,'ytick.major.size':2,
 'lines.linewidth':.8,'axes.spines.top':False,'axes.spines.right':False,
 'axes.grid':False,'text.color':INK,'axes.labelcolor':INK,'xtick.color':INK,'ytick.color':INK,
 'mathtext.cal':FONT_FAMILY,'mathtext.rm':FONT_FAMILY,'mathtext.it':FONT_FAMILY + ':italic','mathtext.bf':FONT_FAMILY + ':bold','svg.fonttype':'none','pdf.fonttype':42,'ps.fonttype':42,'savefig.facecolor':'white'})
d=pd.read_csv(DATA/'all_facilities.csv')
s=pd.read_csv(DATA/'allocated_cost_cdf.csv')
c=pd.read_csv(DATA/'reference_cost_and_service.csv')
p=pd.read_csv(DATA/'potential_supply_and_service.csv')
low=d[d.below10_actual_cost].copy()
countries=pd.read_csv(DATA/'low_cost_countries.csv')
sectors=pd.read_csv(DATA/'low_cost_sectors.csv').set_index('sector').loc[ORDER]
assert len(d)==1148 and d.demand_id.is_unique and len(s)==94 and len(c)==1143 and len(p)==482 and len(low)==32
assert len(countries)==12 and countries.facilities.sum()==32
assert sectors.facilities.sum()==32 and np.isclose(sectors.net_kg_y.sum(),low.actual_net_kg_y.sum())
assert np.isclose(sectors.facility_share_pct.sum(),100) and np.isclose(sectors.net_delivery_share_pct.sum(),100)
fig=plt.figure(figsize=(W*MM,H*MM),dpi=150,facecolor='white')
axes={}; map_scatter=[]; map_annotations=[]; swarm_records=[]
def ax_mm(name,x,y,w,h):
    ax=fig.add_axes([x/W,y/H,w/W,h/H]); axes[name]=ax
    ax.tick_params(direction='out',pad=2)
    return ax
def label(letter,x,y): fig.text(x/W,y/H,letter,fontsize=8,fontweight='bold',ha='left',va='baseline')
def ticks(ax,axis,values,labels):
    obj=ax.xaxis if axis=='x' else ax.yaxis
    obj.set_major_locator(FixedLocator(values));obj.set_major_formatter(FixedFormatter(labels));obj.set_minor_locator(NullLocator())
def points(ax,frame,xcol,ycol,area=9,marker='o',clip_on=True):
    z=frame.sort_values('service_pct')
    return ax.scatter(z[xcol],z[ycol],s=area,c=z.service_pct,cmap=CMAP,norm=NORM,
        edgecolors=SEREDGE,linewidths=.3,zorder=3,marker=marker,clip_on=clip_on)

# a. The full cost distribution establishes the two different weightings.
label('a',2,176)
ax=ax_mm('a',15,143,68,29)
cost=np.r_[2.7,s.average_delivery_usd2024_kg.to_numpy()]
fac=np.r_[0,s.cumulative_facility_pct.to_numpy()]; net=np.r_[0,s.cumulative_net_delivery_pct.to_numpy()]
ax.step(cost,fac,where='post',color=FAC,lw=1,label='Facilities')
ax.step(cost,net,where='post',color=NET,lw=1,ls=(0,(3,1.5)),label='Net delivery')
ax.set_xscale('log');ax.set(xlim=(2.7,23000),ylim=(0,105),xlabel=r'Allocated delivery cost (2024 US\$ kg$^{-1}$)',ylabel='Cumulative share (%)',yticks=[0,25,50,75,100])
ticks(ax,'x',[3,10,100,1000,10000],['3','10','100','1,000','10,000'])
ax.axvline(10,c=GREY,lw=.6,ls=(0,(2,2)),zorder=0)
fa=100*len(low)/len(s);ne=100*low.actual_net_kg_y.sum()/s.actual_net_kg_y.sum()
ax.scatter([10,10],[fa,ne],s=12,marker='o',facecolors='white',edgecolors=INK,linewidths=.5,zorder=5)
ax.text(13,fa-8,f'{fa:.1f}%',ha='left',fontsize=6,color=FAC)
ax.annotate(f'{ne:.1f}%',xy=(10,ne),xytext=(3.4,79),ha='left',va='center',fontsize=6,color=NET,
    arrowprops=dict(arrowstyle='-',linewidth=.5,color=NET,shrinkA=1,shrinkB=3))
ax.legend(loc='lower right',frameon=False,fontsize=6.2,handlelength=2.1,handletextpad=.5,labelspacing=.5,borderpad=.2)

# b. Two equal-sized doughnuts share sector order and colour; they do not share a denominator.
label('b',92,176)
donut_positions=[(94,143,37,32),(139,143,37,32)]
for j,(col,center,line2) in enumerate([('facility_share_pct','32','facilities'),('net_delivery_share_pct','132.0',r'kt yr$^{-1}$')]):
    ax=ax_mm('b_'+str(j),*donut_positions[j])
    values=sectors[col].to_numpy()
    wedges,_=ax.pie(values,colors=[SECTOR[k] for k in ORDER],startangle=90,counterclock=False,
        radius=1,wedgeprops={'width':.36,'edgecolor':'white','linewidth':.7},normalize=True)
    ax.text(0,.09,center,ha='center',va='center',fontsize=7,fontweight='bold')
    ax.text(0,-.20,line2,ha='center',va='center',fontsize=6.1)
    for wedge,value in zip(wedges,values):
        angle=np.deg2rad((wedge.theta1+wedge.theta2)/2)
        if value>=8:
            ax.text(.82*np.cos(angle),.82*np.sin(angle),f'{value:.1f}%',ha='center',va='center',fontsize=5.6,
                    color='#000000' if wedge is wedges[0] else INK)
        else:
            x,y=np.cos(angle),np.sin(angle)
            # Small sectors use short exterior leaders rather than compressed ring labels.
            tx=-1.19 if x<0 else 1.19
            ty=y*1.10
            ax.annotate(f'{value:.1f}%',xy=(x*.98,y*.98),xytext=(tx,ty),fontsize=5.6,
                ha='right' if x<0 else 'left',va='center',
                arrowprops={'arrowstyle':'-','lw':.5,'color':GREY,'shrinkA':1,'shrinkB':0})
    ax.set_xlim(-1.25,1.25);ax.set_ylim(-1.25,1.25);ax.set_aspect('equal')
    ax.text(0,1.37,'Facilities' if j==0 else 'Net delivery',ha='center',va='center',fontsize=6.5)
fig.legend(handles=[Patch(facecolor=SECTOR[k],edgecolor='none',label=NAMES[k]) for k in ORDER],
    loc='center',bbox_to_anchor=(136/W,138/H),ncol=2,frameon=False,fontsize=6.2,
    handlelength=.9,handleheight=.8,handletextpad=.5,columnspacing=1.6,labelspacing=.7)

# c. Deterministic beeswarm in screen units. Only the categorical coordinate is displaced.
label('c',2,133)
ax=ax_mm('c',25,103,34,27)
ax.set_xscale('log');ax.set(xlim=(SERVICE_FLOOR,150),ylim=(3.7,-.85),yticks=range(4),
    yticklabels=[f'{NAMES[k]} ({int(s.sector.eq(k).sum())})' for k in ORDER],xlabel='Demand supplied (%)')
ticks(ax,'x',[.01,.1,1,10,100],['0.01','0.1','1','10','100']);ax.tick_params(axis='y',length=0,pad=4);ax.spines['left'].set_visible(False)
fig.text(25/W,132.2/H,'Triangles <0.01%',fontsize=5.7,ha='left',va='baseline',color=GREY)
fig.canvas.draw()
for i,sector in enumerate(ORDER):
    z=s[s.sector.eq(sector)].sort_values(['service_pct','demand_id'])
    true_values=z.service_pct.to_numpy()
    xvalues=np.maximum(true_values,SERVICE_FLOOR); center_px=ax.transData.transform([1,i])[1]
    xpx=ax.transData.transform(np.column_stack([xvalues,np.full(len(z),i)]))[:,0]
    marker_diameter=2.5*fig.dpi/72
    positions=[]
    for xp in xpx:
        candidates=[0.]
        for oldx,oldy in positions:
            dx=abs(xp-oldx)
            if dx<marker_diameter:
                dy=np.sqrt(marker_diameter**2-dx**2)
                candidates.extend([oldy+dy,oldy-dy])
        candidates=sorted(candidates,key=lambda v:(abs(v),v))
        chosen=next(v for v in candidates if all((xp-xx)**2+(v-yy)**2>=marker_diameter**2-1e-7 for xx,yy in positions))
        positions.append((xp,chosen))
    yp=ax.transData.inverted().transform(np.column_stack([xpx,center_px+np.array([v for _,v in positions])]))[:,1]
    under=true_values<SERVICE_FLOOR
    ax.scatter(xvalues[~under],yp[~under],s=5.4,facecolor=SECTOR[sector],edgecolor='white',linewidth=.2,alpha=.82,zorder=1)
    ax.scatter(xvalues[under],yp[under],s=9,marker='<',facecolor=SECTOR[sector],edgecolor='white',linewidth=.2,alpha=.95,zorder=3,clip_on=False)
    q25,med,q75=z.service_pct.quantile([.25,.5,.75])
    # Offset summaries by a fixed small category amount so the individual points stay visible.
    sy=i+.30 if len(z)>1 else i
    if len(z)>1:ax.plot([q25,q75],[sy,sy],color=INK,lw=1,solid_capstyle='butt',zorder=2)
    ax.plot(med,sy,'o',c=INK,ms=2.7,mec='white',mew=.3,zorder=3)
    for (_,row),y in zip(z.iterrows(),yp):
        swarm_records.append({'demand_id':row.demand_id,'sector':sector,'service_pct':row.service_pct,'categorical_y_for_display':y,'display_service_pct':max(row.service_pct,SERVICE_FLOOR),'underflow':bool(row.service_pct<SERVICE_FLOOR)})

# d/e. Real zero-service observations remain on separate strips, with the same x coordinate.
def service_scatter(letter,xpos,width,frame,xcol,xlim,xt,xtlabs,xlabel,log_x=False):
    label(letter,xpos-12,133)
    ax=ax_mm(letter,xpos,106.5,width,23.5)
    zero=ax_mm(letter+'_zero',xpos,103,width,2.2)
    if log_x:ax.set_xscale('log');zero.set_xscale('log')
    ax.set_yscale('log');pos=frame[frame.served];neg=frame[~frame.served]
    points(ax,pos[pos.service_pct.ge(SERVICE_FLOOR)],xcol,'service_pct',9,clip_on=False)
    under=pos[pos.service_pct.lt(SERVICE_FLOOR)].copy()
    under['boundary_display_pct']=SERVICE_FLOOR
    points(ax,under,xcol,'boundary_display_pct',13,marker='v',clip_on=False)
    zero.scatter(neg[xcol],np.zeros(len(neg)),s=3.5,c=LIGHT,edgecolors='none')
    ax.set(xlim=xlim,ylim=(SERVICE_FLOOR,150),ylabel='Demand supplied (%)')
    zero.set(xlim=xlim,ylim=(-.8,.8),yticks=[0],yticklabels=['0'],xlabel=xlabel)
    ticks(ax,'y',[.01,.1,1,10,100],['0.01','0.1','1','10','100'])
    ticks(ax,'x',xt,xtlabs);ticks(zero,'x',xt,xtlabs)
    ax.tick_params(axis='x',bottom=False,labelbottom=False);ax.spines['bottom'].set_visible(False)
    zero.tick_params(axis='y',length=0);zero.yaxis.set_minor_locator(NullLocator())
    for aa,yy in [(ax,0),(zero,1)]:aa.plot([-.014,.014],[yy-.024,yy+.024],transform=aa.transAxes,c=INK,lw=.6,clip_on=False)
    fig.text((xpos+width)/W,133/H,f'{len(pos)}/{len(frame)} supplied',ha='right',fontsize=5.7)
    return ax,zero
ax,zero=service_scatter('d',77,42,c,'reference_cost_usd2024_kg',(2.5,11.5),[3,5,7,9,11],['3','5','7','9','11'],r'Reference cost (2024 US\$ kg$^{-1}$)')
for aa in [ax,zero]:aa.axvline(5,c=GREY,lw=.5,ls=(0,(2,2)),zorder=0)
ax,zero=service_scatter('e',140,37,p,'potential_supply_to_demand_ratio',(7e-6,2000),[1e-5,.001,.1,1,10,1000],[r'$10^{-5}$',r'$10^{-3}$',r'$10^{-1}$','1',r'$10^{1}$',r'$10^{3}$'],'Potential supply / demand',True)
for aa in [ax,zero]:aa.axvline(1,c=GREY,lw=.5,ls=(0,(2,2)),zorder=0)

# f. The largest panel is a full map in the lower part of the composition.
label('f',2,92)
ax=ax_mm('f',2,4,140,140*4360/7016)
spec=importlib.util.spec_from_file_location('map_georeference',PROJECT/'assets/basemap/map_georeference.py')
geo=importlib.util.module_from_spec(spec);spec.loader.exec_module(geo)
geo.draw_basemap(ax,include_continental_boundary=False,land='#F4F5F6',coast='#BCC4CB',boundary='#A4ADB5',graticule='#E9ECEF')
for served,z in [(False,d[~d.served]),(True,s.sort_values('service_pct'))]:
    if served:
        z=z.sort_values('actual_net_kg_y',ascending=False).copy()
        z['net_delivery_kt_y']=z.actual_net_kg_y/1e6
        z['bubble_class']=np.searchsorted([.01,.1,1,10],z.net_delivery_kt_y,side='right')
        z['marker_area_pt2']=np.array([7.,14.,25.,42.,64.])[z.bubble_class]
        z['class_label']=np.array(['<0.01','0.01–<0.1','0.1–<1','1–<10','≥10'])[z.bubble_class]
        z[['demand_id','lon','lat','actual_net_kg_y','net_delivery_kt_y','service_pct','bubble_class','class_label','marker_area_pt2']].to_csv(DER/'f_bubble_display.csv',index=False)
    x,y=geo.lonlat_to_pixel(z.lon.to_numpy(),z.lat.to_numpy())
    if served:artist=ax.scatter(x,y,s=z.marker_area_pt2,c=z.service_pct,cmap=CMAP,norm=NORM,edgecolors=SEREDGE,linewidths=.35,zorder=4)
    else:artist=ax.scatter(x,y,s=3,c=LIGHT,edgecolors=UNEDGE,linewidths=.25,zorder=2)
    map_scatter.append((artist,x,y))
lat=-45.;radius=6378137/np.sqrt(1-.00669437999014*np.sin(np.deg2rad(lat))**2)
dl=np.rad2deg(3000000/(radius*np.cos(np.deg2rad(lat))))
x,y=geo.lonlat_to_pixel(np.linspace(200,200+dl,40),np.full(40,lat))
ax.plot(x,y,lw=.7,c=INK,zorder=5)
for xx,yy in [(x[0],y[0]),(x[-1],y[-1])]:ax.plot([xx,xx],[yy-45,yy+45],lw=.5,c=INK,zorder=5)
map_annotations.append(ax.text(np.mean(x),np.mean(y)+150,'3,000 km at 45° S',ha='center',va='top',fontsize=5.5,zorder=5))
x,y=geo.lonlat_to_pixel([175,175],[55,70])
ax.annotate('',xy=(x[1],y[1]),xytext=(x[0],y[0]),arrowprops={'arrowstyle':'-|>','lw':.6,'color':INK,'mutation_scale':6},zorder=5)
map_annotations.append(ax.text(x[1],y[1]-100,'N',ha='center',fontsize=6,zorder=5))
ax.set_xlim(0,7016);ax.set_ylim(4760,400);ax.axis('off')
fig.text(10/W,92/H,r'94 / 1,148 facilities supplied  ·  144.7 kt yr$^{-1}$',fontsize=6.5)
fig.legend(handles=[Line2D([],[],color='none',marker='o',markerfacecolor=LIGHT,markeredgecolor=UNEDGE,markeredgewidth=.25,markersize=np.sqrt(3),label='Unserved (1,054)')],
    loc='center',bbox_to_anchor=(25/W,6/H),frameon=False,fontsize=6.2,handletextpad=.4)
# A graduated size key is placed in an unoccupied Southern Ocean region.
# Symbol sizes encode classes, not continuous proportional area.
size_key=ax_mm('f_size_legend',28,13,53,15)
size_key.set(xlim=(0,53),ylim=(0,15));size_key.axis('off')
size_key.text(26.5,12.3,r'Net delivery (kt yr$^{-1}$)',ha='center',va='center',fontsize=6.2)
legend_x=np.array([3,14,25,36,47])
size_key.scatter(legend_x,np.full(5,7.2),s=[7,14,25,42,64],facecolors='white',edgecolors=SEREDGE,linewidths=.45)
for xx,txt in zip(legend_x,['<0.01','0.01–<0.1','0.1–<1','1–<10','≥10']):
    size_key.text(xx,2.8,txt,ha='center',va='center',fontsize=5.6)
cbax=ax_mm('service_colourbar',57,7,76,2)
cb=fig.colorbar(mpl.cm.ScalarMappable(norm=NORM,cmap=CMAP),cax=cbax,orientation='horizontal',ticks=[.01,.1,1,10,100])
cb.ax.xaxis.set_major_formatter(FixedFormatter(['≤0.01','0.1','1','10','100']))
cb.ax.xaxis.set_minor_locator(NullLocator());cb.outline.set_linewidth(.5);cb.solids.set_rasterized(False);cb.solids.set_edgecolor('face')
cb.ax.tick_params(labelsize=5.7,pad=1,length=1.5)
fig.text(95/W,12/H,'Demand supplied (%)',ha='center',fontsize=6.3)

# g. All countries in the low-cost group remain visible beside the map.
label('g',145,92)
ax=ax_mm('g',155,24,22,62)
for i,row in enumerate(countries.itertuples()):
    ax.plot([row.facility_share_pct,row.net_delivery_share_pct],[i,i],c='#AEB5BB',lw=.6,zorder=1)
    ax.scatter(row.facility_share_pct,i,s=13,color=FAC,marker='o',linewidths=.25,edgecolors='white',zorder=2)
    ax.scatter(row.net_delivery_share_pct,i,s=13,color=NET,marker='s',linewidths=.25,edgecolors='white',zorder=3)
ax.set_xscale('log');ax.set(xlim=(.04,100),ylim=(11.6,-.6),yticks=range(len(countries)),
    yticklabels=[f'{r.iso3} ({r.facilities})' for r in countries.itertuples()],xlabel='Share (%)')
ticks(ax,'x',[.1,1,10,100],['0.1','1','10','100']);ax.tick_params(axis='y',length=0,pad=2,labelsize=6);ax.spines['left'].set_visible(False)
fig.legend(handles=[Line2D([],[],c='none',marker='o',mfc=FAC,mec='white',mew=.25,ms=3.5,label='Facilities'),
    Line2D([],[],c='none',marker='s',mfc=NET,mec='white',mew=.25,ms=3.5,label='Net delivery')],
    loc='center',bbox_to_anchor=(162/W,11/H),ncol=1,frameon=False,fontsize=6.1,handlelength=.6,handletextpad=.4,labelspacing=.7)

# Record figure-derived display coordinates and inspect actual text and map obstacles.
pd.DataFrame(swarm_records).to_csv(DER/'c_beeswarm_display_coordinates.csv',index=False)
fig.canvas.draw();renderer=fig.canvas.get_renderer();texts=[]
for artist in fig.findobj(mpl.text.Text):
    if not artist.get_visible() or not artist.get_text():continue
    bb=artist.get_window_extent(renderer)
    texts.append({'text':artist.get_text(),'fontsize_pt':artist.get_fontsize(),'bbox_mm':[float(v)*25.4/fig.dpi for v in bb.extents]})
annotations=[];mapbox=axes['f'].get_window_extent(renderer)
obstacles=[(t,t.get_text(),t.get_window_extent(renderer)) for t in fig.findobj(mpl.text.Text)
           if t.get_visible() and t.get_text() and mapbox.overlaps(t.get_window_extent(renderer))]
obstacles.append((cbax,'Service colourbar',cbax.get_window_extent(renderer)))
obstacles.append((size_key,'Net-delivery size legend',size_key.get_window_extent(renderer)))
for _,name,bb in obstacles:
    hits=[]
    for artist,x,y in map_scatter:
        coords=axes['f'].transData.transform(np.column_stack([x,y]))
        areas=np.broadcast_to(artist.get_sizes(),(len(coords),))
        radii_px=(np.sqrt(areas)/2+float(artist.get_linewidths()[0])/2)*fig.dpi/72
        for (xx,yy),radius_px in zip(coords,radii_px):
            expanded=mpl.transforms.Bbox.from_extents(bb.x0-radius_px,bb.y0-radius_px,bb.x1+radius_px,bb.y1+radius_px)
            if expanded.contains(xx,yy):hits.append([float(xx),float(yy)])
    annotations.append({'text':name,'marker_disks_intersecting':len(hits)})
checks={'caption_reserve_mm':30,'style_source':'Alto-R/nature-figure-craft at 48824bbd658ee610f62dc05d1dfdfce2c913096f','backend':'Python/matplotlib','width_mm':W,'height_mm':H,'font':FONT_FAMILY,
 'min_font_pt':min(t['fontsize_pt'] for t in texts),'panel_labels':list('abcdefg'),'panel_titles':False,'texts':texts,
 'axes_tight_bbox_mm':{k:[float(v)*25.4/fig.dpi for v in a.get_tightbbox(renderer).extents] for k,a in axes.items()},
 'map_mm':[140,140*4360/7016],'map_annotation_point_check':annotations,
 'sample_sizes':{'a':len(s),'b_facilities':len(low),'c':len(s),'d':len(c),'e':len(p),'f':len(d),'g_countries':len(countries)},
 'full_cost_range':[float(s.average_delivery_usd2024_kg.min()),float(s.average_delivery_usd2024_kg.max())],
 'zero_handling':'Real zeros in separate strips. Positive values below 0.01% appear as boundary triangles; source values and summaries unchanged.',
 'service_colourmap':{'name':'BuPu_service','norm':'LogNorm','range_pct':[.01,100],'clip':True,'panels':['d','e','f']},
 'bubble_encoding':{'panel':'f','variable':'annual net delivery','unit':'kt yr−1','class_boundaries':[0,.01,.1,1,10,None],'intervals':'left-closed, right-open; supplied facilities only','areas_pt2':[7,14,25,42,64],'class_counts':[9,24,43,14,4],'unsupplied_area_pt2':3,'continuous_proportional_area':False,'coordinate_displacement':False,'draw_order':'largest deliveries first'},
 'underflow_counts':{'c':int(s.service_pct.lt(SERVICE_FLOOR).sum()),'d':int((c.served&c.service_pct.lt(SERVICE_FLOOR)).sum()),'e':int((p.served&p.service_pct.lt(SERVICE_FLOOR)).sum())},
 'beeswarm':'Categorical jitter separates points. Seven positive values below 0.01% use left-facing boundary triangles. All 94 source values and all quantiles are unchanged.',
 'donuts':{'facility_denominator':32,'net_kg_y_denominator':float(low.actual_net_kg_y.sum()),'same_size':True,'sector_order':ORDER},
 'source_csv_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in DATA.glob('*.csv')},
 'source_integrity':'Measured inputs and display coordinates are stored separately.'}
(QA/'layout_checks.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2)+'\n')
with contextlib.redirect_stdout(io.StringIO()) as capture:
    landed = landed_report(fig, STYLE)
    palette_report(SECTOR,name='Sector composition')
(QA/'nature_craft_landed_report.txt').write_text(capture.getvalue())
export_figure(fig, OUT, 'Figure4', preview_dpi=300)

plt.close(fig)
print('Figure 4 exported. 180 × 180 mm; seven panels.')
