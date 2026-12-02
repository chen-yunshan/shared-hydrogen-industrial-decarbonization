"""Render Figure 1 from its archived figure data."""
from pathlib import Path
import json
import csv
import hashlib

import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt, font_manager
from matplotlib.patches import Rectangle, Circle, Polygon, PathPatch, FancyArrowPatch
from matplotlib.path import Path as MPath
from matplotlib import colors as mcolors
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
FIGURE_NAME = "figure_1"
from figure_support import figure_paths, configure_font, export_figure
DATA, OUT, QA, DER = figure_paths(PROJECT, FIGURE_NAME)
FONT, FONT_FAMILY = configure_font()
ROOT = HERE
W, H = 180, 160
INK, GREY, LIGHT = '#202020', '#727272', '#D5DADE'
PURPLE, LILAC, BLUE, GOLD = '#5B3F95', '#9985BF', '#0072B2', '#E69F00'
def muted_accent(colour, saturation):
    hsv=mcolors.rgb_to_hsv(mcolors.to_rgb(colour)); hsv[1]*=saturation
    return tuple(mcolors.hsv_to_rgb(hsv))
PURPLE, LILAC, BLUE = [muted_accent(c, .88) for c in [PURPLE, LILAC, BLUE]]
GOLD = muted_accent(GOLD, .82)
PALE_PURPLE, PALE_BLUE, HAIR = '#F4F1F8', '#EFF6FA', '#D8DCE0'
plt.rcParams.update({'font.family':FONT_FAMILY,'font.size':6.5,
    'pdf.fonttype':42,'ps.fonttype':42,'svg.fonttype':'none',
    'lines.linewidth':.7,'axes.linewidth':.6,
    'savefig.facecolor':'white','figure.facecolor':'white'})
fig=plt.figure(figsize=(W/25.4,H/25.4))
ax=fig.add_axes([0,0,1,1]); ax.set_xlim(0,W); ax.set_ylim(H,0); ax.axis('off')
TEXT=[]

def text(x,y,s,fs=6.5,c=INK,ha='left',weight='normal',va='center',**kw):
    t=ax.text(x,y,s,fontsize=fs,color=c,ha=ha,va=va,fontweight=weight,
              linespacing=1.2,zorder=8,**kw)
    TEXT.append(t); return t

def line(points,c=INK,lw=.7,ls='solid',z=3,alpha=1):
    x,y=zip(*points)
    return ax.plot(x,y,color=c,lw=lw,ls=ls,zorder=z,alpha=alpha,
                   solid_capstyle='round',dash_capstyle='round')[0]

def rect(x,y,w,h,fc='white',ec=INK,lw=.6,z=4):
    p=Rectangle((x,y),w,h,facecolor=fc,edgecolor=ec,linewidth=lw,zorder=z)
    ax.add_patch(p); return p

def circle(x,y,r,fc='white',ec=INK,lw=.6,z=4):
    p=Circle((x,y),r,facecolor=fc,edgecolor=ec,linewidth=lw,zorder=z)
    ax.add_patch(p); return p

def poly(points,fc='white',ec=INK,lw=.6,z=4):
    p=Polygon(points,closed=True,facecolor=fc,edgecolor=ec,linewidth=lw,zorder=z)
    ax.add_patch(p); return p

def arrow(start,end,c=GREY,lw=.7,style='-|>',rad=0,ls='solid',scale=6,z=3):
    p=FancyArrowPatch(start,end,arrowstyle=style,mutation_scale=scale,
        color=c,lw=lw,linestyle=ls,connectionstyle=f'arc3,rad={rad}',
        shrinkA=0,shrinkB=0,zorder=z)
    ax.add_patch(p); return p

def curve(points,c=GREY,lw=.7,ls='solid',z=3):
    patch=PathPatch(MPath(points,[MPath.MOVETO]+[MPath.CURVE4]*3),
        fill=False,edgecolor=c,lw=lw,linestyle=ls,capstyle='round',zorder=z)
    ax.add_patch(patch); return patch

def label(letter,x,y): text(x,y,letter,fs=8,weight='bold',va='top')

def wind(x,y,s=1,c=INK):
    # Hub at x,y; vertical tower downwards.
    line([(x,y),(x,y+8*s)],c,.65)
    for angle in [-90,30,150]:
        a=np.deg2rad(angle)
        line([(x,y),(x+4.3*s*np.cos(a),y+4.3*s*np.sin(a))],c,.65)
    circle(x,y,.5*s,'white',c,.55)
    line([(x-1.5*s,y+8*s),(x+1.5*s,y+8*s)],c,.6)

def solar(x,y,s=1,c=INK):
    poly([(x,y),(x+7*s,y),(x+8*s,y+4*s),(x-1*s,y+4*s)],'#EDF2F5',c,.6)
    for frac in [1/3,2/3]:
        line([(x+7*s*frac,y),(x-1*s+9*s*frac,y+4*s)],c,.5,z=5)
    line([(x-.5*s,y+2*s),(x+7.5*s,y+2*s)],c,.5,z=5)
    line([(x+2*s,y+4*s),(x+1.5*s,y+6*s)],c,.6)
    line([(x+5*s,y+4*s),(x+5.5*s,y+6*s)],c,.6)

def electrolyser(x,y,s=1,c=PURPLE):
    rect(x,y,8*s,9*s,PALE_PURPLE,c,.7)
    for yy in [2,4,6]: line([(x+1.4*s,y+yy*s),(x+5*s,y+yy*s)],c,.55,z=5)
    circle(x+6.5*s,y+2*s,.45*s,c,c,.5)
    line([(x+8*s,y+6*s),(x+10*s,y+6*s),(x+10*s,y+9*s)],c,.65)

def tank(x,y,s=1,c=INK,fc='white'):
    # Compact vertical storage silhouette.
    poly([(x,y+1*s),(x+1.5*s,y),(x+4.5*s,y),(x+6*s,y+1*s),
          (x+6*s,y+8*s),(x,y+8*s)],fc,c,.65)
    line([(x+1*s,y+8*s),(x+1*s,y+9*s)],c,.6)
    line([(x+5*s,y+8*s),(x+5*s,y+9*s)],c,.6)
    line([(x+2.3*s,y),(x+2.3*s,y-1.2*s),(x+4*s,y-1.2*s)],c,.6)

def ship(x,y,s=1,c=INK):
    poly([(x,y+5*s),(x+15*s,y+5*s),(x+12*s,y+8*s),(x+3*s,y+8*s)],'#FFF7E6',c,.65)
    rect(x+9*s,y+1*s,4*s,4*s,'white',c,.6)
    rect(x+10*s,y-1*s,1.5*s,2*s,'white',c,.6)
    for xx in [2,5.5]: rect(x+xx*s,y+2*s,3*s,3*s,'white',c,.6)
    line([(x-1*s,y+9.5*s),(x+15*s,y+9.5*s)],GOLD,.6)

def truck(x,y,s=1,c=INK):
    rect(x,y,9*s,4*s,'#FFF7E6',c,.65)
    poly([(x+9*s,y+1*s),(x+12*s,y+1*s),(x+14*s,y+3*s),(x+14*s,y+5*s),(x+9*s,y+5*s)],'white',c,.65)
    line([(x,y+5*s),(x+14*s,y+5*s)],c,.6)
    for xx in [3,11.5]: circle(x+xx*s,y+5*s,1.1*s,'white',c,.6)

def pipe(x,y,s=1,c=INK):
    # A short bent pipe, two editable parallel contours.
    line([(x,y),(x+6*s,y),(x+6*s,y+3*s),(x+12*s,y+3*s)],c,.65)
    line([(x,y+2*s),(x+4*s,y+2*s),(x+4*s,y+5*s),(x+12*s,y+5*s)],c,.65)
    for xx,yy in [(1,0),(10,3)]:
        line([(x+xx*s,y+(yy-.7)*s),(x+xx*s,y+(yy+2.7)*s)],GOLD,.7)

def factory(x,y,s=1,kind='refining',c=INK,fc='white'):
    # Bounding box about 12 x 10, bottom at y+10. Same geometry across layers.
    if kind=='refining':
        for xx,hh in [(1,9),(4.2,7),(7.4,5)]:
            rect(x+xx*s,y+(10-hh)*s,2*s,hh*s,fc,c,.6)
            line([(x+(xx-.4)*s,y+(12-hh)*s),(x+(xx+2.4)*s,y+(12-hh)*s)],c,.5)
        line([(x,y+10*s),(x+11*s,y+10*s)],c,.65)
    elif kind=='ammonia':
        tank(x,y+2*s,.8*s,c,fc)
        rect(x+6*s,y+4*s,5*s,6*s,fc,c,.6)
        line([(x+8*s,y+4*s),(x+8*s,y+1*s),(x+11*s,y+1*s)],c,.6)
    elif kind=='methanol':
        rect(x,y+5*s,10*s,5*s,fc,c,.6)
        rect(x+1*s,y+1*s,2*s,4*s,fc,c,.6)
        rect(x+6*s,y+2*s,2*s,3*s,fc,c,.6)
        line([(x+1*s,y+7*s),(x+9*s,y+7*s)],c,.5)
        line([(x+4*s,y+5*s),(x+4*s,y+10*s)],c,.5)
    elif kind=='iron':
        poly([(x,y+5*s),(x+3*s,y+3*s),(x+3*s,y+5*s),(x+6*s,y+3*s),(x+6*s,y+10*s),(x,y+10*s)],fc,c,.6)
        poly([(x+8*s,y+1*s),(x+10*s,y+1*s),(x+11*s,y+8*s),(x+7*s,y+8*s)],fc,c,.6)
        line([(x+9*s,y+8*s),(x+9*s,y+10*s)],c,.65)
    else:
        rect(x+8*s,y+1*s,1.5*s,7*s,fc,c,.65)
        poly([(x,y+5*s),(x+3*s,y+3*s),(x+3*s,y+5*s),
              (x+6*s,y+3*s),(x+6*s,y+5*s),(x+11*s,y+5*s),
              (x+11*s,y+10*s),(x,y+10*s)],fc,c,.65)
        for xx in [2,5,8]: rect(x+xx*s,y+7*s,1.3*s,1.3*s,fc,c,.5,z=5)

# a: matched physical inputs, custom line-art silhouettes.
label('a',2,2.2)
text(8,4,'Supply, demand and delivery',fs=7,weight='bold')
wind(12,15,.72); solar(19,17,.8)
arrow((28,19),(32,19),GREY,.6,scale=5)
electrolyser(33,13,.84); tank(45,13,.8,PURPLE,PALE_PURPLE)
text(4,26.8,'143 renewable hydrogen projects',fs=6.7,weight='bold')
text(4,31,'Location · technology · annual supply',fs=6.1,c=GREY)

truck(67,11,.72); pipe(84,12,.75); ship(99,10,.83)
text(89,26.8,'8 transport options',fs=6.7,weight='bold',ha='center')
text(89,31,'Networks · conversion · costs · losses',fs=6.1,c=GREY,ha='center')
for xx,kind in zip([123,137,151,166],['refining','ammonia','methanol','iron']):
    factory(xx,10,.87,kind)
text(148,26.8,'1,148 industrial facilities',fs=6.7,weight='bold',ha='center')
text(148,31,'Location · industry · annual demand',fs=6.1,c=GREY,ha='center')

for x in [29,89,148]:
    line([(x,34),(x,36)],GREY,.6)
line([(29,36),(148,36)],GREY,.6)
rect(64,33.4,50,5.2,'white','none',0,z=5)
text(89,36,'Eligible supply–facility connections',fs=6.7,ha='center',weight='bold')
# Two arrows branch from the SAME eligible connection set.
line([(89,39.2),(89,41.2),(32,41.2)],GREY,.7)
arrow((32,41.2),(32,45),PURPLE,.75,scale=6)
line([(89,41.2),(122,41.2)],GREY,.7)
arrow((122,41.2),(122,45),BLUE,.75,scale=6)

# b: bilateral costs give separate minimum-cost and potential-supply descriptors.
label('b',2,46.5)
text(8,48,'Reference-cost opportunities',fs=7,weight='bold')
text(8,52.7,'Full-chain costs for eligible connections',fs=6,c=GREY)
src_b={'S1':(13,67),'S2':(13,87)}
dst_b={'F1':(51,61),'F2':(51,73),'F3':(51,85),'F4':(51,97)}
edges=[('S1','F1'),('S1','F2'),('S1','F3'),('S2','F2'),('S2','F3'),('S2','F4')]
for a,b in edges:
    x,y=src_b[a]; xx,yy=dst_b[b]
    line([(x+3.2,y),(xx-3.2,yy)],PURPLE,.65,ls=(0,(2,2)))
for name,(x,y) in src_b.items():
    circle(x,y,3.3,PALE_PURPLE,PURPLE,.75)
    text(x,y,name,6.1,PURPLE,ha='center',weight='bold')
for name,(x,y) in dst_b.items():
    rect(x-2.7,y-2.7,5.4,5.4,'white',PURPLE,.65)
    text(x,y,name,6,PURPLE,ha='center')
text(13,99.6,'Sources',6,c=GREY,ha='center')
text(51,103,'Facilities',6,c=GREY,ha='center')
text(31.5,107.2,'Bilateral reference costs',6.2,ha='center',weight='bold')
# A fork, not a sequence from minimum-cost source to the whole candidate set.
line([(31.5,109.5),(31.5,111.5),(14,111.5)],PURPLE,.6)
line([(31.5,111.5),(49,111.5)],PURPLE,.6)
arrow((14,111.5),(14,114),PURPLE,.6,scale=5)
arrow((49,111.5),(49,114),PURPLE,.6,scale=5)
text(14,118,'Lowest cost',6.4,ha='center',weight='bold')
text(14,122.3,'By facility',6,c=GREY,ha='center')
text(49,116.5,'Cost threshold',6.2,PURPLE,ha='center',weight='bold')
text(49,120.8,'Potential / demand',6.3,ha='center',weight='bold')
text(49,125,'Candidates · supply',6,c=GREY,ha='center')

# c: dominant shared-capacity network and net service.
line([(68,47),(68,124)],HAIR,.5)
label('c',73,46.5)
text(79,48,'Shared capacity allocation',fs=7,weight='bold')
text(79,52.7,'Allocate supply across eligible connections',fs=6,c=GREY)

src_c={'S1':(86,68),'S2':(86,90)}
dst_c={'F1':(143,62),'F2':(143,77),'F3':(143,92),'F4':(143,107)}
served={('S1','F1'),('S1','F2'),('S2','F3')}
for a,b in edges:
    x,y=src_c[a]; xx,yy=dst_c[b]
    line([(x+5,y),(xx-8,yy)],'#AAB4BC',.65,ls=(0,(1.5,2)),z=1)
for a,b in sorted(served):
    x,y=src_c[a]; xx,yy=dst_c[b]
    arrow((x+5,y),(xx-8,yy),BLUE,1,scale=7,z=3)
for name,(x,y) in src_c.items():
    # Shared capacity is represented once per project, upstream of branching.
    circle(x,y,5,PALE_PURPLE,PURPLE,.8)
    text(x,y-1.2,name,6.5,PURPLE,ha='center',weight='bold')
    rect(x-2.5,y+1.1,5,1.4,PURPLE,PURPLE,.5)
text(86,102,'Shared source',6.2,c=PURPLE,ha='center')
text(86,105.8,'capacity',6.2,c=PURPLE,ha='center')
text(111,60,'Selected connections',6,c=BLUE,ha='center')
text(170.5,55.5,'Demand\nsatisfaction',6,c=GREY,ha='center')

fractions={'F1':.75,'F2':.45,'F3':.6,'F4':0.0}
for name,(x,y) in dst_c.items():
    cc=INK if fractions[name] else GREY
    factory(x-7,y-5,1,'generic',cc,'white')
    text(152,y,name,6.5,cc,weight='bold')
    # Illustrative fraction only; the caption explicitly states this.
    rect(163.5,y-2.3,14,4.6,LIGHT,'none',0)
    if fractions[name]: rect(163.5,y-2.3,14*fractions[name],4.6,BLUE,'none',0,z=5)
    rect(163.5,y-2.3,14,4.6,'none','white',.5,z=6)
text(125,115,'Account for delivery losses and flow-dependent costs',6.1,c=GREY,ha='center')
arrow((125,117),(125,119),BLUE,.6,scale=5)
text(77,122.3,'Net delivery',6.6,c=BLUE,weight='bold')
text(112,122.3,'Demand supplied',6.6,c=BLUE,weight='bold')
text(154,122.3,'Delivery cost',6.6,c=BLUE,weight='bold')

# Explicit same-facility correspondence is a dashed brace, with NO arrowhead.
line([(19,129.8),(19,131.2),(162,131.2),(162,129.8)],GREY,.6,ls=(0,(3,2)))
rect(65,127.8,51,6.5,'white','none',0,z=5)
text(90.5,131,'Match the same facilities',6.5,c=GREY,ha='center')

label('d',2,134.2)
text(8,135.6,'Spatial comparisons',7,weight='bold')
text(20,142.1,'Reference transport scale',6.5,weight='bold')
text(20,147.9,'10 · 30 · 100 kt per year',6.7,c=PURPLE)
text(20,153.7,'Lowest cost and potential supply',6,c=GREY)

line([(89,140.4),(89,156.2)],HAIR,.5)
text(101,142.1,'Connection scope',6.5,weight='bold')
text(101,147.9,'Domestic',6.7,c=GREY)
arrow((123,147.9),(131,147.9),GREY,.6,style='<->',scale=5)
text(135,147.9,'Cross-border',6.7,c=BLUE)
text(101,153.7,'Cost opportunities and allocated supply',6,c=GREY)

# Discrete key serves the c-panel service bars. No numerical scale is implied.
# Positioned beneath the main network, clear of the panel-d scope labels.
rect(97,125.7,2.3,1.5,BLUE,'none',0,z=5)
text(100.3,126.5,'Delivered share',6,c=GREY)
rect(132,125.7,2.3,1.5,LIGHT,'none',0,z=5)
text(135.3,126.5,'Remaining share',6,c=GREY)

nodes=[]
for panel,sources,targets in [('b',src_b,dst_b),('c',src_c,dst_c)]:
    for name,(x,y) in {**sources,**targets}.items():
        nodes.append({'panel':panel,'node':name,'role':'supply' if name.startswith('S') else 'facility',
                      'x_mm':x,'y_mm':y,'illustrative':True,
                      'illustrative_service_fill':fractions.get(name,'') if panel=='c' else ''})
with (DER/'illustrative_nodes.csv').open('w',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=nodes[0]);writer.writeheader();writer.writerows(nodes)
edge_rows=[{'source':a,'facility':b,'illustrative_eligible_connection':True,
    'illustrative_selected_allocation':(a,b) in served,'quantitative_model_result':False} for a,b in edges]
with (DER/'illustrative_connections.csv').open('w',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=edge_rows[0]);writer.writeheader();writer.writerows(edge_rows)
export_figure(fig, OUT, 'Figure1', preview_dpi=300)

# Machine-verifiable geometry/font audit complements actual visual inspection.
fig.canvas.draw(); renderer=fig.canvas.get_renderer()
bbox_report=[]
for t in TEXT:
    box=t.get_window_extent(renderer).transformed(ax.transData.inverted())
    bbox_report.append({'text':t.get_text(),'font_pt':t.get_fontsize(),
        'bbox_mm':[round(float(v),3) for v in box.extents],
        'inside_canvas':bool(box.xmin>=0 and box.xmax<=W and min(box.ymin,box.ymax)>=0 and max(box.ymin,box.ymax)<=H)})
assert all(t['inside_canvas'] for t in bbox_report)
assert min(t['font_pt'] for t in bbox_report)>=5
audit={'size_mm':[W,H],'font':FONT_FAMILY,'text_count':len(TEXT),
       'minimum_font_pt':min(t['font_pt'] for t in bbox_report),
       'editable_SVG_text':True,'diagram':'original vector','data_statement':'All network nodes/edges/fills illustrative; verified counts are 143 projects and 1,148 facilities.',
       'text_bounds':bbox_report}
(QA/'drawing_audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2)+'\n')
plt.close(fig)
print(json.dumps({'exports':str(OUT),'size_mm':[W,H],'minimum_font_pt':audit['minimum_font_pt']},ensure_ascii=False))
