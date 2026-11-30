"""Regenerate bilingual figures and tables from the recorded JVM observations."""
import csv
import json
from pathlib import Path
from statistics import median, mean
import math
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import FancyBboxPatch

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"
DOCS = ROOT / "docs"
CHARTS = DOCS / "charts"
SIZES = (64, 256, 512, 1024, 4096, 16384, 32768, 65536)
RING_MODES = ("native", "tracked", "monitor", "netty", "jetty", "gc")
MEM_MODES = ("RING", "REFTRACKER", "REFTRACKER_ID", "SYNCHRONIZED", "NETTY", "JETTY", "COMMONS", "GC")
NAMES = dict(native="Disruptor", tracked="RefTracker", monitor="synchronized", netty="Netty",
             jetty="Jetty", gc="GC", RING="Disruptor", REFTRACKER="RefTracker",
             REFTRACKER_ID="RefTracker + id", SYNCHRONIZED="synchronized",
             NETTY="Netty", JETTY="Jetty", COMMONS="Commons Pool", GC="GC")
mpl.rcParams.update({"font.family": "DejaVu Sans", "svg.fonttype": "none", "svg.hashsalt": "RefTracker",
                     "axes.spines.top": False, "axes.spines.right": False})
INK = "#162e39"
MUTED = "#47616b"

def read_csv(path):
    with path.open(newline="") as file:
        return list(csv.DictReader(file))

def ring_results():
    rows = {}
    folder = BENCH / "results-ring"
    for r in read_csv(folder / "forks.csv"):
        i, size, mode = int(r["round"]), int(r["bytes"]), r["mode"]
        key = i, size, mode
        assert key not in rows
        data, = json.loads((folder / f"{i}-{size}-{mode}.json").read_text())
        observations, = data["primaryMetric"]["rawData"]
        alloc = data["secondaryMetrics"]["gc.alloc.rate.norm"]["score"]
        speed = mean(observations) / 1e6
        assert math.isclose(float(r["M_messages_s"]), speed)
        assert math.isclose(float(r["bytes_allocated_per_message"]), alloc)
        assert data["params"] == {"size": str(size), "mode": mode} and len(observations) == 5
        rows[key] = speed, alloc
    assert set(rows) == {(i,s,m) for i in range(1,5) for s in SIZES for m in RING_MODES}
    return [{(m,s): median(rows[i,s,m][k] for i in range(1,5))
             for m in RING_MODES for s in SIZES} for k in (0,1)]

def comparison(fr):
    rows = read_csv(BENCH / "results-ring/forks.csv")
    data = {(int(r["round"]), int(r["bytes"]),r["mode"]): float(r["M_messages_s"]) for r in rows}
    headers = (["Charge","Écart médian apparié","Étendue des écarts","Rondes devant"]
               if fr else ["Payload","Paired median difference","Range of differences","Rounds ahead"])
    table = ["| " + " | ".join(headers) + " |","|---|---:|---:|---:|"]
    for size in SIZES:
        deltas = [100 * (data[i,size,"tracked"] / data[i,size,"native"] - 1) for i in range(1,5)]
        fmt = lambda v: ("+" if v > 0 else "") + number(v,fr,1) + "%"
        bounds = fmt(min(deltas)) + " … " + fmt(max(deltas))
        table.append(f"| {label(size,fr)} | {fmt(median(deltas))} | {bounds} | {sum(v>0 for v in deltas)}/4 |")
    return "\n".join(table)


def memory_results():
    rows = {}
    for r in read_csv(BENCH / "results-memory" / "forks.csv"):
        i, s, m, phase = int(r["round"]), int(r["payload_bytes"]), r["mode"], r["phase"]
        assert int(r["frames"]) == min(16384, (64 << 20) // s)
        key = i,s,m,phase
        assert key not in rows
        rows[key] = int(r["heap_bytes"]), int(r["rss_kib"])
    assert set(rows) == {(i,s,m,p) for i in range(1,4) for s in SIZES for m in MEM_MODES
                          for p in ("baseline","active","idle")}
    def extract(m,s,phase,metric):
        if metric == "heap":
            return median((rows[i,s,m,phase][0] - rows[i,s,m,"baseline"][0]) / 2**20 for i in range(1,4))
        return median(rows[i,s,m,phase][1] / 1024 for i in range(1,4))
    return {(phase,metric): {(m,s): extract(m,s,phase,metric) for m in MEM_MODES for s in SIZES}
            for phase in ("active","idle") for metric in ("heap","rss")}

def label(size,fr):
    unit = ("o" if fr else "B") if size < 1024 else ("Kio" if fr else "KiB")
    return f"{size if size < 1024 else size//1024} {unit}"

def number(v,fr,digits=2):
    value = f"{v:.{digits}f}"
    return value.replace(".",",") if fr else value

def save(fig,name,lang):
    fig.savefig(CHARTS/f"{name}-{lang}.svg", format="svg", metadata={"Date":None},
                facecolor="white", bbox_inches=None)
    plt.close(fig)

def matrix(values,modes,lang,name,title,subtitle,footer,scale,precision):
    fr = lang == "fr"
    height = 2.12 + len(modes)*0.43
    fig = plt.figure(figsize=(11.8,height))
    ax = fig.add_axes([0.015,0.13,0.974,0.70])
    ax.set_xlim(-1.90,8.02); ax.set_ylim(-0.40,len(modes)+0.5); ax.axis("off")
    fig.text(.026,.925,title,fontsize=19,fontweight="bold",color=INK,va="center")
    fig.text(.026,.838,subtitle,fontsize=10,color=MUTED)
    palette = LinearSegmentedColormap.from_list("sea", ["#edf4f5","#bedfdf","#78bcb7","#297f80","#124951"])
    for j,size in enumerate(SIZES):
        ax.text(j+.49,len(modes)+.15,label(size,fr),ha="center",va="center",fontsize=9,color=MUTED)
    for i,m in enumerate(modes):
        y = len(modes)-1-i
        ax.text(-1.79,y+.46,NAMES[m],va="center",fontsize=11,color=INK,
                fontweight="bold" if m in ("REFTRACKER","tracked") else "normal")
        for j,size in enumerate(SIZES):
            value=values[m,size]
            tone=max(0.0,min(1.0,scale(m,size)))
            color=palette(tone)
            ax.add_patch(FancyBboxPatch((j+.03,y+.065),.92,.80,boxstyle="round,pad=0.012,rounding_size=0.10",
                                        linewidth=0,facecolor=color))
            ax.text(j+.49,y+.465,number(value,fr,precision(value)),ha="center",va="center",
                    fontsize=10,fontweight="bold",color="white" if tone>.67 else INK)
    fig.text(.026,.065,footer,fontsize=9,color=MUTED)
    save(fig,name,lang)

def rss_plot(mem,lang):
    fr=lang=="fr"
    fig,axes=plt.subplots(1,2,figsize=(11.8,5.0),sharey=True)
    fig.subplots_adjust(left=.175,right=.96,top=.75,bottom=.21,wspace=.14)
    maximum=max(mem[phase,"rss"][m,s] for phase in ("active","idle") for m in MEM_MODES for s in (64,4096))
    for ax,s in zip(axes,(64,4096)):
        ax.set_title(label(s,fr),loc="left",fontweight="bold",color=INK,fontsize=12)
        for i,m in enumerate(MEM_MODES):
            y=len(MEM_MODES)-1-i
            a,b=(mem[phase,"rss"][m,s] for phase in ("active","idle"))
            ax.plot([a,b],[y,y],lw=2.5,color="#9eb5bf")
            ax.scatter(a,y+.055,s=45,marker="o",color="#147d77",zorder=3)
            ax.scatter(b,y-.055,s=43,marker="D",color="#c46733",zorder=3)
        ax.set_xlim(0,maximum*1.07);ax.set_ylim(-.6,len(MEM_MODES)-.4)
        ax.grid(axis="x",color="#dce8ea",lw=.6);ax.set_axisbelow(True)
        ax.spines[['left','bottom']].set_visible(False)
        ax.tick_params(length=0,labelsize=9,colors=MUTED,pad=5)
        ax.set_xlabel("Mio" if fr else "MiB",color=MUTED)
    axes[0].set_yticks(list(range(len(MEM_MODES))),[NAMES[m] for m in reversed(MEM_MODES)])
    fig.text(.027,.935,"RAM résidente de la JVM" if fr else "Resident memory of the JVM",fontsize=19,fontweight="bold",color=INK)
    fig.text(.027,.863,("16 384 instances · médiane de trois JVM · RSS du processus entier" if fr else
                        "16,384 instances · median of three JVMs · absolute RSS for the whole process"),fontsize=10,color=MUTED)
    fig.text(.16,.077,"●   En cours" if fr else "●   Checked out",color="#147d77",fontsize=10)
    fig.text(.39,.077,"◆   Après restitution" if fr else "◆   After return",color="#a75026",fontsize=10)
    save(fig,"rss",lang)

def table(vals,modes,fr,precision):
    lines=["| "+("Solution" if fr else "Mode")+" | "+" | ".join(label(s,fr) for s in SIZES)+" |",
           "|---|"+"---:|"*len(SIZES)]
    for m in modes:
        lines.append("| "+NAMES[m]+" | "+" | ".join(number(vals[m,s],fr,precision(vals[m,s])) for s in SIZES)+" |")
    return "\n".join(lines)

def main():
    speed,alloc=ring_results()
    mem=memory_results()
    for lang in ("en","fr"):
        fr=lang=="fr"
        matrix(speed,RING_MODES,lang,"throughput", "Débit de bout en bout" if fr else "End-to-end throughput",
               "Millions de messages/s · chaque octet est lu par trois threads" if fr else
               "Million messages/s · every byte read by each of three threads",
               "Teinte par colonne : plus foncé = plus rapide à cette taille. Médiane de quatre JVM." if fr else
               "Within each column, darker cells are faster for that size. Median of four JVMs.",
               lambda m,s:speed[m,s]/max(speed[k,s] for k in RING_MODES),lambda v:3 if v<1 else 2)
        heap=mem["idle","heap"]
        matrix(heap,MEM_MODES,lang,"memory","Tas conservé après restitution" if fr else "Heap retained after all returns",
               "Mio au-dessus du tas de départ · après collecte complète" if fr else
               "MiB above the warmed baseline · after full GC",
               "16 384 instances jusqu’à 4 Kio, puis 4 096 / 2 048 / 1 024. Plus foncé = plus de mémoire dans la colonne." if fr else
               "16,384 instances through 4 KiB, then 4,096 / 2,048 / 1,024. Darker cells use more heap within that size.",
               lambda m,s:heap[m,s]/max(heap[k,s] for k in MEM_MODES),lambda v:2)
        rss_plot(mem,lang)
        template=(BENCH/("methods.fr.in" if fr else "methods.en.in")).read_text()
        displays={"PAIRED":comparison(fr), "SPEED":table(speed,RING_MODES,fr,lambda v:3 if v<1 else 2),
                  "ALLOC":table(alloc,RING_MODES,fr,lambda v:2 if v>=1 else 3)}
        for phase in ("active","idle"):
            for metric in ("heap","rss"):
                displays[phase.upper()+"_"+metric.upper()]=table(mem[phase,metric],MEM_MODES,fr,lambda v:2)
        for marker,content in displays.items():
            template=template.replace("{{"+marker+"}}",content)
        (DOCS/("benchmarks.fr.md" if fr else "benchmarks.md")).write_text(template)

if __name__=="__main__":
    main()
