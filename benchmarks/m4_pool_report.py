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


ROOT = Path(__file__).resolve().parents[1]
CYCLES = report.Column(('Returns/s', 'Restitutions/s'), 0, True)
BYTES_OP = report.Column(('Allocated B/op', 'Octets alloués/opération'), 3)
LABELS = {
    'baseline': ('Previous RefTracker', 'RefTracker précédent'),
    'sole-fused': ('RefTracker 0.9 fast path', 'RefTracker 0.9 optimisé'),
    'arrayBlockingQueue': ('ArrayBlockingQueue', 'ArrayBlockingQueue'),
    'mpsc': ('JCTools MpscArrayQueue', 'JCTools MpscArrayQueue'),
    'bitmap': ('Shared bitmap', 'Masque de bits partagé'),
    'drainedBitmap': ('Drained bitmap', 'Masque de bits vidé par lot'),
    'flags': ('Per-slot flags', 'Indicateurs par emplacement'),
    'parity': ('Per-slot parity', 'Parité par emplacement'),
    'disruptor': ('Disruptor', 'Disruptor'),
    'spscArray': ('SPSC array with a shared gate', 'Tableau SPSC avec séquence partagée'),
    'spscLocal': ('Standalone SPSC array', 'Tableau SPSC autonome'),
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


def pipeline_label(size, pipelines):
    word = 'pipeline' if pipelines == 1 else 'pipelines'
    multiple = f'{pipelines} {word}'
    return report.columns(report.payload(size), (multiple, multiple))


def core_scenario(name, title, method, threads, params, heap):
    cases = tuple(Case(name, mode, mode, f'bench.{method}', threads, params, heap)
                  for mode in ('baseline', 'sole-fused'))
    return Scenario(title, cases, 'baseline')


def experiments(include_parity=False, include_minimal_transport=False, include_ring_scale=False):
    directory = 'core'
    rounds = range(1, 4)
    yield Experiment(
        directory, 'pool-core-cycles', ('Repeated returns with one holder', 'Restitutions répétées avec un seul détenteur'),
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


def ring_scale_experiment(rounds):
    scenarios = []
    for size, readers in product((64, 4096), (3, 9, 16)):
        cases = tuple(Case(
            f'ring-{readers}-{size}-{mode}', mode, 'baseline', 'bench.ScalableRingFanout.publish', 1,
            {'mode': mode, 'size': str(size), 'readers': str(readers)}, '256m',
        ) for mode in report.RING_MODES)
        title = report.columns(report.payload(size), report.reader_label(readers))
        scenarios.append(Scenario(title, cases, 'native'))
    return Experiment(
        'ring-scale', 'pool-ring-scale', ('Fixed fan-out with more readers', 'Diffusion fixe avec davantage de lecteurs'),
        ('A single publisher sends sixteen messages per batch through the same Disruptor ring. Every reader scans '
         'every payload. The application runs one producer plus 3, 9 or 16 reader threads, with active waiting. '
         'Disruptor-native is the paired control. The ring slot becomes reusable after every fixed reader finishes.',
         'Un seul producteur envoie seize messages par lot dans le même anneau Disruptor. Chaque lecteur parcourt '
         'chaque charge utile. L’application fait tourner un producteur et 3, 9 ou 16 lecteurs en attente active. '
         'Disruptor natif sert de témoin apparié. La case redevient libre quand tous les lecteurs fixes ont terminé.'),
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


def load(root):
    sections = []
    versions = set()
    expected = {}
    for experiment in experiments(include_parity=(root / 'parity').is_dir(),
                                  include_minimal_transport=(root / 'minimal-transport').is_dir(),
                                  include_ring_scale=(root / 'ring-scale').is_dir()):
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
                return report.result(mode, (trial.score for trial in group),
                                     (trial.allocation for trial in group), paired)

            panels.append(report.Panel(scenario.title, report.ranked(trials, measure, True)))
        paired_title = ('Paired change %', 'Écart apparié %')
        columns = (experiment.metric, BYTES_OP, report.Column(paired_title, 1))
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
    ))
    rows = []
    for panel in section.panels:
        for place, item in enumerate(panel.results, 1):
            speed, allocation, paired = item.values
            med, lo, hi = (report.fmt(value, 0, lang) for value in (speed.median, speed.minimum, speed.maximum))
            fields = [report.localized(report.NAMES[item.mode], lang), med, f'{lo} – {hi}',
                      report.fmt(allocation.median, 3, lang), signed(paired.median, lang),
                      f'{signed(paired.minimum, lang)} – {signed(paired.maximum, lang)}']
            if item.mode in ('sole-fused', 'tracked'):
                fields = [report.bold(field) for field in fields]
            rows.append((report.localized(panel.title, lang), str(place), *fields))
    return report.md_table(heading, rows)


def document(sections, versions, count, data, docs, lang):
    title = report.localized(('RefTracker 0.9 pool experiments on Apple M4', 'Expériences RefTracker 0.9 sur le pool, Apple M4'), lang)
    nav = report.localized((
        'English · [Français](benchmarks-m4-pool.fr.md) · [Full M4 campaign](benchmarks-m4.md)',
        '[English](benchmarks-m4-pool.md) · Français · [Campagne M4 complète](benchmarks-m4.fr.md)',
    ), lang)
    intro = report.localized((
        f'These focused comparisons use {count} independent JVMs, JMH {versions[0]} and HotSpot {versions[1]}. '
        'Each scenario is ordered by its unrounded throughput median. The paired change is calculated within each round, '
        'relative to the previous core, ArrayBlockingQueue or Disruptor native, depending on the experiment. '
        'The range records the smallest and largest paired changes. '
        'Three independent pipelines use nine active application threads and three separate stocks. Close results can change order between rounds.',
        f'Ces comparaisons ciblées utilisent {count} JVM indépendantes, JMH {versions[0]} et HotSpot {versions[1]}. '
        'Chaque scénario est trié sur sa médiane de débit non arrondie. L’écart apparié se calcule dans chaque ronde, '
        'par rapport au cœur précédent, à ArrayBlockingQueue ou à Disruptor natif selon l’expérience. '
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
    if args.validate_only:
        print(f'{count} supplemental trials validated')
        return
    report.NAMES.update(LABELS)
    (docs / 'charts').mkdir(parents=True, exist_ok=True)
    for lang, name in (('en', 'benchmarks-m4-pool.md'), ('fr', 'benchmarks-m4-pool.fr.md')):
        (docs / name).write_text(document(sections, versions, count, data, docs, lang), encoding='utf-8')
    print(f'{count} supplemental trials · {len(sections) * 2} SVG graphs')


if __name__ == '__main__':
    main()
