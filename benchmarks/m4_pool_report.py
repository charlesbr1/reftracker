"""Report the focused return-path, stock, and transport experiments on M4."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from itertools import product
import json
from math import isclose, isfinite
from pathlib import Path
from statistics import mean

import m4_report as report
from m4_large_stock import PRODUCERS as LARGE_PRODUCERS, STOCKS as LARGE_STOCKS, validate_heap


ROOT = Path(__file__).resolve().parents[1]
CYCLES = report.Column(('Returns/s', 'Restitutions/s'), 0, True)
BYTES_OP = report.Column(('Allocated B/op', 'Octets alloués/opération'), 3)
LABELS = {
    'baseline': ('CAS return control', 'Témoin avec CAS'),
    'sole-fused': ('RefTracker 0.9', 'RefTracker 0.9'),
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
}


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


def core_scenario(name, title, method, threads, params, heap):
    cases = tuple(Case(name, mode, mode, f'bench.{method}', threads, params, heap)
                  for mode in ('baseline', 'sole-fused'))
    return Scenario(title, cases, 'baseline')


def experiments(include_parity=False, include_minimal_transport=False, include_ring_scale=False,
                include_pool_topology=False, include_multi_producer=False, include_ring_producers=False,
                include_large_stock=False, include_checkout_policy=False):
    directory = 'core'
    rounds = range(1, 4)
    yield Experiment(
        directory, 'pool-core-cycles', ('Returning a right', 'Restitution d’un droit'),
        ('One JMH thread repeatedly returns the only right. In the text case it sets a text ID before every return. '
         'Each score covers the measured loop on an already allocated instance.',
         'Un thread JMH rend plusieurs fois le seul droit. Dans le cas avec texte, il définit un identifiant avant chaque retour. '
         'Le débit correspond à la boucle de mesure sur une instance déjà allouée.'),
        CYCLES, (
            core_scenario('recycle-direct', ('Without an ID', 'Sans identifiant'), 'RecycleCycle.direct', 1, {}, '128m'),
            core_scenario('recycle-text', ('With a text ID', 'Avec identifiant texte'), 'RecycleCycle.text', 1, {}, '128m'),
        ), rounds,
    )
    transfer = tuple(core_scenario(
        f'stock-{pipelines}-64-arrayBlockingQueue-none', pipeline_label(64, pipelines), 'StockPipeline.handoff', pipelines,
        {'bytes': '64', 'stock': 'arrayBlockingQueue', 'ids': 'none'}, '256m',
    ) for pipelines in (1, 3))
    fanout = core_scenario('ring-9-64', ('64 B · nine readers', '64 o · neuf lecteurs'), 'RingFanout.publish', 1,
                           {'readers': '9', 'size': '64', 'mode': 'tracked'}, '128m')
    yield Experiment(
        directory, 'pool-core-pipelines', ('Return path with concurrent workers', 'Restitution avec des workers concurrents'),
        ('Each asynchronous pipeline uses ArrayBlockingQueue as its stock and shares 64 B instances without IDs. '
         'The fixed fan-out has one producer and nine readers. Each row measures completed messages.',
         'Chaque pipeline asynchrone utilise ArrayBlockingQueue comme stock et partage des instances de 64 o sans identifiant. '
         'La diffusion fixe regroupe un producteur et neuf lecteurs. Chaque ligne mesure les messages terminés.'),
        report.VOLUME, (*transfer, fanout), rounds,
    )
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
         'These prototypes measure their own stock contract and fixed capacity.',
         'Tous les cas utilisent RefTracker 0.9, Disruptor pour le transport, un stock de 16 instances et des charges utiles sans identifiant. '
         'Chaque pipeline a un seul emprunteur et deux workers qui peuvent rendre le dernier droit. JCTools MPSC suppose un seul emprunteur. '
         'Les masques de bits et les indicateurs par emplacement ont la même hypothèse et choisissent les emplacements sans ordre FIFO. '
         'Les prototypes mesurent leur propre contrat de stock à capacité fixe.'),
        report.VOLUME, stock, rounds,
    )
    if include_parity:
        yield parity_experiment(rounds)
    yield transport_experiment(rounds, minimal=False)
    if include_minimal_transport:
        yield transport_experiment(rounds, minimal=True)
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
        report.VOLUME, tuple(scenarios), rounds,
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
        report.VOLUME, tuple(scenarios), rounds,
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
        report.VOLUME, tuple(scenarios), rounds,
    )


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
    fanout = case.benchmark == 'bench.RingFanout.publish'
    warmups, measurements = (4, 5) if fanout else (3, 4)
    warmup_time, measurement_time = ('350 ms', '350 ms') if fanout else ('250 ms', '300 ms')
    require = report.require
    require(record['benchmark'] == case.benchmark and record['threads'] == case.threads
            and record.get('params', {}) == case.parameters, f'{path}: unexpected JMH parameters')
    require(record['forks'] == 1 and record['mode'] == 'thrpt' and record['warmupIterations'] == warmups
            and record['measurementIterations'] == measurements and record['warmupTime'] == warmup_time
            and record['measurementTime'] == measurement_time, f'{path}: unexpected JMH measurement protocol')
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
                                  include_checkout_policy=(root / 'checkout-policy').is_dir()):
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
            if item.mode in ('sole-fused', 'tracked'):
                fields = [report.bold(field) for field in fields]
            rows.append((report.localized(panel.title, lang), str(place), *fields))
    return report.md_table(heading, rows)


def document(sections, footprint, versions, count, data, docs, lang):
    title = report.localized(('RefTracker 0.9 pool experiments on Apple M4', 'Expériences RefTracker 0.9 sur le pool, Apple M4'), lang)
    nav = report.localized((
        'English · [Français](benchmarks-m4-pool.fr.md) · [Full M4 campaign](benchmarks-m4.md)',
        '[English](benchmarks-m4-pool.md) · Français · [Campagne M4 complète](benchmarks-m4.fr.md)',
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
    parts = [f'# {title}', nav, intro]
    for section in sections:
        title = report.localized(section.title, lang)
        image = report.render_chart(section, lang, docs / 'charts')
        sources = report.localized(('Raw JMH data', 'Données JMH brutes'), lang)
        path, = section.files
        parts.extend((f'## {title}', report.localized(section.note, lang), f'![{title}](charts/{image})',
                      ranked_table(section, lang), f'[{sources}]({report.link_to(data / path, docs)})'))
    if footprint:
        title = report.localized(footprint.title, lang)
        image = report.render_chart(footprint, lang, docs / 'charts')
        parts.extend((f'## {title}', report.localized(footprint.note, lang), f'![{title}](charts/{image})',
                      report.summary_table(footprint, lang), report.data_links(data, footprint.files, docs)))
    parts.append(report.localized((
        '[Reproduce the stock and transport measurements](../benchmarks/m4_supplements.py) · '
        '[Tracker and transport footprint](footprint.md)',
        '[Reproduire les mesures de stock et de transport](../benchmarks/m4_supplements.py) · '
        '[Empreinte du tracker et des transports](footprint.fr.md)',
    ), lang))
    return '\n\n'.join(parts) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=ROOT / 'benchmarks/results-m4/supplements')
    parser.add_argument('--docs', type=Path, default=ROOT / 'docs')
    parser.add_argument('--validate-only', action='store_true')
    args = parser.parse_args()
    data, docs = args.data.resolve(), args.docs.resolve()
    sections, versions, count = load(data)
    footprint = large_stock_footprint(data)
    if args.validate_only:
        print(f'{count} supplemental trials validated')
        return
    report.NAMES.update(LABELS)
    (docs / 'charts').mkdir(parents=True, exist_ok=True)
    for lang, name in (('en', 'benchmarks-m4-pool.md'), ('fr', 'benchmarks-m4-pool.fr.md')):
        (docs / name).write_text(document(sections, footprint, versions, count, data, docs, lang), encoding='utf-8')
    print(f'{count} supplemental trials · {len(sections) * 2} SVG graphs')


if __name__ == '__main__':
    main()
