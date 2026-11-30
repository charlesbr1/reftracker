"""Generate ranked English and French reports from the complete M4 campaign."""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
import gzip
import hashlib
from itertools import product
import json
from math import isclose, isfinite
import os
from pathlib import Path
import re
from statistics import mean, median

import matplotlib as mpl

mpl.use('Agg')
from matplotlib import pyplot as plt
from matplotlib.ticker import FuncFormatter

from m4_campaign import STAGES

ROOT = Path(__file__).resolve().parents[1]
RING_SIZES = (64, 256, 512, 1024, 4096, 16384, 32768, 65536)
ASYNC_SIZES = RING_SIZES + (131072, 262144, 524288, 1048576)
RING_MODES = ('native', 'tracked', 'monitor', 'netty', 'jetty', 'gc')
MEMORY_MODES = ('RING', 'REFTRACKER', 'REFTRACKER_ID', 'SYNCHRONIZED', 'NETTY', 'JETTY', 'COMMONS', 'GC')
ASYNC_MODES = ('tracked', 'netty', 'copy', 'pooledCopy', 'gc')
TEXT_MODES = ('pooledBuilder', 'scratchString', 'concat', 'freshBuilder', 'slotBuilder')
ID_MODES = ('sameString', 'equalString', 'decimalString', 'primitiveLong', 'boxedLong')
FULL_CASES = (('G1', 64, 128), ('G1', 64, 0), ('G1', 32, 0), ('Serial', 32, 0))
HISTORICAL_MODES = ('SANS_WORKER', 'AVEC_WORKER', 'MAIL_2017', 'NETTY', 'NEUF_GC', 'BARRIERE')

MiB = 2**20
Text = tuple[str, str]

NAMES: dict[str, Text] = {
    'native': ('Disruptor', 'Disruptor'), 'tracked': ('RefTracker', 'RefTracker'),
    'monitor': ('synchronized', 'synchronized'), 'netty': ('Netty', 'Netty'), 'jetty': ('Jetty', 'Jetty'),
    'gc': ('Fresh + GC', 'Neuf + GC'), 'RING': ('Disruptor', 'Disruptor'),
    'REFTRACKER': ('RefTracker', 'RefTracker'), 'REFTRACKER_ID': ('RefTracker + ID', 'RefTracker + ID'),
    'SYNCHRONIZED': ('synchronized', 'synchronized'), 'NETTY': ('Netty', 'Netty'), 'JETTY': ('Jetty', 'Jetty'),
    'COMMONS': ('Commons Pool', 'Commons Pool'), 'GC': ('Fresh + GC', 'Neuf + GC'),
    'copy': ('Fresh copy', 'Copie neuve'), 'pooledCopy': ('Pooled copy', 'Copie réutilisée'),
    'pooledBuilder': ('RefTracker + builder', 'RefTracker + builder'),
    'scratchString': ('Local builder → String', 'Builder local → String'),
    'concat': ('String (+)', 'String (+)'), 'freshBuilder': ('Fresh shared builder', 'Builder neuf partagé'),
    'slotBuilder': ('Builder per slot', 'Builder par case'),
    'sameString': ('RefTracker · same String', 'RefTracker · même String'),
    'equalString': ('RefTracker · equal String', 'RefTracker · String égale'),
    'decimalString': ('RefTracker · formatted String', 'RefTracker · String formatée'),
    'primitiveLong': ('RefTracker · primitive long', 'RefTracker · long primitif'),
    'boxedLong': ('Boxed Long', 'Long encapsulé'),
    'SANS_WORKER': ('RefTracker', 'RefTracker'), 'AVEC_WORKER': ('Earlier registered worker', 'Ancien worker inscrit'),
    'MAIL_2017': ('2017 implementation', 'Implémentation 2017'),
    'NEUF_GC': ('Fresh + GC', 'Neuf + GC'), 'BARRIERE': ('Batch barrier', 'Barrière par lot'),
}


@dataclass(frozen=True)
class Column:
    heading: Text
    decimals: int
    descending: bool = False


@dataclass(frozen=True)
class Estimate:
    median: float
    minimum: float
    maximum: float

    @staticmethod
    def from_samples(samples):
        values = list(samples)
        if not values or not all(isfinite(x) for x in values):
            raise ValueError(f'invalid numeric sample {values}')
        return Estimate(median(values), min(values), max(values))


@dataclass(frozen=True)
class Result:
    mode: str
    values: tuple[Estimate, ...]


@dataclass(frozen=True)
class Panel:
    title: Text
    results: tuple[Result, ...]


@dataclass(frozen=True)
class Section:
    slug: str
    title: Text
    note: Text
    columns: tuple[Column, ...]
    panels: tuple[Panel, ...]
    files: tuple[str, ...]


VOLUME = Column(('Messages/s', 'Messages/s'), 0, True)
MEGA_VOLUME = Column(('Million messages/s', 'Millions de messages/s'), 3, True)
PAIR_RATE = Column(('Million pairs/s', 'Millions de couples/s'), 2, True)
ALLOCATION = Column(('Allocated B/message', 'Octets alloués/message'), 3)
GC_PAUSES = Column(('GC pauses', 'Pauses GC'), 0)
HEAP = Column(('Heap MiB', 'Tas en Mio'), 3)
RSS = Column(('RSS MiB', 'RSS en Mio'), 2)
COLS_TIME = Column(('Time paused %', 'Temps en pause %'), 3)


def require(valid, message):
    if not valid:
        raise ValueError(message)


def read_csv(root, relative):
    with (root / relative).open(encoding='utf-8', newline='') as src:
        rows = list(csv.DictReader(src))
    require(rows, f'{relative} has no data')
    return rows


def index(rows, names, expected, label):
    result = {}
    for row in rows:
        key = tuple(convert(row[name]) for name, convert in names)
        require(key not in result, f'{label}: duplicate {key}')
        result[key] = row
    actual = set(result)
    require(actual == expected, f'{label}: missing {sorted(expected - actual)}, unexpected {sorted(actual - expected)}')
    return result


def matrix(root, relative, names, domains):
    return index(read_csv(root, relative), names, set(product(*domains)), relative)


def payload(size: int) -> Text:
    if size >= MiB:
        return f'{size // MiB} MiB', f'{size // MiB} Mio'
    if size >= 1024:
        return f'{size // 1024} KiB', f'{size // 1024} Kio'
    return f'{size} B', f'{size} o'


def columns(prefix: Text, choice: Text) -> Text:
    return tuple(f'{p} · {c}' for p, c in zip(prefix, choice))


def result(mode, *metrics):
    return Result(mode, tuple(Estimate.from_samples(sample) for sample in metrics))


def ranked(modes, calculator, reverse):
    direction = -1 if reverse else 1
    return tuple(sorted((calculator(mode) for mode in modes),
                        key=lambda item: (direction * item.values[0].median, item.mode)))


def panels(scenarios, modes, title, calculator, first):
    return tuple(Panel(title(scenario), ranked(modes, lambda mode: calculator(scenario, mode), first.descending))
                 for scenario in scenarios)


def number_list(rows, field, factor=1):
    return [float(row[field]) * factor for row in rows]


def validate_jmh(data, row, params, rounds, speed, allocation, label, scale=1):
    values, = data['primaryMetric']['rawData']
    require(data['params'] == params and len(values) == rounds and min(values) > 0, f'{label}: wrong JMH setup')
    require(data['primaryMetric']['scoreUnit'] == 'ops/s', f'{label}: unexpected JMH unit')
    require(isclose(mean(values) * scale, float(row[speed])), f'{label}: throughput differs from raw JSON')
    sample = data['secondaryMetrics']['gc.alloc.rate.norm']
    require(sample['scoreUnit'] == 'B/op' and isclose(sample['score'], float(row[allocation])),
            f'{label}: allocation differs from raw JSON')


def fanout_sections(root):
    relative = 'results-ring/forks.csv'
    rounds = range(1, 5)
    data = matrix(root, relative, (('round', int), ('bytes', int), ('mode', str)), (rounds, RING_SIZES, RING_MODES))
    speed, alloc = 'M_messages_s', 'bytes_allocated_per_message'
    for (round_no, size, mode), row in data.items():
        trial = f'results-ring/{round_no}-{size}-{mode}.json'
        record, = json.loads((root / trial).read_text())
        require(record['benchmark'] == 'bench.RingFanout.publish', f'{trial}: wrong JMH benchmark')
        validate_jmh(record, row, {'size': str(size), 'mode': mode}, 5, speed, alloc, trial, 1e-6)

    def measure(size, mode, names):
        group = [data[i, size, mode] for i in rounds]
        return result(mode, *(number_list(group, name) for name in names))

    note = ('One producer and three readers. Every reader scans the full payload inside the Disruptor ring. Four JVMs per cell.',
            'Un producteur et trois lecteurs. Chacun parcourt toute la charge utile dans l’anneau Disruptor. Quatre JVM par cas.')
    for slug, title, names, cols in (
        ('fanout-throughput', ('Fixed fan-out throughput', 'Débit en diffusion fixe'), (speed, alloc), (MEGA_VOLUME, ALLOCATION)),
        ('fanout-allocation', ('Fixed fan-out allocations', 'Allocations en diffusion fixe'), (alloc,), (ALLOCATION,)),
    ):
        yield Section(slug, title, note, cols, panels(RING_SIZES, RING_MODES, payload,
                      lambda size, mode: measure(size, mode, names), cols[0]), (relative,))


def memory_sections(root, asynchronous):
    rounds = range(1, 4)
    phases = ('backlog', 'idle') if asynchronous else ('baseline', 'active', 'idle')
    sizes = ASYNC_SIZES if asynchronous else RING_SIZES
    modes = ASYNC_MODES if asynchronous else MEMORY_MODES
    relative = 'results-slow/memory.csv' if asynchronous else 'results-memory/forks.csv'
    data = matrix(root, relative, (('round', int), ('payload_bytes', int), ('mode', str), ('phase', str)),
                  (rounds, sizes, modes, phases))
    if asynchronous:
        sample = 'results-slow/memory-1m.csv'
        subset = matrix(root, sample, (('round', int), ('payload_bytes', int), ('mode', str), ('phase', str)),
                        (rounds, (MiB,), modes, phases))
        require(all(subset[key] == data[key] for key in subset), f'{sample}: differs from full memory campaign')
    else:
        for (_, size, _, _), row in data.items():
            require(int(row['frames']) == min(16384, (64 * MiB) // size), 'wrong pool capacity in memory campaign')

    def measure(case, mode, is_heap):
        size, phase = case
        if is_heap:
            values = [int(data[i, size, mode, phase]['heap_bytes']) for i in rounds]
            if not asynchronous:
                values = [value - int(data[i, size, mode, 'baseline']['heap_bytes']) for i, value in zip(rounds, values)]
            return result(mode, [value / MiB for value in values])
        return result(mode, [int(data[i, size, mode, phase]['rss_kib']) / 1024 for i in rounds])

    phase_names = {key: label for key, label in (
        ('active', ('Checked out', 'En cours')), ('backlog', ('16 held tasks', '16 tâches retenues')),
        ('idle', ('After return', 'Après restitution')),
    )}
    scenarios = list(product(sizes, phases[-2:]))
    note = (('Absolute occupied heap and process RSS with 16 held tasks and after completion. Three JVMs per cell.',
             'Tas occupé absolu et RSS du processus avec 16 tâches retenues puis après leur fin. Trois JVM par cas.')
            if asynchronous else
            ('Heap subtracts each JVM’s warmed baseline. RSS is absolute. Three JVMs per cell and three full collections before each snapshot.',
             'Le tas est mesuré par rapport au point de départ de chaque JVM échauffée. Le RSS est absolu. Trois JVM par cas et trois collectes complètes avant chaque relevé.'))
    prefix = 'async' if asynchronous else 'stock'
    for metric, title, column in (
        ('heap', ('Asynchronous handoff heap', 'Tas en transfert asynchrone') if asynchronous else
         ('Live heap by pool strategy', 'Tas occupé selon le pool'), HEAP),
        ('rss', ('Asynchronous handoff RSS', 'RSS en transfert asynchrone') if asynchronous else
         ('Process RSS by pool strategy', 'RSS du processus selon le pool'), RSS),
    ):
        yield Section(f'{prefix}-{metric}', title, note, (column,),
                      panels(scenarios, modes, lambda case: columns(payload(case[0]), phase_names[case[1]]),
                             lambda case, mode: measure(case, mode, metric == 'heap'), column), (relative,))


def async_sections(root):
    relative = 'results-slow/forks.csv'
    raw = 'results-slow/jmh.jsonl.gz'
    rounds = range(1, 5)
    data = matrix(root, relative, (('round', int), ('payload_bytes', int), ('mode', str)),
                  (rounds, ASYNC_SIZES, ASYNC_MODES))
    speed, alloc = 'messages_per_second', 'allocated_bytes_per_message'
    raw_keys = set()
    with gzip.open(root / raw, 'rt', encoding='utf-8') as src:
        for line in src:
            record = json.loads(line)
            trial = record['jmh']
            params = trial['params']
            key = int(record['round']), int(params['bytes']), params['implementation']
            require(key not in raw_keys and key in data, f'{raw}: unexpected or duplicate key {key}')
            require(trial['benchmark'] == 'bench.SlowHandoff.handoff', f'{raw}: wrong JMH benchmark')
            validate_jmh(trial, data[key], {'bytes': str(key[1]), 'implementation': key[2]}, 4, speed, alloc, raw)
            raw_keys.add(key)
    require(raw_keys == set(data), f'{raw}: incomplete observations')

    def measure(size, mode):
        group = [data[i, size, mode] for i in rounds]
        return result(mode, number_list(group, speed), number_list(group, alloc))

    note = ('One producer, one relay and one delayed reader. Each batch contains a read after ring-slot reuse. Four JVMs per cell.',
            'Un producteur, un relais et un lecteur retardé. Chaque lot vérifie une lecture après réemploi de sa case. Quatre JVM par cas.')
    for slug, sizes, title in (
        ('small', ASYNC_SIZES[:4], ('Asynchronous handoff from 64 B to 1 KiB', 'Transfert asynchrone de 64 o à 1 Kio')),
        ('medium', ASYNC_SIZES[4:8], ('Asynchronous handoff from 4 to 64 KiB', 'Transfert asynchrone de 4 à 64 Kio')),
        ('large', ASYNC_SIZES[8:], ('Asynchronous handoff from 128 KiB to 1 MiB', 'Transfert asynchrone de 128 Kio à 1 Mio')),
    ):
        yield Section(f'async-{slug}', title, note, (VOLUME, ALLOCATION),
                      panels(sizes, ASYNC_MODES, payload, measure, VOLUME), (relative, raw))


def text_section(root):
    relative = 'results-slow/text-fanout.csv'
    rounds, sizes = range(1, 5), (32, 1024, 16384)
    data = matrix(root, relative, (('round', int), ('body_chars', int), ('mode', str)), (rounds, sizes, TEXT_MODES))

    def measure(size, mode):
        group = [data[i, size, mode] for i in rounds]
        return result(mode, *(number_list(group, field) for field in ('messages_per_s', 'bytes_per_message', 'collections', 'gc_ms')))

    note = ('Two readers receive the same formatted record. The length counts ASCII body characters. Four JVMs per cell with a 128 MiB G1 heap.',
            'Deux lecteurs reçoivent le même enregistrement formaté. La taille compte les caractères ASCII du corps. Quatre JVM par cas, avec un tas G1 de 128 Mio.')
    cols = (VOLUME, ALLOCATION, GC_PAUSES, Column(('GC time (ms)', 'Temps GC (ms)'), 1))
    return Section('text', ('Formatted text fan-out', 'Diffusion de texte formaté'), note, cols,
                   panels(sizes, TEXT_MODES, lambda size: (f'{size} characters', f'{size} caractères'), measure, VOLUME),
                   (relative,))


def windows_sections(root):
    relative = 'results-slow/gc-windows.csv'
    raw = 'results-slow/gc-windows.csv.gz'
    rounds, sizes, heaps, modes = range(1, 5), (1024, 524288), (64, 256), ('tracked', 'gc')
    data = matrix(root, relative, (('round', int), ('bytes', int), ('heap_mib', int), ('mode', str)),
                  (rounds, sizes, heaps, modes))
    for (_, size, _, _), row in data.items():
        require(int(row['windows']) == (32768 if size == 1024 else 2048), f'{relative}: wrong number of windows')
        require(int(row['elapsed_ns']) > 0 and 0 <= int(row['paused_windows']) <= int(row['windows']),
                f'{relative}: invalid window counters')

    def measure(case, mode, speed_first):
        size, heap = case
        group = [data[i, size, heap, mode] for i in rounds]
        throughput = number_list(group, 'messages_per_s')
        p99 = number_list(group, 'p99_ns', 1e-6)
        workloads = sum(number_list(group, 'windows'))
        elapsed = sum(number_list(group, 'elapsed_ns'))
        affected = [100 * sum(number_list(group, 'paused_windows')) / workloads]
        paused = [100 * sum(number_list(group, 'pause_overlap_ns')) / elapsed]
        first, second = (throughput, p99) if speed_first else (p99, throughput)
        return result(mode, first, second, affected, paused)

    note = ('JFR times each window of 16 completed messages. Batch p99 includes work and queueing across the window. Pause shares pool all four JVMs per cell.',
            'JFR mesure chaque fenêtre de 16 messages terminés. Le p99 du lot inclut le traitement et l’attente dans la fenêtre. Les parts en pause agrègent les quatre JVM de chaque cas.')
    latency = Column(('Batch p99 (ms)', 'p99 du lot (ms)'), 3)
    affected = Column(('Batches with a pause %', 'Lots avec pause %'), 2)
    for speed_first, slug, title in (
        (True, 'gc-window-throughput', ('Throughput during the JFR run', 'Débit pendant la mesure JFR')),
        (False, 'gc-window-latency', ('Batch latency during the JFR run', 'Latence des lots pendant la mesure JFR')),
    ):
        first, second = (VOLUME, latency) if speed_first else (latency, VOLUME)
        yield Section(slug, title, note, (first, second, affected, COLS_TIME),
                      panels(product(sizes, heaps), modes,
                             lambda case: columns(payload(case[0]), heap_label(case[1])),
                             lambda case, mode: measure(case, mode, speed_first), first), (relative, raw))


def heap_label(size):
    return f'{size} MiB heap', f'Tas de {size} Mio'


def sustained_sections(root):
    relative = 'results-slow/sustained/intervals.csv'
    path_modes = {'frames': ('tracked', 'gc'), 'text': ('pooledBuilder', 'scratchString')}
    rounds, intervals = range(1, 3), range(1, 7)
    expected = {(round_no, kind, mode, slot) for kind, modes in path_modes.items()
                for round_no, mode, slot in product(rounds, modes, intervals)}
    data = index(read_csv(root, relative), (('round', int), ('case', str), ('mode', str), ('interval', int)),
                 expected, relative)

    def measure(kind, mode, speed_first):
        totals = []
        for round_no in rounds:
            group = [data[round_no, kind, mode, i] for i in intervals]
            require(all(int(row['heap_mib']) == (64 if kind == 'frames' else 128) for row in group),
                    f'{relative}: invalid heap size')
            seconds = sum(number_list(group, 'elapsed_ns')) / 1e9
            rate = sum(number_list(group, 'messages')) / seconds
            pause_share = sum(number_list(group, 'pause_ms')) / (10 * seconds)
            allocation = sum(number_list(group, 'allocated_bytes')) / (MiB * seconds)
            totals.append((rate, pause_share, allocation, sum(number_list(group, 'pauses')),
                           sum(number_list(group, 'full_pauses'))))
        speed, share, allocations, pauses, full = zip(*totals)
        first, second = (speed, share) if speed_first else (share, speed)
        return result(mode, first, second, allocations, pauses, full)

    titles = {'frames': ('512 KiB payload · 64 MiB heap', 'Charge de 512 Kio · tas de 64 Mio'),
              'text': ('16,384 characters · 128 MiB heap', '16 384 caractères · tas de 128 Mio')}
    note = ('Six 10-second intervals per JVM, two JVMs per mode. Time paused counts stop-the-world pauses in the measured intervals.',
            'Six intervalles de 10 secondes par JVM, deux JVM par mode. Le temps en pause couvre les arrêts complets pendant les intervalles mesurés.')
    timed_names = Column(('Allocation MiB/s', 'Allocation en Mio/s'), 3), GC_PAUSES, Column(('Full GCs', 'Full GC'), 0)
    for speed_first, slug, title in (
        (True, 'gc-sustained-throughput', ('Sustained throughput over 60 seconds', 'Débit soutenu pendant 60 secondes')),
        (False, 'gc-sustained-pauses', ('Pauses over 60 seconds', 'Pauses pendant 60 secondes')),
    ):
        first, second = (VOLUME, COLS_TIME) if speed_first else (COLS_TIME, VOLUME)
        cases = tuple(Panel(titles[kind], ranked(modes, lambda mode: measure(kind, mode, speed_first), first.descending))
                      for kind, modes in path_modes.items())
        yield Section(slug, title, note, (first, second, *timed_names), cases, (relative,))


def full_gc_sections(root, control):
    modes = ('tracked', 'netty', 'gc') if control else ('tracked', 'gc')
    rounds = range(1, 7 if control else 5)
    scenarios = (('Serial', 32, 0),) if control else FULL_CASES
    relative = ('results-slow/full-gc/pool-control/trials.csv' if control else 'results-slow/full-gc/trials.csv')
    names = (('round', int), ('collector', str), ('heap_mib', int), ('request_every_batches', int), ('mode', str))
    expected = {(round_no, *case, mode) for round_no, case, mode in product(rounds, scenarios, modes)}
    data = index(read_csv(root, relative), names, expected, relative)
    for (_, _, _, interval, _), row in data.items():
        require(int(row['frames']) == 32768 and int(row['elapsed_ns']) > 0, f'{relative}: incomplete trial')
        require(int(row['requested_full_pauses']) == (2048 // interval if interval else 0),
                f'{relative}: wrong requested Full GC count')

    def measure(case, mode, speed_first):
        group = [data[i, *case, mode] for i in rounds]
        rates = [int(row['frames']) * 1e9 / int(row['elapsed_ns']) for row in group]
        pause = number_list(group, 'pause_ms')
        first, second = (rates, pause) if speed_first else (pause, rates)
        return result(mode, first, second, number_list(group, 'full_pauses'), number_list(group, 'full_ms'),
                      number_list(group, 'max_full_ms'))

    def case_title(case):
        collector, heap, interval = case
        cause = ('Requested', 'Sur demande') if interval else ('Automatic', 'Automatique')
        return columns(columns((collector, collector), heap_label(heap)), cause)

    note = (('Same 512 KiB pipeline and 16-entry stock for RefTracker and Netty. Six JVMs per mode with automatic Serial GC.',
             'Même pipeline à 512 Kio et même stock de 16 instances pour RefTracker et Netty. Six JVM par mode, avec le Serial GC automatique.')
            if control else
            ('32,768 messages per trial and four JVMs per cell. The requested case calls System.gc() every 128 drained batches.',
             '32 768 messages par essai et quatre JVM par cas. La variante sur demande appelle System.gc() tous les 128 lots terminés.'))
    pause = Column(('Time paused (ms)', 'Temps en pause (ms)'), 2)
    others = Column(('Full GCs', 'Full GC'), 0), Column(('Full GC time (ms)', 'Temps en Full GC (ms)'), 2), \
        Column(('Longest Full GC (ms)', 'Plus long Full GC (ms)'), 2)
    prefix = 'pool-control' if control else 'full-gc'
    for speed_first, suffix, title in (
        (True, 'throughput', ('Same-pool control throughput', 'Débit avec le même pool') if control else
         ('Throughput under the Full GC workloads', 'Débit pendant les essais Full GC')),
        (False, 'pauses', ('Same-pool control pauses', 'Pauses avec le même pool') if control else
         ('Pause time under the Full GC workloads', 'Temps en pause pendant les essais Full GC')),
    ):
        first, second = (VOLUME, pause) if speed_first else (pause, VOLUME)
        yield Section(f'{prefix}-{suffix}', title, note, (first, second, *others),
                      panels(scenarios, modes, case_title, lambda case, mode: measure(case, mode, speed_first), first),
                      (relative,))


def checkout_id_section(root, prototype=False):
    relative = 'research/checkout-ids/forks.csv' if prototype else 'research/checkout-ids/public-api.csv'
    rounds = range(1, 5)
    rows = read_csv(root, relative)
    readers = sorted({int(row['threads']) for row in rows})
    require({1, 3}.issubset(readers), f'{relative}: missing the published 1- and 3-reader cases')
    data = index(rows, (('round', int), ('threads', int), ('mode', str)), set(product(rounds, readers, ID_MODES)), relative)

    def measure(threads, mode):
        group = [data[i, threads, mode] for i in rounds]
        return result(mode, number_list(group, 'operations_per_second', 1e-6), number_list(group, 'bytes_per_operation'))

    note = ('Readers acquire and return rights on the same live checkout. The benchmark-only boxed Long is a reference implementation. Four JVMs per cell.',
            'Les lecteurs prennent et rendent des droits sur le même emprunt vivant. Le Long encapsulé sert de témoin propre au banc. Quatre JVM par cas.')
    if prototype:
        note = (f'{note[0]} This campaign replays the archived prototype source and harness.',
                f'{note[1]} Cette campagne rejoue le prototype archivé et son banc.')
        names = ('Prototype checkout ID lookup', 'Recherche par identifiant dans le prototype')
    else:
        names = ('Checkout ID lookup', 'Recherche par identifiant d’emprunt')
    return Section('checkout-id-prototype' if prototype else 'checkout-ids', names, note,
                   (PAIR_RATE, Column(('Allocated B/pair', 'Octets alloués/couple'), 3)),
                   panels(readers, ID_MODES, reader_label, measure, PAIR_RATE), (relative,))


def reader_label(readers):
    return (f'{readers} reader' if readers == 1 else f'{readers} readers',
            f'{readers} lecteur' if readers == 1 else f'{readers} lecteurs')


def historical_section(root, serial):
    base = 'research/bench/mesures-serie' if serial else 'research/bench/mesures'
    relative = f'{base}/forks.csv'
    sizes = (64, 4096)
    rounds = range(1, 5 if serial else 7)
    modes = ('SANS_WORKER', 'MAIL_2017') if serial else HISTORICAL_MODES
    failure_file = f'{base}/echecs.json'
    failures = {}
    if (root / failure_file).exists():
        for failed in json.loads((root / failure_file).read_text()):
            key = int(failed['round']), int(failed['size']), failed['mode']
            require(key not in failures and key[2] == 'MAIL_2017' and not serial, f'{failure_file}: unexpected failure {key}')
            require(failed['reason'] == 'Stock exhausted', f'{failure_file}: unexpected failure {failed["reason"]}')
            failures[key] = failed['reason']
    expected = set(product(rounds, sizes, modes))
    require(set(failures).issubset(expected), f'{failure_file}: unexpected factors')
    data = index(read_csv(root, relative), (('ronde', int), ('pool', int), ('variante', str)), expected - set(failures), relative)

    def measure(size, mode):
        group = [data[i, size, mode] for i in rounds]
        return result(mode, number_list(group, 'M_messages_s'), number_list(group, 'octets_message'))

    def valid(size):
        return tuple(mode for mode in modes if not any((i, size, mode) in failures for i in rounds))

    cases = tuple(Panel(payload(size), ranked(valid(size), lambda mode: measure(size, mode), True)) for size in sizes)
    if serial:
        title = ('Historical comparison with serialized returns', 'Comparaison historique avec restitutions sérialisées')
        note = ('Both implementations run under the same per-instance monitor. Four JVMs per cell.',
                'Les deux implémentations utilisent le même moniteur par instance. Quatre JVM par cas.')
    else:
        title = ('Historical comparison with concurrent returns', 'Comparaison historique avec restitutions concurrentes')
        note = ('This earlier transport uses one producer and three readers. Six JVMs per cell.',
                'Cet ancien transport utilise un producteur et trois lecteurs. Six JVM par cas.')
        if failures:
            counts = [f'{len([key for key in failures if key[1] == size])}/{len(rounds)}' for size in sizes]
            note = (f'{note[0]} The 2017 implementation exhausted its stock {counts[0]} times at 64 B and '
                    f'{counts[1]} at 4 KiB. Affected sizes are excluded from its ranking.',
                    f'{note[1]} L’implémentation de 2017 a épuisé son stock {counts[0]} fois à 64 o et {counts[1]} à 4 Kio. '
                    'Les tailles concernées sont exclues de son classement.')

    files = (relative, failure_file) if failures else (relative,)
    return Section('historical-serial' if serial else 'historical-direct', title, note, (MEGA_VOLUME, ALLOCATION), cases, files)


def historical_id_section(root):
    relative = 'research/identifiant/mesures/forks.csv'
    modes = ('MAIL_2017', 'SANS_WORKER', 'AVEC_WORKER')
    rounds = range(1, 5)
    data = matrix(root, relative, (('ronde', int), ('variante', str)), (rounds, modes))

    def measure(mode):
        group = [data[i, mode] for i in rounds]
        return result(mode, number_list(group, 'M_acquisitions_rendues_s'))

    panel = Panel(reader_label(3), ranked(modes, measure, True))
    note = ('Earlier checkout ID harness with three readers and a permanent root right. Four JVMs per archived implementation.',
            'Ancien banc d’identifiants d’emprunt avec trois lecteurs et un droit racine permanent. Quatre JVM par implémentation archivée.')
    return Section('historical-ids', ('Historical checkout ID lookup', 'Recherche historique par identifiant d’emprunt'),
                   note, (PAIR_RATE,), (panel,), (relative,))


def all_sections(root):
    yield from fanout_sections(root)
    yield from memory_sections(root, asynchronous=False)
    yield from async_sections(root)
    yield from memory_sections(root, asynchronous=True)
    yield checkout_id_section(root)
    yield text_section(root)
    yield from windows_sections(root)
    yield from sustained_sections(root)
    yield from full_gc_sections(root, control=False)
    yield from full_gc_sections(root, control=True)
    yield historical_section(root, serial=False)
    yield historical_section(root, serial=True)
    yield historical_id_section(root)
    yield checkout_id_section(root, prototype=True)


def manifest(root):
    data = json.loads((root / 'manifest.json').read_text())
    require(data['schema'] in (1, 2), f'{root}: unsupported manifest schema')
    for name, spec in STAGES.items():
        stage = data['stages'].get(name, {})
        require(stage.get('status') == 'complete', f'{root}: stage {name} incomplete')
        require(stage['planned_jvms'] == spec.jvms and stage['expected_rows'] == spec.rows,
                f'{root}: unexpected stage dimensions in {name}')
        require(stage['files'], f'{root}: no artifacts declared in {name}')
        for path, sha256 in stage['files'].items():
            relative = Path(path)
            require(not relative.is_absolute() and '..' not in relative.parts, f'invalid artifact path {path}')
            with (root / relative).open('rb') as src:
                actual = hashlib.file_digest(src, 'sha256').hexdigest()
            require(actual == sha256, f'{path} differs from the manifest')
    return data


def pilot(root):
    path = 'results-slow/full-gc/g1-heap-pilot.csv'
    heaps, modes = (16, 17, 18, 19, 20, 24, 28, 32), ('tracked', 'gc')
    data = matrix(root, path, (('requested_heap_mib', int), ('mode', str)), (heaps, modes))
    for row in data.values():
        require((row['outcome'], row['timed_frames']) in (('completed', '4096'), ('OutOfMemoryError', '')),
                f'{path}: unexpected outcome {row}')
        require(int(row['full_pauses_including_startup']) >= 0, f'{path}: negative Full GC results')
    return path, [data[key] for key in product(heaps, modes)]


def localized(value: Text, lang: str):
    return value[lang == 'fr']


def fmt(value, decimals, lang):
    if value == 0:
        return '0'
    if 0 < value < 10**(-decimals):
        return '<' + fmt(10**(-decimals), decimals, lang)
    value = f'{value:,.{decimals}f}'
    return value if lang == 'en' else value.replace(',', '\u202f').replace('.', ',')


def md_table(headers, rows):
    lines = ['| ' + ' | '.join(headers) + ' |', '|' + '---|' * len(headers)]
    return '\n'.join(lines + ['| ' + ' | '.join(row) + ' |' for row in rows])


def bold(value):
    return f'**{value}**'


def label(mode, lang):
    return localized(NAMES[mode], lang)


def reftracker(mode):
    return NAMES[mode][0].startswith('RefTracker')


def summary_table(section, lang):
    heading = tuple(localized(pair, lang) for pair in (
        ('Scenario', 'Scénario'), ('Rank', 'Rang'), ('Mode', 'Mode'),
        section.columns[0].heading, ('Observed range', 'Étendue observée'),
        *(column.heading for column in section.columns[1:]),
    ))
    rows = []
    for panel in section.panels:
        for rank, row in enumerate(panel.results, 1):
            primary, *other = row.values
            precision = section.columns[0].decimals
            span = [fmt(primary.minimum, precision, lang), fmt(primary.maximum, precision, lang)]
            extent = span[0] if span[0] == span[1] else ' – '.join(span)
            details = [fmt(primary.median, precision, lang), extent]
            details.extend(fmt(value.median, column.decimals, lang) for value, column in zip(other, section.columns[1:]))
            strategy = label(row.mode, lang)
            if reftracker(row.mode):
                strategy = bold(strategy)
                details = [bold(value) for value in details]
            rows.append((localized(panel.title, lang), str(rank), strategy, *details))
    return md_table(heading, rows)


INK = '#183343'
MUTED = '#435d6b'
REF_COLOR = '#0c7065'
ALT_COLOR = '#7292aa'

mpl.rcParams.update({'svg.fonttype': 'none', 'svg.hashsalt': 'RefTracker M4', 'font.family': 'DejaVu Sans',
                     'axes.spines.top': False, 'axes.spines.right': False, 'axes.spines.left': False,
                     'axes.spines.bottom': False, 'axes.unicode_minus': True, 'text.parse_math': False})


def chart_panels(section):
    if section.slug == 'stock-heap':
        return section.panels[1::2]
    if section.slug == 'stock-rss':
        return tuple(section.panels[i] for i in (0, 1, 8, 9))
    if section.slug in ('async-heap', 'async-rss'):
        return section.panels[-2:]
    return section.panels


def plot_axis(ax, panel, column, lang):
    values = [row.values[0] for row in panel.results]
    maxima = [value.maximum for value in values]
    minima = [value.minimum for value in values]
    least = min(0, *minima)
    most = max(0, *maxima)
    span = most - least or 1
    ax.set_xlim(least - (.02 * span if least else 0), most + .05 * span if most else .1 * span)
    ax.set_ylim(len(values) - .45, -.6)
    y = range(len(values))
    ax.set_yticks(list(y), [label(row.mode, lang) for row in panel.results])
    ax.tick_params(axis='y', colors=INK, labelsize=10, length=0, pad=6)
    for tick, row in zip(ax.get_yticklabels(), panel.results):
        if reftracker(row.mode):
            tick.set_fontweight('bold')
            tick.set_color(REF_COLOR)
    axis_at = [least, (least + most) / 2, most] if least < most else [0]
    ax.set_xticks(axis_at)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x, _: fmt_axis(x, span, lang)))
    ax.tick_params(axis='x', colors=MUTED, labelsize=9, length=0, pad=4)
    ax.grid(axis='x', color='#d5e3e8', linewidth=.7)
    ax.set_axisbelow(True)
    ax.axvline(0, color='#acbfca', linewidth=.8)
    ax.set_title(localized(panel.title, lang), loc='left', fontweight='bold', fontsize=12, color=INK, pad=8)

    for yi, row in zip(y, panel.results):
        value = row.values[0]
        is_reference = reftracker(row.mode)
        ax.barh(yi, value.median, height=.58, color=REF_COLOR if is_reference else ALT_COLOR)
        if value.maximum > value.minimum:
            ax.hlines(yi, value.minimum, value.maximum, linewidth=1, color=INK, zorder=3)
            ax.vlines([value.minimum, value.maximum], yi - .11, yi + .11, linewidth=1, color=INK, zorder=3)
        ax.text(1.025, yi, fmt(value.median, column.decimals, lang), transform=ax.get_yaxis_transform(),
                ha='left', va='center', color=REF_COLOR if is_reference else INK,
                fontweight='bold' if is_reference else 'normal', fontsize=9, clip_on=False)


def fmt_axis(value, span, lang):
    if span >= 2e6:
        return fmt(value / 1e6, 1, lang) + (' M' if value else '')
    if span >= 4e3:
        return fmt(value / 1e3, 1, lang) + (' k' if value else '')
    return fmt(value, 2 if span < 4 else 0, lang)


def render_chart(section, lang, directory):
    cases = chart_panels(section)
    columns_count = min(2, len(cases))
    height = 1.92 + sum(1.02 + .235 * max(len(case.results) for case in cases[i:i+columns_count])
                        for i in range(0, len(cases), columns_count))
    rows = (len(cases) + columns_count - 1) // columns_count
    width = 13.3 if columns_count == 2 else 8.4
    fig, axes = plt.subplots(rows, columns_count, figsize=(width, height), squeeze=False, facecolor='white')
    fig.subplots_adjust(left=.21 if columns_count == 2 else .29, right=.91 if columns_count == 2 else .87,
                        top=1 - 1.30 / height, bottom=.62 / height, wspace=1.05, hspace=.47)
    title = localized(section.title, lang)
    order = localized(('Highest first', 'Tri décroissant') if section.columns[0].descending else
                      ('Lowest first', 'Tri croissant'), lang)
    caption = f'{localized(section.columns[0].heading, lang)} · {order}'
    fig.text(.03, 1 - .33 / height, title, fontsize=20, fontweight='bold', color=INK, va='top')
    fig.text(.03, 1 - .77 / height, caption, fontsize=11, color=MUTED, va='top')
    for ax, case in zip(axes.flat, cases):
        plot_axis(ax, case, section.columns[0], lang)
    for ax in list(axes.flat)[len(cases):]:
        ax.set_visible(False)
    foot = localized(('Bars show medians. End caps show observed minima and maxima. Each panel has its own scale.',
                      'Les barres donnent les médianes. Les traits donnent les extrêmes observés. Chaque panneau a sa propre échelle.'), lang)
    fig.text(.03, .20 / height, foot, fontsize=9, color=MUTED)
    file = directory / f'm4-{section.slug}-{lang}.svg'
    fig.savefig(file, metadata={'Title': title, 'Description': f'{caption}. {foot}', 'Date': None})
    plt.close(fig)
    # Matplotlib leaves spaces at the end of multiline SVG path-data lines.
    svg = file.read_text(encoding='utf-8')
    file.write_text('\n'.join(line.rstrip(' \t') for line in svg.split('\n')), encoding='utf-8')
    return file.name


def anchor(title):
    return re.sub(r'[^\w\s-]', '', title.lower()).replace(' ', '-')


def link_to(file, from_dir):
    return os.path.relpath(file, from_dir)


def data_links(root, paths, docs):
    return ' · '.join(f'[{Path(relative).name}]({link_to(root / relative, docs)})' for relative in paths)


def provenance_section(data, root, docs, lang):
    provenance = data['provenance']
    machine = provenance['machine']
    runtime = ' · '.join(provenance['java_version'].splitlines())
    hardware = [str(machine[key]) for key in ('model', 'cpu', 'architecture') if machine.get(key)]
    if machine.get('model') == 'Mac16,10':
        hardware[0] = 'Mac mini (Mac16,10)'
    if machine.get('cores'):
        hardware.append(localized((f'{machine["cores"]} cores', f'{machine["cores"]} cœurs'), lang))
    if machine.get('performance_cores') and machine.get('efficiency_cores'):
        hardware.append(f'{machine["performance_cores"]} P + {machine["efficiency_cores"]} E')
    if machine.get('memory_bytes'):
        size = f'{int(machine["memory_bytes"]) / 2**30:g}'
        hardware.append(localized((f'{size} GiB RAM', f'{size} Gio de RAM'), lang))
    revision = provenance['git_revision']
    starts = data['started_utc']
    finishes = max(stage['finished_utc'] for stage in data['stages'].values())
    total = sum(stage['planned_jvms'] for stage in data['stages'].values())
    system = 'macOS' if machine['system'] == 'Darwin' else machine['system']
    items = [
        (('Machine', 'Machine'), ' · '.join(hardware)),
        (('OS', 'Système'), f'{system} {machine["system_version"]}'),
        (('JVM', 'JVM'), runtime),
        (('Revision at campaign start', 'Révision au départ de la campagne'), f'`{revision}`'),
        (('SHA-256 of RefTracker.java', 'SHA-256 de RefTracker.java'), f'`{provenance["source_sha256"]}`'),
        (('Campaign start and finish (UTC)', 'Début et fin de la campagne (UTC)'), f'`{starts}` · `{finishes}`'),
        (('Measured JVM runs', 'Exécutions JVM mesurées'), f'{total}'),
        (('Manifest', 'Manifeste'), f'[manifest.json]({link_to(root / "manifest.json", docs)})'),
    ]
    return md_table(localized(('Item|Configuration', 'Élément|Configuration'), lang).split('|'),
                    [(localized(key, lang), value) for key, value in items])


def render_pilot(pilot_data, root, docs, lang):
    relative, results = pilot_data
    heading = localized(('Requested heap|Mode|Outcome|Measured messages|Full GCs including startup',
                         'Tas demandé|Mode|Résultat|Messages mesurés|Full GC, démarrage compris'), lang).split('|')
    rows = []
    for row in results:
        mode = row['mode']
        name = label(mode, lang)
        messages = row['timed_frames'] or '—'
        succeeded = row['outcome'] == 'completed'
        outcome = localized(('completed', 'terminé'), lang) if succeeded else row['outcome']
        rows.append((localized(heap_label(int(row['requested_heap_mib'])), lang), bold(name) if reftracker(mode) else name,
                     outcome, messages, row['full_pauses_including_startup']))
    title = localized(('G1 heap-size pilot', 'Pilote G1 à différentes tailles de tas'), lang)
    note = localized(('One exploratory JVM per cell, with equal requested heap limits.',
                      'Une JVM exploratoire par cas, avec une limite de tas identique pour les deux modes.'), lang)
    return [f'## {title}', note, md_table(heading, rows), data_links(root, (relative,), docs)]


def document(sections, pilot_data, root, docs, meta, lang):
    title = localized(('RefTracker benchmarks on Apple M4', 'Benchmarks RefTracker sur Apple M4'), lang)
    navigation = localized(
        ('English · [Français](benchmarks-m4.fr.md) · [Project](../README.md)',
         '[English](benchmarks-m4.md) · Français · [Projet](../README.fr.md)'), lang)
    note = localized((
        'Each table ranks variants within the same scenario using the unrounded median of its independent JVM results. '
        'Throughput ranks higher first. Allocation, memory and pause metrics rank lower first. Bold identifies RefTracker. '
        'Observed ranges show run-to-run spread. Rankings of close results can change between rounds.',
        'Chaque tableau classe les variantes d’un même scénario sur la médiane non arrondie de ses JVM indépendantes. '
        'Le débit est trié du plus élevé au plus faible. Les allocations, la mémoire et les pauses sont triées dans l’autre sens. '
        'Le gras identifie RefTracker. Les étendues décrivent la variation entre essais. Le classement peut changer entre rondes lorsque les résultats sont proches.',
    ), lang)
    method_links = localized((
        '[Fixed fan-out and memory protocols on M2](benchmarks.md) · [Asynchronous handoff and GC protocols on M2](async-handoff.md) · '
        '[Checkout ID methods](../research/checkout-ids/README.md) · [Full GC methods](../benchmarks/results-slow/full-gc/README.md)',
        '[Protocoles de diffusion et de mémoire sur M2](benchmarks.fr.md) · [Protocoles asynchrones et GC sur M2](async-handoff.fr.md) · '
        '[Méthode des identifiants](../research/checkout-ids/README.md) · [Protocoles Full GC](../benchmarks/results-slow/full-gc/README.md)',
    ), lang)
    toc_titles = [localized(section.title, lang) for section in sections]
    toc_titles.append(localized(('G1 heap-size pilot', 'Pilote G1 à différentes tailles de tas'), lang))
    toc = '\n'.join(f'- [{name}](#{anchor(name)})' for name in toc_titles)
    parts = [f'# {title}', navigation, note, method_links, provenance_section(meta, root, docs, lang),
             f'## {localized(("Results", "Résultats"), lang)}', toc]
    for section in sections:
        name = localized(section.title, lang)
        image = render_chart(section, lang, docs / 'charts')
        parts.extend((f'## {name}', localized(section.note, lang), f'![{name}](charts/{image})',
                      summary_table(section, lang), data_links(root, section.files, docs)))
    parts.extend(render_pilot(pilot_data, root, docs, lang))
    parts.append(localized((
        '## Reproduce\n\nSet `JAVA_HOME` to the desired full JDK and run the campaign and report generators from the repository root.',
        '## Reproduire\n\nRenseigner `JAVA_HOME` avec le JDK complet souhaité, puis lancer la campagne et le générateur depuis la racine du dépôt.',
    ), lang))
    parts.append('```sh\npython3 benchmarks/m4_campaign.py --out build/results-m4\n'
                 'python3 -m pip install matplotlib==3.11.2\n'
                 'python3 benchmarks/m4_report.py --data build/results-m4\n```')
    return '\n\n'.join(parts) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=ROOT / 'benchmarks/results-m4')
    parser.add_argument('--docs', type=Path, default=ROOT / 'docs')
    parser.add_argument('--validate-only', action='store_true', help='Validate results without rendering charts')
    args = parser.parse_args()
    root, docs = args.data.resolve(), args.docs.resolve()
    meta = manifest(root)
    sections = tuple(all_sections(root))
    pilot_data = pilot(root)
    if args.validate_only:
        print(f'{len(sections)} benchmark sections validated')
        return
    (docs / 'charts').mkdir(parents=True, exist_ok=True)
    for lang, filename in (('en', 'benchmarks-m4.md'), ('fr', 'benchmarks-m4.fr.md')):
        content = document(sections, pilot_data, root, docs, meta, lang)
        (docs / filename).write_text(content, encoding='utf-8')
    print(f'{len(sections)} sections and {2*len(sections)} figures generated')


if __name__ == '__main__':
    main()
