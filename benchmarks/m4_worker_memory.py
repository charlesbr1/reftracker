"""Measure parked platform worker memory with a fixed RefTracker stock."""

import argparse
import csv
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import select
from statistics import median
import subprocess
import tempfile


BENCHMARKS = Path(__file__).resolve().parent
ROOT = BENCHMARKS.parent
WORKER_COUNTS = (0, 2, 16, 32, 64)
ROUNDS = (1, 2, 3, 4)
SEED = 4206
SAMPLES = 5
VM_ARGS = ('-Xms128m', '-Xmx128m', '-XX:+UseG1GC', '-XX:-ExplicitGCInvokesConcurrent', '-XX:-DisableExplicitGC')
STOCK = {'stock_instances': 16, 'payload_bytes': 64, 'worker_mailbox_capacity': 16}


def plan():
    rng = random.Random(SEED)
    for round_no in ROUNDS:
        if round_no % 2:
            order = rng.sample(WORKER_COUNTS, len(WORKER_COUNTS))
        for workers in order if round_no % 2 else reversed(order):
            yield round_no, workers


def save_json(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
    temp.replace(path)


def rss_samples(pid):
    values = []
    for _ in range(SAMPLES):
        output = subprocess.check_output(['ps', '-o', 'rss=', '-p', str(pid)], text=True, timeout=5)
        values.append(int(output.strip()))
    if not all(value > 0 for value in values):
        raise ValueError('Missing process RSS observation')
    return values


def read_phase(process, phase, parked, stream):
    if not select.select([process.stdout], [], [], 20)[0]:
        raise TimeoutError(f'No {phase} signal from JVM')
    line = process.stdout.readline()
    stream.write(line)
    stream.flush()
    report = json.loads(line)
    if report['phase'] != phase or report['parked_workers'] != parked:
        raise ValueError(f'Incorrect JVM phase: {report}')
    report['rss_samples_kib'] = rss_samples(process.pid)
    return report


def delta(record, key):
    return median(record['parked'][key]) - median(record['baseline'][key])


def validate(record, workers):
    if record['workers'] != workers or any(record[key] != value for key, value in STOCK.items()):
        raise ValueError('Incorrect probe configuration')
    for phase, expected in (('baseline', 0), ('parked', workers)):
        report = record[phase]
        if report['phase'] != phase or report['parked_workers'] != expected:
            raise ValueError('Incorrect worker count in phase')
        for key in ('live_heap_samples_bytes', 'rss_samples_kib'):
            if len(report[key]) != SAMPLES or not all(type(value) is int and value > 0 for value in report[key]):
                raise ValueError(f'Invalid {key} in phase {phase}')
    for key in ('thread_stack_size_kib', 'thread_stack_size_origin'):
        if record['baseline'][key] != record['parked'][key]:
            raise ValueError('Stack configuration changed during one JVM')
    if record['live_heap_delta_bytes'] != delta(record, 'live_heap_samples_bytes'):
        raise ValueError('Invalid heap delta')
    if record['rss_delta_kib'] != delta(record, 'rss_samples_kib'):
        raise ValueError('Invalid RSS delta')
    return record


def probe(java, classes, output, round_no, workers):
    file = output / f'{round_no}-workers-{workers}.json'
    if file.is_file():
        return validate(json.loads(file.read_text(encoding='utf-8')), workers)
    logfile = file.with_suffix('.log')
    command = [java, *VM_ARGS, '-cp', classes, 'WorkerMemory', str(workers)]
    with logfile.open('a', encoding='utf-8') as log, subprocess.Popen(
            command, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as process:
        try:
            report = {'workers': workers, **STOCK}
            report['baseline'] = read_phase(process, 'baseline', 0, log)
            process.stdin.write('start\n')
            process.stdin.flush()
            report['parked'] = read_phase(process, 'parked', workers, log)
            process.stdin.write('stop\n')
            process.stdin.flush()
            if process.wait(timeout=15):
                raise RuntimeError('JVM failed its teardown')
            report['live_heap_delta_bytes'] = delta(report, 'live_heap_samples_bytes')
            report['rss_delta_kib'] = delta(report, 'rss_samples_kib')
            validate(report, workers)
        except (KeyError, ValueError, OSError, RuntimeError, subprocess.SubprocessError) as error:
            raise RuntimeError(f'Worker probe failed; see {logfile}: {error}') from error
        finally:
            if process.poll() is None:
                process.kill()
    save_json(file, report)
    return report


def write_summary(output, all_results):
    temporary = output / 'summary.csv.tmp'
    with temporary.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream)
        writer.writerow(('workers', 'forks', *STOCK, 'thread_stack_size_kib', 'thread_stack_size_origin',
                         'baseline_live_heap_bytes', 'parked_live_heap_bytes', 'delta_live_heap_bytes',
                         'min_delta_live_heap_bytes', 'max_delta_live_heap_bytes',
                         'baseline_rss_kib', 'parked_rss_kib', 'delta_rss_kib', 'min_delta_rss_kib', 'max_delta_rss_kib'))
        for workers, records in all_results.items():
            stack, = {(r['baseline']['thread_stack_size_kib'], r['baseline']['thread_stack_size_origin']) for r in records}
            row = [workers, len(records), *STOCK.values(), *stack]
            for key, delta_key in (('live_heap_samples_bytes', 'live_heap_delta_bytes'), ('rss_samples_kib', 'rss_delta_kib')):
                changes = [r[delta_key] for r in records]
                row.extend([median(median(r[phase][key]) for r in records) for phase in ('baseline', 'parked')])
                row.extend([median(changes), min(changes), max(changes)])
            writer.writerow(row)
    temporary.replace(output / 'summary.csv')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=ROOT)
    parser.add_argument('--out', type=Path, default=ROOT.parent / 'worker-memory-results')
    parser.add_argument('--list', action='store_true')
    args = parser.parse_args()
    if args.list:
        print(f'Worker counts {WORKER_COUNTS}, {len(ROUNDS)} independent JVMs per count, {SAMPLES} samples per phase')
        return
    if 'JAVA_HOME' not in os.environ:
        parser.error('Set JAVA_HOME')
    jdk = Path(os.environ['JAVA_HOME']).resolve() / 'bin'
    repo = args.repo.resolve()
    source = repo / 'src/main/java/reftracker/RefTracker.java'
    fixture = BENCHMARKS / 'worker-memory/WorkerMemory.java'
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    with (output / '.worker-memory.lock').open('a') as lock, tempfile.TemporaryDirectory() as classes:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('Another worker-memory probe is using this result directory')
        config = {'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
                  'fixture_sha256': hashlib.sha256(fixture.read_bytes()).hexdigest(),
                  'java': subprocess.check_output([jdk / 'java', '--version'], text=True).strip(),
                  'platform': platform.platform(), 'vm_args': list(VM_ARGS), 'stock': STOCK,
                  'rounds': list(ROUNDS), 'worker_counts': list(WORKER_COUNTS), 'seed': SEED, 'samples': SAMPLES}
        manifest = output / 'manifest.json'
        if manifest.is_file() and json.loads(manifest.read_text(encoding='utf-8')) != config:
            parser.error('Probe input or protocol changed; choose another --out')
        save_json(manifest, config)
        subprocess.run([jdk / 'javac', '--release', '21', '-d', classes, source, fixture], check=True)
        results = {workers: [] for workers in WORKER_COUNTS}
        for round_no, workers in plan():
            record = probe(jdk / 'java', classes, output, round_no, workers)
            results[workers].append(record)
            print(round_no, workers, record['live_heap_delta_bytes'], record['rss_delta_kib'], flush=True)
        write_summary(output, results)


if __name__ == '__main__':
    main()
