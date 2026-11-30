"""Reproduce stock, transport and pool-scaling comparisons on the current RefTracker."""

import argparse
from dataclasses import asdict, dataclass
import fcntl
from itertools import product
import json
from math import isclose, isfinite
import os
from pathlib import Path
import random
import re
from statistics import mean
import subprocess
import tempfile

from libraries import classpath
from m4_campaign import command_output, digest, machine, save_json, utc


BENCHMARKS = Path(__file__).resolve().parent
ROOT = BENCHMARKS.parent
SOURCE = ROOT / 'src/main/java/reftracker/RefTracker.java'
SEED = 768996
ROUNDS = range(1, 5)
HEAP_ARGS = ('-Xms256m', '-Xmx256m', '-XX:+UseG1GC')
JMH_ARGS = ('-f', '1', '-wi', '3', '-w', '250ms', '-i', '4', '-r', '300ms', '-foe', 'true', '-prof', 'gc')
STOCK_SIZES = (64, 4096)
TRANSPORT_SIZES = (*STOCK_SIZES, 1048576)
RING_MODES = ('native', 'tracked', 'monitor', 'netty', 'jetty', 'gc')
THREAD_COUNTS = (1, 3, 9, 16, 32, 64)


@dataclass(frozen=True)
class Case:
    name: str
    benchmark: str
    pipelines: int
    parameters: dict[str, str]


def cases(fixture, prefix, sizes, mode_key, modes):
    result = []
    for pipelines, size, mode in product((1, 3), sizes, modes):
        name = f'{prefix}-{pipelines}-{size}-{mode}'
        params = {'bytes': str(size), mode_key: mode}
        if mode_key == 'stock':
            name += '-none'
            params['ids'] = 'none'
        result.append(Case(name, f'bench.{fixture}.handoff', pipelines, params))
    return tuple(result)


GROUPS = {
    'stock': cases('StockPipeline', 'stock', STOCK_SIZES, 'stock',
                   ('arrayBlockingQueue', 'mpsc', 'bitmap', 'drainedBitmap', 'flags')),
    'parity': cases('StockPipeline', 'stock', STOCK_SIZES, 'stock', ('arrayBlockingQueue', 'parity')),
    'transport': cases('HybridTransport', 'transport', TRANSPORT_SIZES, 'transport',
                       ('disruptor', 'arrayBlockingQueue')),
    'minimal-transport': cases('MinimalTransport', 'minimal', TRANSPORT_SIZES, 'transport',
                               ('disruptor', 'arrayBlockingQueue', 'spscArray', 'spscLocal')),
    # JMH threads publish. The shared ring state starts its own reader threads.
    'ring-scale': tuple(Case(f'ring-{readers}-{size}-{mode}', 'bench.ScalableRingFanout.publish', 1,
                             {'readers': str(readers), 'size': str(size), 'mode': mode, 'publication': 'single'})
                        for readers, size, mode in product(THREAD_COUNTS, STOCK_SIZES, RING_MODES)),
    'ring-producers': tuple(Case(f'ring-producers-{producers}-{size}-{mode}', 'bench.ScalableRingFanout.publish',
                                 producers, {'readers': '3', 'size': str(size), 'mode': mode, 'publication': 'multi'})
                            for producers, size, mode in product(THREAD_COUNTS, STOCK_SIZES, RING_MODES)),
    'pool-topology': tuple(Case(f'pool-topology-{instances}-{workers}-{sharing}', 'bench.PoolTopology.publish', 1,
                                {'instances': str(instances), 'workers': str(workers), 'sharing': sharing})
                           for instances, workers, sharing in product((1, 16, 64), (1, 3, 9), ('single', 'shared'))
                           if workers > 1 or sharing == 'single'),
    'multi-producer': tuple(Case(f'multi-producer-{instances}-{producers}', 'bench.MultiProducerPool.checkout',
                                 producers, {'instances': str(instances)})
                            for instances, producers in product((1, 16, 64), THREAD_COUNTS)),
}


def plan(group):
    workloads = GROUPS[group]
    rng = random.Random(SEED)
    for round_no in ROUNDS:
        if round_no % 2:
            order = rng.sample(workloads, len(workloads))
        for case in order if round_no % 2 else reversed(order):
            yield round_no, case


def validate(record, case, path):
    if (record['benchmark'] != case.benchmark or record['threads'] != case.pipelines
            or record.get('params', {}) != case.parameters or set(record['jvmArgs']) != set(HEAP_ARGS)
            or record['forks'] != 1 or record['mode'] != 'thrpt' or record['warmupIterations'] != 3
            or record['measurementIterations'] != 4 or record['warmupTime'] != '250 ms'
            or record['measurementTime'] != '300 ms'):
        raise ValueError(f'{path}: unexpected benchmark protocol')
    metric = record['primaryMetric']
    samples, = metric['rawData']
    if (len(samples) != 4 or metric['scoreUnit'] != 'ops/s'
            or not all(isfinite(value) and value > 0 for value in samples)
            or not isclose(metric['score'], mean(samples))):
        raise ValueError(f'{path}: invalid throughput or raw iterations')
    allocation = record['secondaryMetrics']['gc.alloc.rate.norm']
    if allocation['scoreUnit'] != 'B/op' or not isfinite(allocation['score']) or allocation['score'] < 0:
        raise ValueError(f'{path}: invalid allocation metric')
    return metric['score']


def read_result(path, case):
    record, = json.loads(path.read_text(encoding='utf-8'))
    return record, validate(record, case, path)


def trial(jdk, cp, case, round_no, output):
    raw = output / f'{round_no}-{case.name}-baseline.json'
    if raw.is_file():
        _, score = read_result(raw, case)
        return score

    # A failed JVM only leaves a log and partial file. A later invocation can
    # retry that case without replacing completed observations.
    partial = raw.with_suffix('.json.partial')
    command = [jdk / 'java', '-cp', cp, 'org.openjdk.jmh.Main', f'^{re.escape(case.benchmark)}$',
               '-t', str(case.pipelines), *JMH_ARGS, '-jvmArgs', ' '.join(HEAP_ARGS),
               '-rf', 'json', '-rff', partial]
    for key, value in case.parameters.items():
        command.extend(('-p', f'{key}={value}'))
    log = raw.with_suffix('.log')
    with log.open('a', encoding='utf-8') as stream:
        print(f'\n--- {utc()} ---', file=stream, flush=True)
        try:
            subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, check=True, timeout=75)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
            raise RuntimeError(f'{case.name} failed; see {log}') from error
    record, score = read_result(partial, case)
    record['jvm'] = 'java'
    save_json(raw, [record])
    partial.unlink()
    return score


def run_group(group, jdk, cp, base, provenance):
    output = base / group
    output.mkdir(exist_ok=True)
    manifest = output / 'manifest.json'
    config = {'provenance': provenance, 'cases': [asdict(case) for case in GROUPS[group]],
              'rounds': list(ROUNDS), 'seed': SEED, 'jvm_args': list(HEAP_ARGS), 'jmh_args': list(JMH_ARGS)}
    if manifest.is_file():
        state = json.loads(manifest.read_text(encoding='utf-8'))
        if state['configuration'] != config:
            raise ValueError(f'{output}: benchmark input or protocol changed; choose another --out')
    else:
        if any(output.iterdir()):
            raise ValueError(f'{output}: use a fresh result directory')
        state = {'configuration': config, 'started_utc': utc()}
        save_json(manifest, state)

    for round_no, case in plan(group):
        score = trial(jdk, cp, case, round_no, output)
        print(group, round_no, case.name, round(score, 1), flush=True)
    state['completed_utc'] = utc()
    save_json(manifest, state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, help='Result root, with one directory per selected group')
    parser.add_argument('--deps', type=Path, default=ROOT / 'build/deps')
    parser.add_argument('--groups', nargs='+', choices=tuple(GROUPS), default=tuple(GROUPS))
    parser.add_argument('--list', action='store_true', help='List groups and trial counts without running Java')
    args = parser.parse_args()
    if len(args.groups) != len(set(args.groups)):
        parser.error('--groups must not contain duplicates')
    if args.list:
        for group in args.groups:
            print(f'{group}: {len(GROUPS[group])} cases × {len(ROUNDS)} JVMs')
        return
    if not args.out or not os.environ.get('JAVA_HOME'):
        parser.error('Set JAVA_HOME and provide --out')

    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    jdk = Path(os.environ['JAVA_HOME']).resolve() / 'bin'
    fixtures = sorted((BENCHMARKS / 'supplements').glob('*.java'))
    with (output / '.supplements.lock').open('a') as lock, tempfile.TemporaryDirectory() as work:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('Another supplemental campaign is using this result root')
        deps = classpath(args.deps)
        provenance = {'git_revision': command_output('git', 'rev-parse', 'HEAD'),
                      'java_version': command_output(jdk / 'java', '--version'), 'machine': machine(),
                      'source_sha256': digest(SOURCE),
                      'fixture_sha256': {path.name: digest(path) for path in fixtures}}
        subprocess.run([jdk / 'javac', '--release', '21', '-proc:full', '-cp', deps, '-processorpath', deps,
                        '-d', work, SOURCE, *fixtures], check=True)
        cp = os.pathsep.join((work, deps))
        for group in args.groups:
            run_group(group, jdk, cp, output, provenance)


if __name__ == '__main__':
    main()
