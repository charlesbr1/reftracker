"""Regenerate the English and French asynchronous handoff charts and result tables."""
import csv
import gzip
import json
import math
from pathlib import Path
from statistics import mean, median

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.ticker import FuncFormatter
from slow import MODES, SIZES

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "benchmarks/results-slow"
LARGE = SIZES[-4:]
COLORS = {"tracked":"#0c7065", "netty":"#5163a5", "gc":"#a34f27", "copy":"#ae4281", "pooledCopy":"#507734"}
MARKERS = {"tracked":"o", "netty":"s", "gc":"D", "copy":"^", "pooledCopy":"v"}
LINES = {"tracked":"-", "netty":"--", "gc":":", "copy":"-.", "pooledCopy":(0,(5,2))}
ORDER = ("tracked","netty","gc","pooledCopy","copy")
NAMES = {
    "en":{"tracked":"RefTracker","netty":"Netty","gc":"Fresh + GC","pooledCopy":"Pooled copy","copy":"Fresh copy"},
    "fr":{"tracked":"RefTracker","netty":"Netty","gc":"Neuf + GC","pooledCopy":"Copie réutilisée","copy":"Copie neuve"}}
plt.rcParams.update({"font.family":"DejaVu Sans","svg.fonttype":"none","svg.hashsalt":"slow-handoff",
                     "axes.spines.top":False,"axes.spines.right":False,"axes.spines.left":False,
                     "axes.spines.bottom":False,"font.size":10,"text.color":"#203e46",
                     "axes.labelcolor":"#38555f","xtick.color":"#38555f","ytick.color":"#38555f"})


def observations():
    points = {}
    with (RESULTS/"forks.csv").open() as file:
        for row in csv.DictReader(file):
            key = int(row["round"]),int(row["payload_bytes"]),row["mode"]
            assert key not in points
            points[key] = float(row["messages_per_second"]),float(row["allocated_bytes_per_message"])
    assert set(points) == {(i,s,m) for i in range(1,5) for s in SIZES for m in MODES}
    checked = set()
    with gzip.open(RESULTS/"jmh.jsonl.gz","rt") as file:
        for line in file:
            record = json.loads(line)
            jmh = record["jmh"]
            key = record["round"],int(jmh["params"]["bytes"]),jmh["params"]["implementation"]
            assert key not in checked and jmh["benchmark"] == "bench.SlowHandoff.handoff"
            assert jmh["warmupIterations"] == 3 and jmh["measurementIterations"] == 4
            assert set(jmh["jvmArgs"]) == {"-Xms256m","-Xmx256m","-XX:+UseG1GC"}
            values, = jmh["primaryMetric"]["rawData"]
            assert len(values) == 4 and min(values) > 0
            assert math.isclose(mean(values),points[key][0])
            assert math.isclose(jmh["secondaryMetrics"]["gc.alloc.rate.norm"]["score"],points[key][1])
            checked.add(key)
    assert checked == set(points)
    return points


def fmt(x,lang,digits=1):
    s = f"{x:,.{digits}f}"
    return s if lang == "en" else s.replace(","," ").replace(".",",")


def label(s,lang,compact=False):
    if s == 1048576: return "1M" if compact else ("1 MiB" if lang=="en" else "1 Mio")
    if s >= 1024: return str(s//1024) + ("K" if compact else " KiB" if lang=="en" else " Kio")
    return str(s) + ("" if compact else " B" if lang=="en" else " o")


def rate(points,size,mode):
    return median(points[i,size,mode][0] for i in range(1,5))


def finish(fig,name,lang):
    path = ROOT / f"docs/charts/slow-{name}-{lang}.svg"
    fig.savefig(path,format="svg",metadata={"Date":None},facecolor="white")
    path.write_text("\n".join(line.rstrip() for line in path.read_text().splitlines())+"\n")
    plt.close(fig)


def throughput_plot(points,lang):
    fr = lang == "fr"
    fig,ax = plt.subplots(figsize=(10.8,4.8))
    fig.subplots_adjust(left=.09,right=.96,top=.77,bottom=.25)
    fig.text(.03,.91,"Débit avec une tâche en retard" if fr else "Throughput with a delayed reader",
             fontsize=19,weight="bold")
    fig.text(.03,.837,"Milliers de messages terminés/s · transport identique · médiane de quatre JVM par point" if fr else
             "Thousand completed messages/s · same transport · median of four JVM forks per point",
             fontsize=10,color="#48646c")
    for m in ORDER:
        ax.plot(SIZES,[rate(points,s,m)/1000 for s in SIZES],color=COLORS[m],marker=MARKERS[m],
                linestyle=LINES[m],markersize=4,linewidth=2 if m=="tracked" else 1.55,
                alpha=.98,label=NAMES[lang][m],zorder=4 if m=="tracked" else 3)
    ax.set_xscale("log",base=2)
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v,_:fmt(v,lang,0)))
    ax.set_xticks(SIZES,[label(s,lang,True) for s in SIZES])
    ax.minorticks_off()
    ax.grid(axis="y",color="#d9e4e5")
    ax.tick_params(length=0,pad=6)
    ax.set_xlabel("Taille utile (K = Kio, M = Mio) · échelles logarithmiques" if fr else
                  "Payload size (K = KiB, M = MiB) · logarithmic axes",labelpad=8)
    ax.legend(loc="upper center",bbox_to_anchor=(.5,-.28),ncol=5,frameon=False,fontsize=9,columnspacing=1.7)
    finish(fig,"throughput",lang)


def large_plot(points, lang):
    fr = lang == "fr"
    fig, axes = plt.subplots(2, 2, figsize=(12, 6.65))
    fig.subplots_adjust(left=.135, right=.91, top=.765, bottom=.13, wspace=.86, hspace=.66)
    fig.text(.03, .94, "Débit mesuré sur les grandes trames" if fr else "Measured throughput for large frames",
             fontsize=20, weight="bold")
    fig.text(.03, .883, "Messages terminés par seconde · médiane de quatre JVM par variante" if fr else
             "Completed messages per second · median of four JVM forks per implementation",
             fontsize=12, color="#48646c")

    for ax, size in zip(axes.flat, LARGE):
        values = [rate(points, size, mode) for mode in ORDER]
        reference = rate(points, size, "tracked")
        peak = max(values)
        decade = 10 ** math.floor(math.log10(peak))
        limit = next(multiplier * decade for multiplier in (1, 2, 2.5, 5, 10) if multiplier * decade >= peak)
        ax.set_xlim(0, limit)
        ax.set_ylim(len(ORDER) - .5, -.5)
        ax.set_yticks(range(len(ORDER)), [NAMES[lang][mode] for mode in ORDER])
        ax.set_xticks([0, limit / 2, limit], [fmt(x, lang, 0) for x in (0, limit / 2, limit)])
        ax.set_axisbelow(True)
        ax.grid(axis="x", color="#dbe5e7", lw=.8)
        ax.tick_params(axis="both", length=0, pad=6)
        ax.tick_params(axis="x", labelsize=9)
        ax.set_title(label(size, lang), loc="left", fontweight="bold", fontsize=14, pad=9)
        ax.text(1.22, 1.075, "Écart" if fr else "Diff.", transform=ax.transAxes, ha="right",
                fontsize=10, color="#48646c")
        bars = ax.barh(range(len(ORDER)), values, height=.74, color=[COLORS[m] for m in ORDER])
        for bar, value, mode in zip(bars, values, ORDER):
            y = bar.get_y() + bar.get_height() / 2
            ax.annotate(fmt(value, lang, 0), (value, y), xytext=(-5, 0), textcoords="offset points",
                        ha="right", va="center", fontsize=11, weight="bold", color="white")
            delta = 100 * (value / reference - 1)
            percent = ("+" if delta > 0 else "") + fmt(delta, lang, 1) + (" %" if fr else "%")
            if mode == "tracked":
                percent = "réf." if fr else "ref."
            ax.text(1.22, y, percent,
                    transform=ax.get_yaxis_transform(), ha="right", va="center", fontsize=10)
    fig.text(.03, .035, "Écart entre médianes par rapport à RefTracker · échelle propre à chaque taille, depuis zéro" if fr else
             "Differences compare medians with RefTracker · each size has its own scale starting at zero",
             fontsize=10, color="#48646c")
    finish(fig, "large", lang)


def tables(points,lang):
    head = ["Charge utile" if lang=="fr" else "Payload"]+[NAMES[lang][m] for m in ORDER]
    lines = ["| "+" | ".join(head)+" |", "|---|"+"---:|"*len(ORDER)]
    alloc = lines.copy()
    for s in SIZES:
        vals=[fmt(rate(points,s,m)/1000,lang,2) for m in ORDER]
        lines.append("| "+" | ".join([label(s,lang),*vals])+" |")
        vs=[median(points[i,s,m][1] for i in range(1,5)) for m in ORDER]
        alloc.append("| "+" | ".join([label(s,lang),*[fmt(x,lang,1) for x in vs]])+" |")
    return "\n".join(lines),"\n".join(alloc)


def main():
    points=observations()
    for lang in ("en","fr"):
        throughput_plot(points,lang)
        large_plot(points,lang)
        speed,alloc=tables(points,lang)
        doc=(ROOT/f"benchmarks/async.{lang}.in").read_text().replace("{{SPEED}}",speed).replace("{{ALLOC}}",alloc)
        (ROOT/("docs/async-handoff.md" if lang=="en" else "docs/async-handoff.fr.md")).write_text(doc)


if __name__=="__main__":
    main()
