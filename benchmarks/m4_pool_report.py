"""Report the focused return-path, stock, and transport experiments on M4."""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from itertools import product
import json
from math import isclose, isfinite
from pathlib import Path
from statistics import mean

import m4_report as report
from m4_batch_ownership import GROUP_SIZES, MODES as OWNERSHIP_MODES
from m4_large_stock import PRODUCERS as LARGE_PRODUCERS, STOCKS as LARGE_STOCKS, validate_heap
from m4_spsc_capacity import CAPACITIES as SPSC_CAPACITIES, PAYLOADS as SPSC_PAYLOADS
from m4_text_telemetry import MODES as TEXT_MODES, SIZES as TEXT_SIZES
from m4_virtual_workers import CASES as WORKER_CASES, ROUNDS as WORKER_ROUNDS


ROOT = Path(__file__).resolve().parents[1]
BYTES_OP = report.Column(('Allocated B/op', 'Octets alloués/opération'), 3)
CHECKOUTS = report.Column(('Checkouts/s', 'Emprunts/s'), 0, True)
LABELS = {
    'arrayBlockingQueue': ('ArrayBlockingQueue', 'ArrayBlockingQueue'),
    'mpsc': ('JCTools MpscArrayQueue', 'JCTools MpscArrayQueue'),
    'bitmap': ('Shared bitmap', 'Masque de bits partagé'),
    'drainedBitmap': ('Drained bitmap', 'Masque de bits vidé par lot'),
    'flags': ('Per-slot flags', 'Indicateurs par emplacement'),
    'parity': ('Per-slot parity', 'Parité par emplacement'),
    'disruptor': ('Disruptor', 'Disruptor'),
    'spscArray': ('SPSC array with a shared gate', 'Tableau SPSC avec séquence partagée'),
    'spscLocal': ('Standalone SPSC array', 'Tableau SPSC autonome'),
    'single': ('One worker per instance', 'Un worker par instance'),
    'shared': ('Same instance shared by all workers', 'Même instance partagée entre tous les workers'),
    'producer-1': ('1 producer', '1 producteur'),
    'producer-3': ('3 producers', '3 producteurs'),
    'producer-9': ('9 producers', '9 producteurs'),
    'producer-16': ('16 producers', '16 producteurs'),
    'producer-32': ('32 producers', '32 producteurs'),
    'producer-64': ('64 producers', '64 producteurs'),
    'manual': ('Direct queue calls', 'Appels directs à la file'),
    'helper': ('PoolCheckout', 'PoolCheckout'),
    'perMessage': ('RefTracker by message', 'RefTracker par message'),
    'perGroup': ('RefTracker by group', 'RefTracker par groupe'),
}
LABELS.update({f'spsc-depth-{depth}': (f'{depth} slots' if depth > 1 else '1 slot',
                                       f'{depth} cases' if depth > 1 else '1 case')
               for depth in SPSC_CAPACITIES})


@dataclass(frozen=True)
class Run:
    score: float
    allocation: float
    jmh: str
    jvm: str


@dataclass(frozen=True)
class Case:
    name: str
    mode: str
    variant: str
    benchmark: str
    threads: int
    parameters: dict[str, str]
    heap: str

    def path(self, directory, round_no):
        return directory / f'{round_no}-{self.name}-{self.variant}.json'


@dataclass(frozen=True)
class Scenario:
    title: report.Text
    cases: tuple[Case, ...]
    reference: str


@dataclass(frozen=True)
class Experiment:
    directory: str
    slug: str
    title: report.Text
    note: report.Text
    metric: report.Column
    scenarios: tuple[Scenario, ...]
    rounds: range
    deliveries: bool = False


def pipeline_label(size, pipelines):
    word = 'pipeline' if pipelines == 1 else 'pipelines'
    multiple = f'{pipelines} {word}'
    return report.columns(report.payload(size), (multiple, multiple))


def experiments(include_parity=False, include_minimal_transport=False, include_ring_scale=False,
                include_pool_topology=False, include_multi_producer=False, include_ring_producers=False,
                include_large_stock=False, include_checkout_policy=False, include_telemetry=False,
                include_spsc_capacity=False, include_batch_ownership=False):
    rounds = range(1, 5)
    modes = ('arrayBlockingQueue', 'mpsc', 'bitmap', 'drainedBitmap', 'flags')
    stock = tuple(Scenario(pipeline_label(size, pipelines), tuple(Case(
        f'stock-{pipelines}-{size}-{mode}-none', mode, 'baseline', 'bench.StockPipeline.handoff', pipelines,
        {'bytes': str(size), 'stock': mode, 'ids': 'none'}, '256m',
    ) for mode in modes), 'arrayBlockingQueue') for size, pipelines in product((64, 4096), (1, 3)))
    yield Experiment(
        'stock', 'pool-stock', ('Stocks for reusable instances', 'Stocks d’instances réutilisables'),
        ('All cases use RefTracker 0.9, Disruptor for transport, a 16-instance stock and payloads without IDs. '
         'Each pipeline has one borrower and two workers who can return the last right. JCTools MPSC assumes a single borrower. '
         'The bitmaps and per-slot flags also assume a single borrower and choose slots without FIFO ordering. '
         'Every stock uses a fixed capacity.',
         'Tous les cas utilisent RefTracker 0.9, Disruptor pour le transport, un stock de 16 instances et des charges utiles sans identifiant. '
         'Chaque pipeline a un seul emprunteur et deux workers qui peuvent rendre le dernier droit. JCTools MPSC suppose un seul emprunteur. '
         'Les masques de bits et les indicateurs par emplacement ont la même hypothèse et choisissent les emplacements sans ordre FIFO. '
         'Chaque stock utilise une capacité fixe.'),
        report.VOLUME, stock, rounds,
    )
    if include_parity:
        yield parity_experiment(rounds)
    yield transport_experiment(rounds, minimal=False)
    if include_minimal_transport:
        yield transport_experiment(rounds, minimal=True)
    if include_spsc_capacity:
        yield spsc_capacity_experiment(rounds)
    if include_batch_ownership:
        yield batch_ownership_experiment(rounds)
    if include_ring_scale:
        yield ring_scale_experiment(rounds)
    if include_pool_topology:
        yield pool_topology_experiment(rounds)
    if include_multi_producer:
        yield multi_producer_experiment(rounds)
    if include_ring_producers:
        yield ring_producer_experiment(rounds)
    if include_large_stock:
        yield large_stock_experiment(rounds)
    if include_checkout_policy:
        yield checkout_policy_experiment(rounds)
    if include_telemetry:
        yield telemetry_experiment(rounds)


def ring_scale_experiment(rounds):
    scenarios = []
    for size, readers in product((64, 4096), (1, 3, 9, 16, 32, 64)):
        cases = tuple(Case(
            f'ring-{readers}-{size}-{mode}', mode, 'baseline', 'bench.ScalableRingFanout.publish', 1,
            {'mode': mode, 'size': str(size), 'readers': str(readers), 'publication': 'single'}, '256m',
        ) for mode in report.RING_MODES)
        title = report.columns(report.payload(size), report.reader_label(readers))
        scenarios.append(Scenario(title, cases, 'native'))
    return Experiment(
        'ring-scale', 'pool-ring-scale', ('Fixed fan-out with more readers', 'Diffusion fixe avec davantage de lecteurs'),
        ('A single publisher sends sixteen messages per batch through the same Disruptor ring. Every reader scans '
         'every payload. The application runs one producer plus 1, 3, 9, 16, 32 or 64 reader threads, with active waiting. '
         'Thread counts above ten exercise oversubscription on this M4. '
         'Disruptor-native is the paired control. The ring slot becomes reusable after every fixed reader finishes.',
         'Un seul producteur envoie seize messages par lot dans le même anneau Disruptor. Chaque lecteur parcourt '
         'chaque charge utile. L’application fait tourner un producteur et 1, 3, 9, 16, 32 ou 64 lecteurs en attente active. '
         'Au-delà de dix threads actifs, le M4 partage ses cœurs entre plusieurs threads. '
         'Disruptor natif sert de témoin apparié. La case redevient libre quand tous les lecteurs fixes ont terminé.'),
        report.VOLUME, tuple(scenarios), rounds,
    )


def ring_producer_experiment(rounds):
    scenarios = []
    for size, producers in product((64, 4096), (1, 3, 9, 16, 32, 64)):
        cases = tuple(Case(
            f'ring-producers-{producers}-{size}-{mode}', mode, 'baseline', 'bench.ScalableRingFanout.publish', producers,
            {'mode': mode, 'size': str(size), 'readers': '3', 'publication': 'multi'}, '256m',
        ) for mode in report.RING_MODES)
        title = report.columns(report.payload(size), LABELS[f'producer-{producers}'])
        scenarios.append(Scenario(title, cases, 'native'))
    return Experiment(
        'ring-producers', 'pool-ring-producers', ('Concurrent producers on one ring', 'Producteurs concurrents sur un seul anneau'),
        ('JMH runs 1, 3, 9, 16, 32 or 64 publishers on one 64-slot Disruptor multi-producer ring. Three fixed '
         'readers each scan the full payload. Publishers claim sixteen slots per batch and wait for its readers. '
         'The paired control is Disruptor native with the same number of publishers. The one-publisher row '
         'also uses the multi-producer ring to keep that comparison consistent.',
         'JMH lance 1, 3, 9, 16, 32 ou 64 producteurs sur un même anneau Disruptor multiproducteur de 64 cases. '
         'Trois lecteurs fixes parcourent chacun toute la charge utile. Chaque producteur réserve seize cases '
         'par lot et attend ses lecteurs. Le témoin apparié est Disruptor natif au même nombre de producteurs. '
         'Même avec un producteur, ce banc conserve le mode multiproducteur.'),
        report.VOLUME, tuple(scenarios), rounds,
    )


def pool_topology_experiment(rounds):
    scenarios = []
    for instances, workers in product((1, 16, 64), (1, 3, 9)):
        cases = tuple(Case(
            f'pool-topology-{instances}-{workers}-{mode}', mode, 'baseline', 'bench.PoolTopology.publish', 1,
            {'instances': str(instances), 'workers': str(workers), 'sharing': mode}, '256m',
        ) for mode in (('single',) if workers == 1 else ('single', 'shared')))
        worker = 'worker' if workers == 1 else 'workers'
        instance = 'instance' if instances == 1 else 'instances'
        title = (f'{instances} {instance} · {workers} {worker}',) * 2
        scenarios.append(Scenario(title, cases, 'single'))
    return Experiment(
        'pool-topology', 'pool-topology', ('Instance stock size and readers per checkout', 'Taille du pool et lecteurs par emprunt'),
        ('These cases use the same RefTracker core, 64-byte payload and one publisher. In single-worker mode, '
         'each instance goes to one worker in turn. In shared mode, each worker reads the same instance and returns '
         'its own right. The shared case does more work per message. The table counts both completed messages and '
         'individual reads. The paired change compares message throughput with the single-worker assignment.',
         'Ces cas utilisent le même cœur RefTracker, des charges utiles de 64 octets et un seul producteur. '
         'En mode individuel, chaque instance va à un worker à tour de rôle. En mode partagé, chaque worker lit '
         'la même instance et rend son propre droit. Le mode partagé effectue plus de travail par message. '
         'Le tableau compte les messages terminés et les lectures individuelles. L’écart apparié porte sur le débit '
         'de messages et prend la répartition individuelle pour témoin.'),
        report.VOLUME, tuple(scenarios), rounds, deliveries=True,
    )


def multi_producer_experiment(rounds):
    scenarios = []
    for instances in (1, 16, 64):
        cases = tuple(Case(
            f'multi-producer-{instances}-{producers}', f'producer-{producers}', 'baseline',
            'bench.MultiProducerPool.checkout', producers, {'instances': str(instances)}, '256m',
        ) for producers in (1, 3, 9, 16, 32, 64))
        title = (f'{instances} {"instance" if instances == 1 else "instances"}',) * 2
        scenarios.append(Scenario(title, cases, 'producer-1'))
    return Experiment(
        'multi-producer', 'pool-multi-producer', ('Concurrent producers on one pool', 'Producteurs concurrents sur un seul pool'),
        ('Between one and 64 JMH producer threads borrow from the same ArrayBlockingQueue stock. Each fills and '
         'checks a 64-byte instance and returns it before starting another checkout. Each producer holds its own '
         'instance while it works, without an intermediate transport. The paired control uses one producer.',
         'De un à 64 threads producteurs JMH empruntent au même stock ArrayBlockingQueue. Chacun remplit '
         'puis vérifie 64 octets et rend l’instance avant son prochain emprunt. Chaque producteur détient sa propre '
         'instance pendant le traitement. Cette boucle utilise le pool directement. Le cas avec un seul producteur '
         'sert de témoin apparié.'),
        CHECKOUTS, tuple(scenarios), rounds,
    )


def capacity_label(capacity):
    return tuple(f'{report.fmt(capacity, 0, lang)} instances' for lang in ('en', 'fr'))


def large_stock_experiment(rounds):
    scenarios = []
    for size, capacity in LARGE_STOCKS:
        cases = tuple(Case(
            f'large-stock-{size}-{capacity}-{producers}', f'producer-{producers}', 'baseline',
            'bench.LargeStockPool.checkout', producers, {'bytes': str(size), 'instances': str(capacity)}, '512m',
        ) for producers in LARGE_PRODUCERS)
        scenarios.append(Scenario(report.columns(report.payload(size), capacity_label(capacity)), cases, 'producer-1'))
    return Experiment(
        'large-stock', 'pool-large-stock', ('Up to one million instances', 'Jusqu’à un million d’instances'),
        ('The benchmark preallocates an ArrayBlockingQueue stock. Each of 1, 9 or 64 JMH producers borrows, fills, '
         'verifies and returns one instance at a time. Every payload size limits the stock’s combined payload '
         'to at most 64 MiB. The measured G1 heap is 512 MiB. The paired control uses one producer at the same stock size.',
         'Le banc préalloue un stock ArrayBlockingQueue. Chacun des 1, 9 ou 64 producteurs JMH emprunte, remplit, '
         'vérifie et rend une instance à la fois. Le nombre d’instances limite à 64 Mio le total des charges utiles. '
         'Le tas G1 est réglé à 512 Mio. Le témoin utilise un seul producteur avec le même stock.'),
        CHECKOUTS, tuple(scenarios), rounds,
    )


def large_stock_footprint(data):
    directory = data / 'large-stock-heap'
    if not directory.is_dir():
        return None
    paths = set()
    panels = []
    for size in dict.fromkeys(size for size, _ in LARGE_STOCKS):
        rows = []
        for payload, capacity in LARGE_STOCKS:
            if payload != size:
                continue
            samples = []
            for round_no in range(1, 5):
                path = directory / f'{round_no}-large-stock-{payload}-{capacity}.json'
                paths.add(path)
                record = validate_heap(json.loads(path.read_text()), payload, capacity)
                samples.append(record['live_heap_delta_bytes'] / 2**20)
            mode = f'capacity-{capacity}'
            LABELS[mode] = capacity_label(capacity)
            rows.append(report.result(mode, samples))
        panels.append(report.Panel(report.payload(size), tuple(sorted(rows, key=lambda row: row.values[0].median))))
    report.require(paths == set(directory.glob('[1-9]*.json')), 'Incomplete or unexpected large stock heap probes')
    note = (
        'This probe uses the same large stock implementation. It takes five heap samples after explicit GCs before '
        'allocating the stock and five after. The recorded change is the difference between those medians. Four '
        'independent JVMs per case. These numbers describe JVM heap use and include the payloads.',
        'La mesure utilise le même stock que le banc de débit. Elle relève cinq fois le tas après des GC explicites '
        'avant d’allouer le stock, puis cinq fois après. L’écart est la différence entre les deux médianes. Quatre '
        'JVM indépendantes par cas. Les chiffres portent sur le tas JVM et incluent les charges utiles.',
    )
    return report.Section('pool-large-stock-heap', ('Live heap of large stocks', 'Tas occupé par les grands stocks'), note,
                          (report.Column(('Heap increase (MiB)', 'Hausse du tas (Mio)'), 2),), tuple(panels),
                          ('large-stock-heap/summary.csv',))


def checkout_policy_experiment(rounds):
    scenarios = []
    policies = {'takeOrWait': 'TakeOrWait', 'takeOrThrow': 'TakeOrThrow', 'takeOrAllocate': 'TakeOrAllocate'}
    stock_labels = {'available': ('stock available', 'stock disponible'), 'empty': ('empty stock', 'stock vide')}
    for policy, method in policies.items():
        for stock in (('available', 'empty') if policy == 'takeOrAllocate' else ('available',)):
            for producers in (1, 3):
                cases = tuple(Case(
                    f'checkout-policy-{policy}-{mode}-{stock}-{producers}', mode, 'baseline',
                    f'bench.PoolCheckoutPolicy.{mode}{method}', producers, {'stock': stock}, '256m',
                ) for mode in ('manual', 'helper'))
                title = report.columns(report.columns((policy, policy), stock_labels[stock]), LABELS[f'producer-{producers}'])
                scenarios.append(Scenario(title, cases, 'manual'))
    return Experiment(
        'checkout-policy', 'pool-checkout-policy', ('Producer checkout helpers', 'Aides à l’emprunt côté producteur'),
        ('Each JMH producer owns a separate ArrayBlockingQueue and fills, checks and returns one 64-byte object per '
         'operation. Each helper has a paired control with the equivalent direct queue calls. Both allocation paths '
         'use the same supplier and compare stocked and deliberately empty cases. Bytes allocated per operation include the fallback object.',
         'Chaque producteur JMH possède sa propre ArrayBlockingQueue. À chaque opération, il remplit, vérifie et rend '
         'une instance de 64 octets. Chaque aide a pour témoin les appels équivalents à la file. Les deux chemins '
         'd’allocation utilisent le même fournisseur, avec le stock disponible puis vide. Les octets alloués par opération incluent l’instance temporaire.'),
        CHECKOUTS, tuple(scenarios), rounds,
    )


def telemetry_experiment(rounds):
    scenarios = []
    for size in TEXT_SIZES:
        cases = tuple(Case(f'telemetry-{size}-{mode}', mode, 'baseline', 'bench.TelemetryFanout.fanout', 1,
                           {'payloadBytes': str(size), 'mode': mode}, '128m') for mode in TEXT_MODES)
        scenarios.append(Scenario(report.payload(size), cases, 'scratchString'))
    note = (
        'The producer formats ASCII NDJSON readings for refrigerated equipment. One worker routes each reading '
        'by device and bay. The other checks timestamps, totals temperatures and fan speeds, and counts alarms. '
        'All cases do the same work. The scratch builder publishes one immutable String per message. '
        'The per-slot builder is reusable when both fixed readers have finished. The RefTracker pool uses two '
        'independent rights to read the same mutable buffer while its content stays fixed.',
        'Le producteur formate des relevés NDJSON pour du matériel de stockage frigorifique. Un worker répartit '
        'les relevés par appareil et par baie. L’autre vérifie les horodatages, cumule les températures et les '
        'vitesses des ventilateurs, puis compte les alertes. Les trois variantes effectuent le même travail. '
        'Le builder local publie une String immuable par message. Le builder par case ressert après le passage '
        'des deux lecteurs fixes. Le pool RefTracker leur donne deux droits sur le même buffer pendant la lecture.',
    )
    return Experiment('text-telemetry', 'pool-telemetry-throughput',
                      ('NDJSON telemetry throughput', 'Débit pour des lots de télémétrie NDJSON'), note,
                      report.VOLUME, tuple(scenarios), rounds)


def telemetry_allocation(data):
    directory = data / 'text-telemetry'
    if not directory.is_dir():
        return None
    experiment = telemetry_experiment(range(1, 5))
    panels = []
    for scenario in experiment.scenarios:
        results = [report.result(case.mode, (run(case.path(directory, rnd), case).allocation
                                             for rnd in experiment.rounds)) for case in scenario.cases]
        panels.append(report.Panel(scenario.title, tuple(sorted(results, key=lambda row: row.values[0].median))))
    return report.Section('pool-telemetry-allocation', ('NDJSON telemetry allocations', 'Allocations en télémétrie NDJSON'),
                          experiment.note, (BYTES_OP,), tuple(panels), (experiment.directory,))


def spsc_capacity_experiment(rounds):
    scenarios = []
    for size in SPSC_PAYLOADS:
        cases = tuple(Case(
            f'spsc-capacity-{depth}-{size}', f'spsc-depth-{depth}', 'baseline', 'bench.SpscCapacity.handoff',
            1, {'capacity': str(depth), 'bytes': str(size)}, '256m',
        ) for depth in SPSC_CAPACITIES)
        scenarios.append(Scenario(report.payload(size), cases, 'spsc-depth-4'))
    note = (
        'One producer, one relay and one asynchronous reader use the same 128-instance pool at every depth. '
        'The relay holds its slot until it returns its right. The asynchronous reader still checks the first '
        'instance after the producer has made another 64 publications. Each result counts fully completed '
        'messages under sustained load, with four slots as the paired control.',
        'Un producteur, un relais et un lecteur asynchrone utilisent le même pool de 128 instances à toutes '
        'les capacités. Le relais garde sa case jusqu’à la restitution de son droit. Le lecteur asynchrone '
        'vérifie encore la première instance après 64 publications supplémentaires. Chaque résultat '
        'compte les messages entièrement traités sous charge continue. Quatre cases servent de témoin apparié.',
    )
    return Experiment('spsc-capacity', 'pool-spsc-capacity', ('SPSC ring capacity', 'Capacité de l’anneau SPSC'),
                      note, report.VOLUME, tuple(scenarios), rounds)


def batch_ownership_experiment(rounds):
    scenarios = []
    for size in GROUP_SIZES:
        cases = tuple(Case(
            f'batch-ownership-{size}-{mode}', mode, 'baseline', 'bench.BatchOwnership.publish', 1,
            {'groupSize': str(size), 'mode': mode}, '256m',
        ) for mode in OWNERSHIP_MODES)
        title = (f'{size} messages per group', f'{size} messages par groupe') if size > 1 else (
            '1 message per group', '1 message par groupe')
        scenarios.append(Scenario(title, cases, 'native'))
    note = (
        'Each Disruptor slot carries a group of 64 B messages. Three fixed readers check every byte. The paired '
        'control uses Disruptor gating alone, while the other cases also track rights per message or per group. '
        'Every mode reuses a group’s backing array together. These comparisons measure accounting costs within '
        'each group size. Throughput counts completed messages.',
        'Chaque case Disruptor contient un groupe de messages de 64 o. Trois lecteurs fixes vérifient tous '
        'les octets. Le témoin apparié utilise seulement les séquences Disruptor. Les autres cas suivent '
        'aussi les droits par message ou par groupe. Dans ce banc, chaque mode réutilise le tableau entier '
        'd’un groupe. Les comparaisons mesurent le coût du suivi pour chaque taille de groupe. Le débit '
        'compte les messages terminés.',
    )
    return Experiment('batch-ownership', 'pool-batch-ownership',
                      ('Ownership by message or group', 'Droits par message ou par groupe'),
                      note, report.VOLUME, tuple(scenarios), rounds)


def parity_experiment(rounds):
    scenarios = []
    for size, pipelines in product((64, 4096), (1, 3)):
        cases = tuple(Case(
            f'stock-{pipelines}-{size}-{mode}-none', mode, 'baseline', 'bench.StockPipeline.handoff', pipelines,
            {'bytes': str(size), 'stock': mode, 'ids': 'none'}, '256m',
        ) for mode in ('arrayBlockingQueue', 'parity'))
        scenarios.append(Scenario(pipeline_label(size, pipelines), cases, 'arrayBlockingQueue'))
    return Experiment(
        'parity', 'pool-parity', ('Per-slot parity versus ArrayBlockingQueue', 'Parité par emplacement face à ArrayBlockingQueue'),
        ('Both modes use RefTracker 0.9, a 16-instance stock, Disruptor for transport and payloads without IDs. '
         'The parity stock has one borrower who remembers which parity it claimed for each slot. '
         'The final holder publishes the next parity with one release store to that slot. '
         'The borrower scans the slots for a new parity with acquire reads. Slot choice has no FIFO ordering.',
         'Les deux modes utilisent RefTracker 0.9, un stock de 16 instances, Disruptor pour le transport et des charges utiles sans identifiant. '
         'Le stock à parité a un seul emprunteur, qui mémorise la parité prise pour chaque emplacement. '
         'Le dernier détenteur publie la parité suivante par une écriture de type release sur cet emplacement. '
         'L’emprunteur cherche la nouvelle parité par des lectures de type acquire. Le choix des emplacements suit l’ordre du balayage.'),
        report.VOLUME, tuple(scenarios), rounds,
    )


def transport_experiment(rounds, minimal):
    modes = ('arrayBlockingQueue', 'disruptor')
    if minimal:
        directory, prefix, benchmark = 'minimal-transport', 'minimal', 'bench.MinimalTransport.handoff'
        title = ('A minimal SPSC transport with RefTracker', 'Transport SPSC minimal avec RefTracker')
        modes += ('spscArray', 'spscLocal')
    else:
        directory, prefix, benchmark = 'transport', 'transport', 'bench.HybridTransport.handoff'
        title = ('Transport with the same RefTracker stock', 'Transport avec le même stock RefTracker')
    scenarios = []
    for size, pipelines in product((64, 4096, 2**20), (1, 3)):
        cases = tuple(Case(
            f'{prefix}-{pipelines}-{size}-{mode}', mode, 'baseline', benchmark, pipelines,
            {'bytes': str(size), 'transport': mode}, '256m',
        ) for mode in modes)
        scenarios.append(Scenario(pipeline_label(size, pipelines), cases, 'arrayBlockingQueue'))

    note = (
        'Each transport uses the same RefTracker 0.9 stock and the same three application threads per pipeline. '
        'The producer assigns a cached text ID and workers transfer owned rights. '
        'The first stage admits at most four messages until the relay finishes. Each path uses active waiting. '
        'Each batch verifies a delayed read after the original transport position has been reused.',
        'Chaque transport utilise le même stock RefTracker 0.9 et les mêmes trois threads par pipeline. '
        'Le producteur affecte un identifiant textuel réutilisé et les workers transfèrent des droits déjà détenus. '
        'Le premier étage admet au plus quatre messages jusqu’à la fin du relais. Chaque chemin utilise l’attente active. '
        'Chaque lot vérifie une lecture retardée après le réemploi de la position d’origine dans le transport.',
    )
    if minimal:
        note = (
            note[0] + ' Both SPSC arrays use a JDK Object[] and VarHandle release/acquire with one publisher '
            'and one relay. ArrayBlockingQueue, Disruptor and the first SPSC variant report relay progress '
            'using an LMAX Sequence. The standalone array keeps each slot occupied until the relay finishes, '
            'so that slot’s release and acquire operations enforce the same four-item limit.',
            note[1] + ' Les deux tableaux SPSC utilisent un Object[] du JDK et des accès release/acquire via '
            'VarHandle, avec un producteur et un relais. ArrayBlockingQueue, Disruptor et la première variante '
            'SPSC publient l’avancement du relais dans un objet Sequence de LMAX. Le tableau autonome garde '
            'chaque emplacement occupé jusqu’à la fin du relais. Les accès release/acquire à cet emplacement '
            'appliquent la même limite de quatre éléments.',
        )
    return Experiment(directory, f'pool-{directory}', title, note, report.VOLUME, tuple(scenarios), rounds)


def run(path, case):
    record, = json.loads(path.read_text(encoding='utf-8'))
    require = report.require
    require(record['benchmark'] == case.benchmark and record['threads'] == case.threads
            and record.get('params', {}) == case.parameters, f'{path}: unexpected JMH parameters')
    measurements = 4
    require(record['forks'] == 1 and record['mode'] == 'thrpt' and record['warmupIterations'] == 3
            and record['measurementIterations'] == measurements and record['warmupTime'] == '250 ms'
            and record['measurementTime'] == '300 ms', f'{path}: unexpected JMH measurement protocol')
    require(set(record['jvmArgs']) == {f'-Xms{case.heap}', f'-Xmx{case.heap}', '-XX:+UseG1GC'},
            f'{path}: unexpected JVM arguments')
    primary = record['primaryMetric']
    values, = primary['rawData']
    score = primary['score']
    require(primary['scoreUnit'] == 'ops/s' and len(values) == measurements
            and all(isfinite(value) and value > 0 for value in values) and isclose(score, mean(values)),
            f'{path}: unexpected throughput or raw iterations')
    allocation = record['secondaryMetrics']['gc.alloc.rate.norm']
    require(allocation['scoreUnit'] == 'B/op' and isfinite(allocation['score']) and allocation['score'] >= 0,
            f'{path}: invalid allocation metric')
    return Run(score, allocation['score'], record['jmhVersion'], record['vmVersion'])


def load(root, only=None):
    sections = []
    versions = set()
    expected = {}
    for experiment in experiments(include_parity=(root / 'parity').is_dir(),
                                  include_minimal_transport=(root / 'minimal-transport').is_dir(),
                                  include_ring_scale=(root / 'ring-scale').is_dir(),
                                  include_pool_topology=(root / 'pool-topology').is_dir(),
                                  include_multi_producer=(root / 'multi-producer').is_dir(),
                                  include_ring_producers=(root / 'ring-producers').is_dir(),
                                  include_large_stock=(root / 'large-stock').is_dir(),
                                  include_checkout_policy=(root / 'checkout-policy').is_dir(),
                                  include_telemetry=(root / 'text-telemetry').is_dir(),
                                  include_spsc_capacity=(root / 'spsc-capacity').is_dir(),
                                  include_batch_ownership=(root / 'batch-ownership').is_dir()):
        if only is not None and experiment.directory not in only:
            continue
        directory = root / experiment.directory
        files = expected.setdefault(directory, set())
        panels = []
        for scenario in experiment.scenarios:
            trials = {}
            for case in scenario.cases:
                observations = []
                for round_no in experiment.rounds:
                    path = case.path(directory, round_no)
                    files.add(path)
                    sample = run(path, case)
                    versions.add((sample.jmh, sample.jvm))
                    observations.append(sample)
                trials[case.mode] = observations
            baseline = trials[scenario.reference]

            def measure(mode):
                group = trials[mode]
                paired = [100 * (other.score / control.score - 1) for other, control in zip(group, baseline)]
                values = [(trial.score for trial in group), (trial.allocation for trial in group), paired]
                if experiment.deliveries:
                    case = next(case for case in scenario.cases if case.mode == mode)
                    readers = int(case.parameters['workers']) if mode == 'shared' else 1
                    values.append((trial.score * readers for trial in group))
                return report.result(mode, *values)

            panels.append(report.Panel(scenario.title, report.ranked(trials, measure, True)))
        paired_title = ('Paired change %', 'Écart apparié %')
        columns = (experiment.metric, BYTES_OP, report.Column(paired_title, 1))
        if experiment.deliveries:
            columns += (report.Column(('Reads/s', 'Lectures/s'), 0, True),)
        sections.append(report.Section(experiment.slug, experiment.title, experiment.note, columns, tuple(panels),
                                       (experiment.directory,)))
    for directory, paths in expected.items():
        raw = {path for path in directory.glob('*.json') if path.name[0].isdigit()}
        report.require(raw == paths, f'{directory}: expected {len(paths)} trials, found {len(raw)}')
    report.require(len(versions) == 1, f'inconsistent JMH or JVM versions: {versions}')
    return tuple(sections), versions.pop(), sum(map(len, expected.values()))


def virtual_worker_sections(data, versions):
    directory = data / 'virtual-workers'
    if not directory.is_dir():
        return (), 0
    layouts = {
        ('64', 'checksum', '1'): ('Checksum · stock 64 · 1 reader', 'Somme de contrôle · stock de 64 · 1 lecteur'),
        ('64', 'sleep1ms', '1'): ('Wait 1 ms · stock 64 · 1 reader', 'Attente 1 ms · stock de 64 · 1 lecteur'),
        ('64', 'checksum', '4'): ('Checksum · stock 64 · 4 readers', 'Somme de contrôle · stock de 64 · 4 lecteurs'),
        ('4096', 'sleep1ms', '1'): ('Wait 1 ms · stock 4,096 · 1 reader', 'Attente 1 ms · stock de 4 096 · 1 lecteur'),
    }
    results = {key: [] for key in layouts}
    allocations = {key: [] for key in layouts}
    expected = set()
    with (directory / 'summary.csv').open(newline='', encoding='utf-8') as stream:
        summary = {(row['max_instances_in_flight'], row['workload'], row['recipients_per_instance'],
                    row['kind'], row['workers']): row
                   for row in csv.DictReader(stream)}
    for trial in WORKER_CASES:
        parameters = trial.parameters
        kind, workers = parameters['kind'], parameters['workers']
        key = (parameters['stockSize'], parameters['workload'], parameters['fanout'])
        mode = f'workers-{kind}-{workers}'
        count = int(workers)
        en = 'worker' if count == 1 else 'workers'
        fr = 'thread' if count == 1 else 'threads'
        name = ('natif' if kind == 'platform' else 'virtuel') + ('' if count == 1 else 's')
        LABELS[mode] = (f'{report.fmt(count, 0, "en")} {kind} {en}', f'{report.fmt(count, 0, "fr")} {fr} {name}')
        paths = [directory / f'{rnd}-{trial.name}-baseline.json' for rnd in WORKER_ROUNDS]
        expected.update(paths)
        case = Case(trial.name, mode, 'baseline', trial.benchmark, 1, parameters, '256m')
        records = [run(path, case) for path in paths]
        report.require(all((sample.jmh, sample.jvm) == versions for sample in records),
                       f'{trial.name}: unexpected JMH or JVM version')
        scores = [sample.score for sample in records]
        allocated = [sample.allocation for sample in records]
        recipients = int(parameters['fanout'])
        result = report.result(mode, scores, (score * recipients for score in scores), allocated)
        results[key].append(result)
        allocations[key].append(report.result(mode, allocated))
        row = summary.pop((*key, kind, workers))
        report.require(int(row['forks']) == len(records)
                       and isclose(float(row['median_instances_per_s']), result.values[0].median)
                       and isclose(float(row['median_alloc_bytes_per_instance']), result.values[2].median),
                       f'{trial.name}: summary differs from the independent JVM observations')
    report.require(not summary and set(directory.glob('[1-9]*.json')) == expected,
                   f'{directory}: unexpected set of worker measurements')

    def panels(records, descending):
        return tuple(report.Panel(title, tuple(sorted(records[key], key=lambda row: row.values[0].median,
                                                     reverse=descending))) for key, title in layouts.items())

    def observed(stock, workers, kind):
        mode = f'workers-{kind}-{workers}'
        return next(row.values[0].median for row in results[stock, 'sleep1ms', '1'] if row.mode == mode)

    capped = observed('64', 4096, 'virtual')
    large = observed('4096', 4096, 'virtual')
    note = (
        'One platform producer dispatches reusable 64 B instances to workers with blocking queues. Workers '
        'verify the payload and return their rights. The wait workload adds a simulated 1 ms wait while the '
        'worker still owns its instance. Each panel uses the indicated number of stock instances and '
        'recipients per publication. Three independent JVMs per cell. The highest worker count is 256 '
        'platform threads and 4,096 virtual threads. Task rates are the publication rate times the number '
        'of recipients. Every task is checked at drain. Allocation is measured across the JVM.',
        'Un producteur natif confie des instances de 64 o à des workers qui attendent dans des files bloquantes. '
        'Les workers vérifient la charge utile et rendent leurs droits. Le scénario d’attente ajoute une '
        'attente simulée de 1 ms pendant laquelle le worker garde son droit. Chaque panneau indique la capacité '
        'du stock et le nombre de destinataires par envoi. Trois JVM indépendantes par cas. Les essais vont '
        'jusqu’à 256 threads natifs et 4 096 threads virtuels. Le débit des tâches est calculé à partir du débit '
        'des publications et du nombre de destinataires. Le banc vérifie toutes les tâches à la fin. '
        'L’allocation est mesurée sur toute la JVM.',
    )
    throughput_note = (
        f'{note[0]} With 4,096 virtual workers and the simulated wait, a stock of 64 instances delivers '
        f'{report.fmt(capped, 0, "en")} publications/s. Increasing the stock to 4,096 instances raises '
        f'the rate to {report.fmt(large, 0, "en")} publications/s.',
        f'{note[1]} Avec 4 096 workers virtuels et l’attente simulée, un stock de 64 instances donne '
        f'{report.fmt(capped, 0, "fr")} publications/s. Un stock de 4 096 instances porte ce débit '
        f'à {report.fmt(large, 0, "fr")} publications/s.',
    )
    summary_path = ('virtual-workers/summary.csv',)
    publications = report.Column(('Publications/s', 'Publications/s'), 0, True)
    tasks = report.Column(('Worker tasks/s', 'Tâches/s'), 0, True)
    publication_allocation = report.Column(('Allocated B/publication', 'Octets alloués/publication'), 1)
    throughput = report.Section('pool-virtual-workers', ('Platform and virtual worker throughput',
                                                        'Débit des workers natifs et virtuels'),
                                throughput_note, (publications, tasks, publication_allocation), panels(results, True), summary_path)
    allocation = report.Section('pool-virtual-allocations', ('Platform and virtual worker allocations',
                                                            'Allocations des workers natifs et virtuels'),
                                 note, (publication_allocation,), panels(allocations, False), summary_path)
    return (throughput, allocation), len(expected)


def signed(value, lang):
    text = f'{value:+.1f}' if round(value, 1) else '0.0'
    return text.replace('.', ',') if lang == 'fr' else text


def ranked_table(section, lang):
    heading = tuple(report.localized(label, lang) for label in (
        ('Scenario', 'Scénario'), ('Rank', 'Rang'), ('Mode', 'Mode'), section.columns[0].heading,
        ('Observed range', 'Étendue observée'), BYTES_OP.heading, section.columns[2].heading,
        ('Paired range %', 'Étendue appariée %'),
        *(column.heading for column in section.columns[3:]),
    ))
    rows = []
    for panel in section.panels:
        for place, item in enumerate(panel.results, 1):
            speed, allocation, paired, *other = item.values
            med, lo, hi = (report.fmt(value, 0, lang) for value in (speed.median, speed.minimum, speed.maximum))
            fields = [report.localized(report.NAMES[item.mode], lang), med, f'{lo} – {hi}',
                      report.fmt(allocation.median, 3, lang), signed(paired.median, lang),
                      f'{signed(paired.minimum, lang)} – {signed(paired.maximum, lang)}']
            fields.extend(report.fmt(value.median, 0, lang) for value in other)
            if report.reftracker(item.mode):
                fields = [report.bold(field) for field in fields]
            rows.append((report.localized(panel.title, lang), str(place), *fields))
    return report.md_table(heading, rows)


def document(sections, extra_sections, versions, count, data, docs, lang):
    title = report.localized(('Pools, transports and workers on Apple M4', 'Pools, transports et workers sur Apple M4'), lang)
    nav = report.localized((
        'English · [Français](benchmarks-m4-pool.fr.md) · [Full M4 campaign](benchmarks-m4.md) · [Memory guide](footprint.md)',
        '[English](benchmarks-m4-pool.md) · Français · [Campagne M4 complète](benchmarks-m4.fr.md) · [Guide mémoire](footprint.fr.md)',
    ), lang)
    intro = report.localized((
        f'These focused comparisons use {count} independent JVMs, JMH {versions[0]} and HotSpot {versions[1]}. '
        'Each scenario is ordered by its unrounded throughput median. The paired change is calculated within each round, '
        'relative to each experiment’s control. '
        'The range records the smallest and largest paired changes. '
        'Three independent pipelines use nine active application threads and three separate stocks. Close results can change order between rounds.',
        f'Ces comparaisons ciblées utilisent {count} JVM indépendantes, JMH {versions[0]} et HotSpot {versions[1]}. '
        'Chaque scénario est trié sur sa médiane de débit non arrondie. L’écart apparié se calcule dans chaque ronde, '
        'par rapport au témoin de chaque expérience. '
        'L’étendue donne le plus petit et le plus grand écart apparié. '
        'Trois pipelines indépendants utilisent neuf threads applicatifs actifs et trois stocks séparés. '
        'Le classement peut varier entre rondes lorsque les résultats sont proches.',
    ), lang)
    contents = [report.localized(section.title, lang) for section in (*sections, *extra_sections)]
    toc = '\n'.join(f'- [{name}](#{report.anchor(name)})' for name in contents)
    result_heading = report.localized(('## Results by workload', '## Résultats par scénario'), lang)
    parts = [f'# {title}', nav, intro, result_heading, toc]
    for section in sections:
        title = report.localized(section.title, lang)
        image = report.render_chart(section, lang, docs / 'charts')
        sources = report.localized(('Raw JMH data', 'Données JMH brutes'), lang)
        path, = section.files
        parts.extend((f'## {title}', report.localized(section.note, lang), f'![{title}](charts/{image})',
                      ranked_table(section, lang), f'[{sources}]({report.link_to(data / path, docs)})'))
    for section in extra_sections:
        title = report.localized(section.title, lang)
        image = report.render_chart(section, lang, docs / 'charts')
        parts.extend((f'## {title}', report.localized(section.note, lang), f'![{title}](charts/{image})',
                      report.summary_table(section, lang), report.data_links(data, section.files, docs)))
    parts.append(report.localized((
        '[Reproduce the stock and transport measurements](../benchmarks/m4_supplements.py) · '
        '[Sweep SPSC capacity](../benchmarks/m4_spsc_capacity.py) · '
        '[Compare ownership by group](../benchmarks/m4_batch_ownership.py) · '
        '[Reproduce NDJSON telemetry](../benchmarks/m4_text_telemetry.py) · '
        '[Reproduce platform and virtual worker throughput](../benchmarks/m4_virtual_workers.py) · '
        '[Tracker and transport footprint](footprint.md)',
        '[Reproduire les mesures de stock et de transport](../benchmarks/m4_supplements.py) · '
        '[Faire varier la capacité SPSC](../benchmarks/m4_spsc_capacity.py) · '
        '[Comparer les droits par groupe](../benchmarks/m4_batch_ownership.py) · '
        '[Reproduire la télémétrie NDJSON](../benchmarks/m4_text_telemetry.py) · '
        '[Reproduire les mesures de débit avec des threads natifs et virtuels](../benchmarks/m4_virtual_workers.py) · '
        '[Empreinte du tracker et des transports](footprint.fr.md)',
    ), lang))
    if (data / 'spsc-capacity').is_dir():
        parts.append(report.localized((
            'With `JAVA_HOME` set, reproduce both SPSC payload sizes from the repository root.',
            'Avec `JAVA_HOME` renseigné, reproduire les deux tailles de messages SPSC depuis la racine du dépôt.',
        ), lang))
        parts.append('```sh\npython3 benchmarks/m4_spsc_capacity.py --payloads 64 4096\n```')
    return '\n\n'.join(parts) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=ROOT / 'benchmarks/results-m4/supplements')
    parser.add_argument('--docs', type=Path, default=ROOT / 'docs')
    parser.add_argument('--validate-only', action='store_true')
    args = parser.parse_args()
    data, docs = args.data.resolve(), args.docs.resolve()
    sections, versions, count = load(data)
    extras = tuple(section for section in (large_stock_footprint(data), telemetry_allocation(data)) if section)
    virtual, worker_trials = virtual_worker_sections(data, versions)
    extras += virtual
    count += worker_trials
    if args.validate_only:
        print(f'{count} supplemental trials validated')
        return
    report.NAMES.update(LABELS)
    (docs / 'charts').mkdir(parents=True, exist_ok=True)
    for lang, name in (('en', 'benchmarks-m4-pool.md'), ('fr', 'benchmarks-m4-pool.fr.md')):
        (docs / name).write_text(document(sections, extras, versions, count, data, docs, lang), encoding='utf-8')
    print(f'{count} supplemental trials · {(len(sections) + len(extras)) * 2} SVG graphs')


if __name__ == '__main__':
    main()
