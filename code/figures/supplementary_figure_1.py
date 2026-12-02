"""Render Supplementary Figure  1 from its archived figure data."""
from pathlib import Path
import hashlib
import json
import colorsys
import numpy as np
import pandas as pd
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D
from PIL import Image

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
FIGURE_NAME = "supplementary_figure_1"
from figure_support import figure_paths, configure_font, export_figure
DATA, OUT, QA, DER = figure_paths(PROJECT, FIGURE_NAME)
FONT, FONT_FAMILY = configure_font()
ROOT = HERE
SRC = DATA
W,H=180.,149.
def moderate_desaturation(hex_colour, factor):
    h, s, v = colorsys.rgb_to_hsv(*mpl.colors.to_rgb(hex_colour))
    return colorsys.hsv_to_rgb(h, s * factor, v)
BLUE=moderate_desaturation("#0072B2", .88)
ORANGE=moderate_desaturation("#E69F00", .82)
INK,GREY="#202020","#777777"
COLORS={"C0":"#727272","C1":BLUE}
ALK,PEM="ALK","PEM"
TECHNOLOGIES=[ALK,PEM]
SCENARIOS=["BASELINE","CAPEX_150","DETOUR_140","JOINT_CAPEX150_DETOUR140"]
STYLES={ALK:"-",PEM:(0,(3,2))}
mpl.rcParams.update({"font.family":FONT_FAMILY,"font.size":6.5,"axes.labelsize":6.5,
    "xtick.labelsize":6,"ytick.labelsize":6,"legend.fontsize":6,
    "axes.linewidth":.6,"xtick.major.width":.5,"ytick.major.width":.5,
    "xtick.major.size":2,"ytick.major.size":2,"lines.linewidth":.85,
    "axes.spines.top":False,"axes.spines.right":False,"axes.grid":False,
    "text.color":INK,"axes.labelcolor":INK,"xtick.color":INK,"ytick.color":INK,
    "svg.fonttype":"none","pdf.fonttype":42,"savefig.facecolor":"white"})

source_records=[dict(file=p.name, input="data/figures/supplementary_figure_1/"+p.name,
    sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(SRC.glob("*.csv"))]
paired=pd.read_csv(SRC/"paired_reference_costs.csv")
summary=pd.read_csv(SRC/"reference_cost_summary.csv")
effects=pd.read_csv(SRC/"allocation_changes.csv")
country=pd.read_csv(SRC/"country_deliveries.csv")
assert len(paired)==3638 and len(summary)==4 and len(effects)==12
assert set(paired.boundary)=={"C0","C1"} and set(paired.scenario)==set(TECHNOLOGIES)

ranked=pd.read_csv(SRC/"cost_rank_pairs.csv",float_precision="round_trip")
ecdf=pd.read_csv(SRC/"cost_increase_ecdf.csv",float_precision="round_trip")
cumulative=pd.read_csv(SRC/"country_cumulative_shares.csv",float_precision="round_trip")

fig=plt.figure(figsize=(W/25.4,H/25.4),dpi=150)
axes={}
def axmm(key,x,y,w,h):
    ax=fig.add_axes([x/W,y/H,w/W,h/H]);axes[key]=ax
    ax.tick_params(direction="out",pad=2)
    return ax
def label(letter,x,y):
    return fig.text(x/W,y/H,letter,fontsize=8,fontweight="bold",ha="left",va="bottom")
label("a",2,138);label("b",107,138);label("c",2,67);label("d",94,67)

handles=[]
for boundary in ["C0","C1"]:
    for technology in TECHNOLOGIES:
        n=676 if boundary=="C0" else 1143
        handles.append(Line2D([],[],color=COLORS[boundary],lw=1,ls=STYLES[technology],
            label=f"{boundary}, {'ALK' if technology==ALK else 'PEM'} (n = {n:,})"))
fig.legend(handles=handles,loc="center",bbox_to_anchor=(.50,145/H),ncol=4,
    frameon=False,handlelength=2.3,handletextpad=.5,columnspacing=1.6)

# a. All finite facilities, retaining the full increment distribution.
ax=axmm("a",15,83,84,52)
for boundary in ["C0","C1"]:
    for technology in TECHNOLOGIES:
        dat=ecdf[(ecdf.boundary==boundary)&(ecdf.scenario==technology)]
        ax.step(np.r_[0,dat.cost_increase_usd2024_kg],np.r_[0,dat.cumulative_facility_percent],
            where="post",color=COLORS[boundary],ls=STYLES[technology],lw=1)
ax.set(xlim=(-.025,3.5),ylim=(0,102),xticks=[0,.5,1,1.5,2,2.5,3,3.5],yticks=[0,25,50,75,100],
    xlabel="Increase in reference cost (US$ per kg)",ylabel="Cumulative facilities (%)")
ax.axhline(50,color="#D8D8D8",lw=.5,ls=(0,(2,3)),zorder=0)

# b. Every paired finite facility, no sampling or obscuring summary bins.
ax=axmm("b",120,83,52,52)
ax.plot([0,100],[0,100],color=GREY,lw=.6,ls=(0,(3,2)),zorder=1)
for boundary in ["C0","C1"]:
    for technology in TECHNOLOGIES:
        dat=ranked[(ranked.boundary==boundary)&(ranked.scenario==technology)]
        if technology==ALK:
            ax.scatter(dat.baseline_percentile,dat.stress_percentile,s=2.6,
                color=COLORS[boundary],alpha=.35,edgecolors="none",rasterized=False,zorder=2)
        else:
            ax.scatter(dat.baseline_percentile,dat.stress_percentile,s=3.0,
                facecolors="none",edgecolors=COLORS[boundary],alpha=.35,linewidths=.25,
                marker="s",rasterized=False,zorder=2)
ax.set(xlim=(0,100),ylim=(0,100),xticks=[0,25,50,75,100],yticks=[0,25,50,75,100],
    xlabel="Baseline cost percentile",ylabel="Joint-stress cost percentile")
ax.text(.04,.95,"ρ = 0.981–0.986",transform=ax.transAxes,va="top",fontsize=6.5)

# c. All 12 perturbation-by-technology-by-boundary comparisons.
ax=axmm("c",15,14,70,48)
markers={"CAPEX_150":"o","DETOUR_140":"s","JOINT_CAPEX150_DETOUR140":"^"}
for _,row in effects.iterrows():
    ax.scatter(row.weighted_cost_relative_change_pct,row.net_relative_change_pct,
        marker=markers[row.sensitivity_id],s=36 if row.boundary=="C0" else 16,facecolors=COLORS[row.boundary] if row.scenario==ALK else "white",
        edgecolors=COLORS[row.boundary],linewidths=.75,zorder=4)
ax.axhline(0,color=GREY,lw=.6,ls=(0,(3,2)),zorder=0)
ax.set(xlim=(.5,2.95),ylim=(-.04,.003),xticks=[.5,1,1.5,2,2.5],
    yticks=[-.04,-.03,-.02,-.01,0],xlabel="Change in complete delivery cost (%)",ylabel="Change in net delivery (%)")
legend_handles=[Line2D([],[],color="none",marker=markers[key],mfc="white",mec=GREY,ms=3.5,label=txt)
    for key,txt in [("CAPEX_150","Capital"),("DETOUR_140","Distance"),("JOINT_CAPEX150_DETOUR140","Joint")]]
ax.legend(handles=legend_handles,loc="center left",bbox_to_anchor=(.02,.49),ncol=1,
    frameon=False,handletextpad=.4,labelspacing=.55,borderaxespad=0)
ax.text(.98,.61,"ALK filled\nPEM open",transform=ax.transAxes,ha="right",va="top",fontsize=6)

# d. Country concentration profiles with heavier baseline lines.
ax=axmm("d",107,14,65,48)
for (boundary,technology),group in cumulative.groupby(["boundary","scenario"]):
    for sensitivity in SCENARIOS[1:]+["BASELINE"]:
        sub=group[group.sensitivity_id==sensitivity]
        rank=sub.country_position.to_numpy()
        y=sub.cumulative_net_share_percent.to_numpy()
        alpha,lw=(1,.95) if sensitivity=="BASELINE" else (.34,.55)
        ax.plot(rank,y,color=COLORS[boundary],ls=STYLES[technology],lw=lw,alpha=alpha,zorder=3 if sensitivity=="BASELINE" else 1)
ax.set_xscale("log")
ax.set(xlim=(.97,38),ylim=(57,101),xticks=[1,3,10,30],xticklabels=["1","3","10","30"],
    yticks=[60,70,80,90,100],xlabel="Countries ordered by net delivery",ylabel="Cumulative net delivery (%)")
ax.tick_params(which="minor",bottom=False)
ax.axvline(3,color="#B9B9B9",lw=.5,ls=(0,(2,3)),zorder=0)
ax.text(.97,.10,"Top three countries\n82.7–85.7%",transform=ax.transAxes,ha="right",va="bottom",fontsize=6.5)
ax.text(.97,.36,"China · United States · Germany",transform=ax.transAxes,ha="right",va="bottom",fontsize=6)

fig.canvas.draw()
renderer=fig.canvas.get_renderer()
fonts=[]
out_of_bounds=[]
for text_artist in fig.findobj(mpl.text.Text):
    if not text_artist.get_visible() or not text_artist.get_text():continue
    bbox=text_artist.get_window_extent(renderer)
    fonts.append(float(text_artist.get_fontsize()))
    if bbox.x0<-.3 or bbox.y0<-.3 or bbox.x1>fig.bbox.width+.3 or bbox.y1>fig.bbox.height+.3:
        out_of_bounds.append(text_artist.get_text())
assert min(fonts)>=6, min(fonts)
assert not out_of_bounds, out_of_bounds
export_figure(fig, OUT, 'Supplementary_Figure1', preview_dpi=220)
qa=dict(status="PASS",canvas_mm=[W,H],font=FONT_FAMILY,
    minimum_font_pt=min(fonts),maximum_font_pt=max(fonts),text_out_of_bounds=out_of_bounds,
    all_reference_cases=4,paired_reference_facilities=len(paired),all_allocation_perturbation_cases=12,
    all_country_profiles=16,reference_no_facility_sampling=True,
    axes_mm={k:[float(v*scale) for v,scale in zip(ax.get_position().bounds,[W,H,W,H])] for k,ax in axes.items()},
    source_records=source_records,export_hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.iterdir() if p.is_file()})
(QA/"export_checks.json").write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(qa,ensure_ascii=False,indent=2))
