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
from slow import MODES, SIZES

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "benchmarks/results-slow"
GROUPS = (
    ("small", SIZES[:4], "Throughput for 64 B to 1 KiB payloads", "Débit pour des données de 64 octets à 1 Kio"),
    ("medium", SIZES[4:8], "Throughput for 4 to 64 KiB payloads", "Débit pour des données de 4 à 64 Kio"),
    ("large", SIZES[8:], "Throughput for 128 KiB to 1 MiB payloads", "Débit pour des données de 128 Kio à 1 Mio"),
)
COLORS = {"tracked":"#0c7065", "netty":"#5163a5", "gc":"#a34f27", "copy":"#ae4281", "pooledCopy":"#507734"}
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


def label(size, lang):
    if size == 1048576: return "1 MiB" if lang == "en" else "1 Mio"
    if size >= 1024: return str(size // 1024) + (" KiB" if lang == "en" else " Kio")
    return str(size) + (" B" if lang == "en" else " o")


def rate(points,size,mode):
    return median(points[i,size,mode][0] for i in range(1,5))


def finish(fig,name,lang):
    path = ROOT / f"docs/charts/slow-{name}-{lang}.svg"
    fig.savefig(path,format="svg",metadata={"Date":None},facecolor="white")
    path.write_text("\n".join(line.rstrip() for line in path.read_text().splitlines())+"\n")
    plt.close(fig)


def throughput_bars(points, lang, name, sizes, title):
    fr = lang == "fr"
    fig, axes = plt.subplots(2, 2, figsize=(12, 6.65))
    fig.subplots_adjust(left=.135, right=.91, top=.765, bottom=.13, wspace=.86, hspace=.66)
    fig.text(.03, .94, title,
             fontsize=20, weight="bold")
    fig.text(.03, .883, "Messages terminés par seconde · médiane de quatre JVM par variante" if fr else
             "Completed messages per second · median of four JVM forks per implementation",
             fontsize=12, color="#48646c")

    for ax, size in zip(axes.flat, sizes):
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
    finish(fig, name, lang)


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


def allocation_tables(lang):
    fr = lang == "fr"
    with (RESULTS/"gc-windows.csv").open() as file:
        windows = list(csv.DictReader(file))
    with (RESULTS/"text-fanout.csv").open() as file:
        text = list(csv.DictReader(file))

    def trials(rows, **criteria):
        matches = [row for row in rows if all(row[key] == str(value) for key, value in criteria.items())]
        assert sorted(int(row["round"]) for row in matches) == [1, 2, 3, 4]
        return matches

    def typical(rows, field):
        return median(float(row[field]) for row in rows)

    g = ["| Charge utile | Tas | Mode | Messages/s | p99 du lot (ms) | Lots avec pause | Temps écoulé en pause¹ |" if fr else
         "| Payload | Heap | Mode | Messages/s | Batch p99 (ms) | Batches with a pause | Elapsed time in pauses¹ |",
         "|---|---:|---|---:|---:|---:|---:|"]
    for size in (1024, 524288):
        for heap in (64, 256):
            for mode in ("tracked", "gc"):
                group = trials(windows, bytes=size, heap_mib=heap, mode=mode)
                affected = 100 * sum(int(x["paused_windows"]) for x in group) / sum(int(x["windows"]) for x in group)
                paused = 100 * sum(int(x["pause_overlap_ns"]) for x in group) / sum(int(x["elapsed_ns"]) for x in group)
                values = [label(size, lang), str(heap) + (" Mio" if fr else " MiB"), NAMES[lang][mode],
                          fmt(typical(group, "messages_per_s"), lang, 0), fmt(typical(group, "p99_ns") / 1e6, lang, 3),
                          fmt(affected, lang, 2) + " %", fmt(paused, lang, 2) + " %"]
                g.append("| " + " | ".join(values) + " |")

    t = ["| Corps (caractères) | Construction et partage | Messages/s | Octets alloués/message | Collectes G1 par JVM² |" if fr else
         "| Body (characters) | Formatting and sharing | Messages/s | Allocated B/message | G1 collections per fork² |",
         "|---:|---|---:|---:|---:|"]
    modes = (("pooledBuilder", "RefTracker + builder"), ("scratchString", "Builder local → String" if fr else "Local builder → String"),
             ("concat", "String (+)"), ("freshBuilder", "Builder neuf partagé" if fr else "Fresh shared builder"),
             ("slotBuilder", "Builder par case" if fr else "Builder per slot"))
    for size in (32, 1024, 16384):
        for mode, name in modes:
            group = trials(text, body_chars=size, mode=mode)
            counts = [int(float(x["collections"])) for x in group]
            values = [fmt(size, lang, 0), name, fmt(typical(group, "messages_per_s"), lang, 0),
                      fmt(typical(group, "bytes_per_message"), lang, 2),
                      str(min(counts)) if min(counts) == max(counts) else f"{min(counts)}–{max(counts)}"]
            t.append("| " + " | ".join(values) + " |")
    return "\n".join(g), "\n".join(t)


def sustained_table(lang):
    with (RESULTS/"sustained/intervals.csv").open() as file:
        intervals = list(csv.DictReader(file))
    fr = lang == "fr"
    table = ["| Chemin mesuré | Messages/s (A / B) | Allocation (Mio/s) | Pauses G1 (A / B) | Temps en pause | Full GC |" if fr else
             "| Measured path | Messages/s (A / B) | Allocation (MiB/s) | G1 pauses (A / B) | Time paused | Full GC |",
             "|---|---:|---:|---:|---:|---:|"]
    modes = (("tracked", "Instances · RefTracker" if fr else "Instances · RefTracker"),
             ("gc", "Instances neuves" if fr else "Fresh instances"),
             ("pooledBuilder", "Texte · RefTracker" if fr else "Text · RefTracker"),
             ("scratchString", "Builder local → String" if fr else "Local builder → String"))
    assert len(intervals) == 48
    for mode, name in modes:
        rates, pauses = [], []
        rows = [r for r in intervals if r["mode"] == mode]
        for rnd in (1, 2):
            trial = [r for r in rows if int(r["round"]) == rnd]
            assert [int(r["interval"]) for r in trial] == list(range(1, 7))
            seconds = sum(int(r["elapsed_ns"]) for r in trial) / 1e9
            rates.append(fmt(sum(int(r["messages"]) for r in trial) / seconds, lang, 0))
            pauses.append(fmt(sum(int(r["pauses"]) for r in trial), lang, 0))
        seconds = sum(int(r["elapsed_ns"]) for r in rows) / 1e9
        mib = sum(int(r["allocated_bytes"]) for r in rows) / (2**20 * seconds)
        percent = sum(float(r["pause_ms"]) for r in rows) / (10 * seconds)
        full = sum(int(r["full_pauses"]) for r in rows)
        allocation = "<" + fmt(.001, lang, 3) if 0 < mib < .001 else fmt(mib, lang, 3)
        table.append("| " + " | ".join((name, " / ".join(rates), allocation, " / ".join(pauses),
                                         fmt(percent, lang, 2) + " %", str(full))) + " |")
    return "\n".join(table)


def main():
    points=observations()
    for lang in ("en","fr"):
        for name, sizes, english, french in GROUPS:
            throughput_bars(points, lang, name, sizes, french if lang == "fr" else english)
        speed,alloc=tables(points,lang)
        doc=(ROOT/f"benchmarks/async.{lang}.in").read_text().replace("{{SPEED}}",speed).replace("{{ALLOC}}",alloc)
        windows, text = allocation_tables(lang)
        doc = doc.replace("{{GC_WINDOWS}}", windows).replace("{{TEXT_FANOUT}}", text)
        doc = doc.replace("{{SUSTAINED}}", sustained_table(lang))
        (ROOT/("docs/async-handoff.md" if lang=="en" else "docs/async-handoff.fr.md")).write_text(doc)


if __name__=="__main__":
    main()
