"""Run the published benchmark protocols in sequence without replacing earlier results."""

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import runpy
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
THIS = Path(__file__).resolve()
SOURCE = 'src/main/java/reftracker/RefTracker.java'
PROTOTYPE = '52d97cd'
PROTOTYPE_INPUTS = ('research/checkout-ids/measure.py', 'research/checkout-ids/CheckoutIds.java',
                    'research/bench/mesurer.py', SOURCE)
HEAP_PILOT_HEAPS = (32, 28, 24, 20, 19, 18, 17, 16)
HEAP_PILOT_MODES = ('tracked', 'gc')
HEAP_PILOT_TIMING = ('64', '256', '0')  # Warmup batches, measured batches, explicit GC interval.
HEAP_PILOT_JVM = ('-XX:+UseG1GC', '-XX:-ExplicitGCInvokesConcurrent', '-XX:+ExitOnOutOfMemoryError')


@dataclass(frozen=True)
class Stage:
    script: str
    products: tuple[tuple[str, str], ...]
    rows: int
    jvms: int
    minutes: float
    options: tuple[str, ...] = ()
    out_flag: str = '--out'
    record_jmh: bool = False


def directory(script, target, rows, jvms, minutes, **options):
    return Stage(script, (('data', target),), rows, jvms, minutes, **options)


STAGES = {
    'ring': directory('benchmarks/ring.py', 'results-ring', 192, 192, 11.5),
    'memory': directory('benchmarks/memory.py', 'results-memory', 576, 192, 2),
    'slow-throughput': Stage('benchmarks/slow.py', (('data/forks.csv', 'results-slow/forks.csv'),
                                                   ('data/jmh.jsonl.gz', 'results-slow/jmh.jsonl.gz')),
                             240, 240, 9.5, ('throughput',)),
    'slow-memory': Stage('benchmarks/slow.py', (('data/forks.csv', 'results-slow/memory.csv'),
                                               ('memory-1m.csv', 'results-slow/memory-1m.csv')),
                         360, 180, 2, ('memory',)),
    'checkout-ids': Stage('research/checkout-ids/measure.py',
                          (('summary.csv', 'research/checkout-ids/public-api.csv'),
                           ('jmh-raw', 'research/checkout-ids/public-api-raw')),
                          40, 40, 1.7, record_jmh=True),
    'text': Stage('benchmarks/text_fanout.py',
                  (('summary.csv', 'results-slow/text-fanout.csv'), ('jmh-raw', 'results-slow/text-fanout-raw')),
                  60, 60, 2.5, record_jmh=True),
    'sustained': directory('benchmarks/sustained_gc.py', 'results-slow/sustained', 48, 8, 9.2),
    'gc-windows': Stage('benchmarks/gc_windows.py', (('data/forks.csv', 'results-slow/gc-windows.csv'),
                                                    ('data/windows.csv.gz', 'results-slow/gc-windows.csv.gz')),
                        32, 32, 2.8),
    'full-gc': directory('benchmarks/full_gc.py', 'results-slow/full-gc', 32, 32, 4.3),
    'netty-pool-control': directory('benchmarks/full_gc.py', 'results-slow/full-gc/pool-control',
                                    18, 18, 2.5, options=('--pool-control',)),
    'g1-heap-pilot': Stage('heap-pilot', (('data/g1-heap-pilot.csv', 'results-slow/full-gc/g1-heap-pilot.csv'),
                                         ('data/logs', 'results-slow/full-gc/g1-heap-pilot-logs')),
                          16, 16, .6),
    'legacy-direct': directory('research/bench/mesurer.py', 'research/bench/mesures', 72, 72, 4.1,
                               out_flag='--resultdir'),
    'legacy-serialized': directory('research/bench/mesurer.py', 'research/bench/mesures-serie', 16, 16, .9,
                                   options=('--serialise', '--rounds', '4', '--seed', '833402'),
                                   out_flag='--resultdir'),
    'legacy-id': directory('research/identifiant/mesurer-id.py', 'research/identifiant/mesures', 12, 12, .7),
    'checkout-id-prototype': Stage('checkout-id-prototype',
                                   (('summary.csv', 'research/checkout-ids/forks.csv'),
                                    ('jmh-raw', 'research/checkout-ids/prototype-raw')),
                                   40, 40, 1.7, record_jmh=True),
}


def utc():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def command_output(*args, optional=False):
    try:
        result = subprocess.run(args, cwd=ROOT, check=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)
        return result.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        if not optional:
            raise
        return None


def machine():
    def sysctl(name):
        return command_output('sysctl', '-n', name, optional=True)

    def number(name):
        value = sysctl(name)
        return int(value) if value and value.isdigit() else None

    return {
        'cpu': sysctl('machdep.cpu.brand_string') or platform.processor(),
        'cores': number('hw.physicalcpu') or os.cpu_count(),
        'performance_cores': number('hw.perflevel0.physicalcpu'),
        'efficiency_cores': number('hw.perflevel1.physicalcpu'),
        'memory_bytes': number('hw.memsize'),
        'model': sysctl('hw.model'),
        'system': platform.system(),
        'system_version': command_output('sw_vers', '-productVersion', optional=True) or platform.release(),
        'system_build': command_output('sw_vers', '-buildVersion', optional=True),
        'architecture': platform.machine(),
    }


def provenance(java):
    inputs = {SOURCE, 'benchmarks/libraries.py', 'research/bench/controler.py',
              'research/bench/bench/Partage.java', 'research/bench/serialise/Partage.java',
              'research/bench/precedent/RefTracker.java', 'research/bench/mail/RefTracker.java',
              'research/source/RefTracker.java', 'research/checkout-ids/CheckoutIds.java', 'research/identifiant/ParId.java'}
    inputs.update(stage.script for stage in STAGES.values() if stage.script.endswith('.py'))
    inputs.update(f'benchmarks/{name}.java' for name in
                  ('FullGc', 'GcWindows', 'HeapFootprint', 'RingFanout', 'SlowHandoff', 'SustainedGc', 'TextFanout'))
    return {
        'git_revision': command_output('git', 'rev-parse', 'HEAD'),
        'source_sha256': digest(ROOT / SOURCE),
        'input_sha256': {p: digest(ROOT / p) for p in sorted(inputs)},
        'prototype_git_revision': command_output('git', 'rev-parse', PROTOTYPE),
        'java_version': command_output(java, '--version'),
        'machine': machine(),
    }


def stage_configuration(name, stage):
    config = {'script': stage.script, 'options': list(stage.options), 'output_flag': stage.out_flag,
              'record_raw_jmh': stage.record_jmh, 'planned_jvms': stage.jvms, 'expected_rows': stage.rows,
              'products': dict(stage.products)}
    if name in ('legacy-direct', 'legacy-serialized'):
        config['candidate_source'] = SOURCE
        config['candidate_transform'] = 'strip-first-package-line'
    elif name == 'checkout-id-prototype':
        config['archived_revision'] = PROTOTYPE
        config['archived_inputs'] = list(PROTOTYPE_INPUTS)
    elif name == 'g1-heap-pilot':
        config['heap_mib'] = list(HEAP_PILOT_HEAPS)
        config['modes'] = list(HEAP_PILOT_MODES)
        config['jvm_options'] = list(HEAP_PILOT_JVM)
        config['warmup_batches'], config['measured_batches'], config['request_every_batches'] = map(int, HEAP_PILOT_TIMING)
    return config


def save_json(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n')
    temporary.replace(path)


def capture_jmh(script, destination, arguments):
    destination.mkdir()
    real_run = subprocess.run
    index = 0

    def run(command, *args, **kwargs):
        nonlocal index
        result = real_run(command, *args, **kwargs)
        if 'org.openjdk.jmh.Main' in command and '-rff' in command and result.returncode == 0:
            source = Path(command[command.index('-rff') + 1])
            observations = json.loads(source.read_text())
            for row in observations:
                row['jvm'] = 'java'
            index += 1
            save_json(destination / f'fork-{index:04d}.json', observations)
        return result

    # These upstream CSV runners reuse one temporary JMH JSON file. Save a copy
    # after each JVM completes, before the upstream runner reuses that path.
    subprocess.run = run
    sys.argv = [str(script), *arguments]
    runpy.run_path(str(script), run_name='__main__')


def run_heap_pilot(deps, directory):
    from libraries import classpath

    directory.mkdir()
    logs = directory / 'logs'
    logs.mkdir()
    jdk = Path(os.environ['JAVA_HOME']) / 'bin'
    cp = classpath(deps)
    with tempfile.TemporaryDirectory() as work, (directory / 'g1-heap-pilot.csv').open('w', newline='') as csv_file:
        subprocess.run([jdk / 'javac', '--release', '21', '-proc:none', '-cp', cp, '-d', work,
                        SOURCE, 'benchmarks/SlowHandoff.java', 'benchmarks/FullGc.java'], check=True, cwd=ROOT)
        writer = csv.writer(csv_file)
        writer.writerow(('requested_heap_mib', 'mode', 'outcome', 'timed_frames', 'full_pauses_including_startup'))
        for heap in HEAP_PILOT_HEAPS:
            for mode in HEAP_PILOT_MODES:
                log = Path(work) / 'gc.log'
                log.unlink(missing_ok=True)
                result = subprocess.run([jdk / 'java', f'-Xms{heap}m', f'-Xmx{heap}m', *HEAP_PILOT_JVM,
                                         f'-Xlog:gc=info:file={log}:uptimemillis,level,tags:filecount=0',
                                         '-cp', work + os.pathsep + cp, 'bench.FullGc', mode, *HEAP_PILOT_TIMING],
                                        capture_output=True, text=True, timeout=75)
                content = log.read_text()
                name = f'{heap}-{mode}'
                (logs / f'{name}.out').write_text(result.stdout + result.stderr)
                with gzip.open(logs / f'{name}.log.gz', 'wt') as archive:
                    archive.write(content)
                if result.returncode:
                    if 'OutOfMemoryError' not in result.stdout + result.stderr:
                        raise RuntimeError(f'{name} failed: {result.stderr or result.stdout}')
                    outcome, frames = 'OutOfMemoryError', ''
                else:
                    _, _, elapsed, frames = map(int, result.stdout.strip().split(','))
                    if elapsed <= 0 or frames != 4096:
                        raise RuntimeError(f'Incomplete heap pilot JVM: {name}')
                    outcome = 'completed'
                writer.writerow((heap, mode, outcome, frames, content.count(' Pause Full ')))
                csv_file.flush()


def prepare_command(name, stage, attempt, deps):
    if stage.script == 'heap-pilot':
        return [sys.executable, THIS, '--heap-pilot', deps, attempt / 'data']

    script = ROOT / stage.script
    if stage.script == 'checkout-id-prototype':
        revision = attempt / 'historical-source'
        for rel in PROTOTYPE_INPUTS:
            path = revision / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            data = subprocess.check_output(['git', 'show', f'{PROTOTYPE}:{rel}'], cwd=ROOT)
            path.write_bytes(data)
        script = revision / 'research/checkout-ids/measure.py'

    args = [*stage.options, '--deps', deps, stage.out_flag, attempt / ('summary.csv' if stage.record_jmh else 'data')]
    if name.startswith('legacy-') and stage.out_flag == '--resultdir':
        package, newline, body = (ROOT / SOURCE).read_bytes().partition(b'\n')
        if package.rstrip(b'\r') != b'package reftracker;' or not newline:
            raise ValueError('Expected the public RefTracker package declaration on the first line')
        candidate = attempt / 'RefTracker.java'
        candidate.write_bytes(body)
        args.extend(('--source', candidate))
    if stage.record_jmh:
        return [sys.executable, THIS, '--capture-jmh', script, attempt / 'jmh-raw', *args]
    return [sys.executable, script, *args]


def collect(name, stage, attempt):
    csv_names = {'full-gc': 'trials.csv', 'netty-pool-control': 'trials.csv', 'sustained': 'intervals.csv',
                 'g1-heap-pilot': 'g1-heap-pilot.csv', 'legacy-direct': 'ordre.csv', 'legacy-serialized': 'ordre.csv'}
    csv_path = attempt / ('summary.csv' if stage.record_jmh else 'data/' + csv_names.get(name, 'forks.csv'))
    with csv_path.open(newline='') as stream:
        reader = csv.DictReader(stream)
        header = reader.fieldnames
        rows = list(reader)
    if len(rows) != stage.rows:
        raise RuntimeError(f'{name} has {len(rows)} of {stage.rows} expected observations')
    if name == 'slow-memory':
        with (attempt / 'memory-1m.csv').open('w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=header, lineterminator='\n')
            writer.writeheader()
            writer.writerows(row for row in rows if int(row['payload_bytes']) == 1048576)
    files = []
    for before, after in stage.products:
        source = attempt / before
        if source.is_dir():
            files.extend((path, Path(after) / path.relative_to(source)) for path in sorted(source.rglob('*')) if path.is_file())
        else:
            files.append((source, Path(after)))
    if stage.record_jmh and len(list((attempt / 'jmh-raw').glob('*.json'))) != stage.jvms:
        raise RuntimeError(f'{name} has missing raw JMH records')
    return files


def install(files, out):
    delivered = {}
    for source, relative in files:
        target = out / relative
        checksum = digest(source)
        if target.exists() and digest(target) != checksum:
            raise FileExistsError(f'Existing result differs from this campaign: {target}')
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_name('.' + target.name + '.partial')
            shutil.copyfile(source, partial)
            partial.replace(target)
        delivered[str(relative)] = checksum
    return delivered


def check_inputs(manifest):
    for path, checksum in manifest['provenance']['input_sha256'].items():
        if not (ROOT / path).is_file() or digest(ROOT / path) != checksum:
            raise RuntimeError(f'Benchmark input changed during the campaign: {path}')


def run_stage(name, stage, out, manifest, deps, environment, runner_hash):
    manifest_path = out / 'manifest.json'
    state = manifest['stages'].get(name)
    config = stage_configuration(name, stage)
    if state and state['configuration'] != config:
        raise RuntimeError(f'Benchmark configuration changed for {name}; choose a new --out')
    if state and state['status'] == 'complete':
        if any(not (out / path).is_file() or digest(out / path) != value for path, value in state['files'].items()):
            raise RuntimeError(f'Completed stage has missing or altered files: {name}')
        print(f'{name}: already complete', flush=True)
        return

    if state and state['status'] == 'prepared':
        attempt = out / state['attempt']
    else:
        check_inputs(manifest)
        scratch = out / 'attempts'
        scratch.mkdir(exist_ok=True)
        attempt = Path(tempfile.mkdtemp(prefix=name + '-', dir=scratch))
        state = {'status': 'running', 'attempt': str(attempt.relative_to(out)), 'started_utc': utc(),
                 'planned_jvms': stage.jvms, 'expected_rows': stage.rows, 'configuration': config,
                 'runner_sha256': runner_hash}
        manifest['stages'][name] = state
        save_json(manifest_path, manifest)
        command = prepare_command(name, stage, attempt, deps)
        print(f'{name}: starting {stage.jvms} JVMs ({attempt.relative_to(out)}/run.log)', flush=True)
        with (attempt / 'run.log').open('w') as log:
            process = subprocess.run(command, cwd=ROOT, env=environment, stdout=log, stderr=subprocess.STDOUT)
        if process.returncode:
            state.update(status='failed', returncode=process.returncode, finished_utc=utc())
            save_json(manifest_path, manifest)
            raise RuntimeError(f'{name} failed. See {attempt / "run.log"}')
    try:
        check_inputs(manifest)
        files = collect(name, stage, attempt)
    except (OSError, ValueError, RuntimeError):
        state.update(status='failed', finished_utc=utc())
        save_json(manifest_path, manifest)
        raise
    state['status'] = 'prepared'
    save_json(manifest_path, manifest)
    state.update(status='complete', finished_utc=utc(), files=install(files, out))
    save_json(manifest_path, manifest)
    print(f'{name}: complete', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, help='Empty output root or an earlier campaign with its manifest')
    parser.add_argument('--deps', type=Path, default=ROOT / 'build/deps')
    parser.add_argument('--stages', nargs='+', choices=tuple(STAGES), default=tuple(STAGES))
    parser.add_argument('--list', action='store_true', help='List coverage and estimate serial runtime without Java')
    args = parser.parse_args()
    if args.list:
        for name in args.stages:
            stage = STAGES[name]
            print(f'{name:22} {stage.jvms:>3} JVMs  ~{stage.minutes:>4.1f} min')
        print(f'Estimated total: {sum(STAGES[name].minutes for name in args.stages):.1f} min')
        return
    if not args.out or not os.environ.get('JAVA_HOME'):
        parser.error('Set JAVA_HOME and provide --out')
    if len(set(args.stages)) != len(args.stages):
        parser.error('--stages must not contain duplicates')

    runner_hash = digest(THIS)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = out / 'manifest.json'
    with (out / '.campaign.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('Another process is running this campaign')
        if not manifest_path.is_file() and any(path.name != '.campaign.lock' for path in out.iterdir()):
            parser.error('Use a fresh output directory or resume an existing campaign')
        environment = {**os.environ, 'PYTHONUNBUFFERED': '1'}
        java = Path(environment['JAVA_HOME']) / 'bin/java'
        observed = provenance(java)
        if manifest_path.is_file():
            manifest = json.loads(manifest_path.read_text())
            for key in ('source_sha256', 'input_sha256', 'java_version', 'machine', 'prototype_git_revision'):
                if manifest['provenance'][key] != observed[key]:
                    parser.error(f'Campaign input changed ({key}); choose a new --out')
        else:
            manifest = {'schema': 2, 'provenance': observed, 'started_utc': utc(), 'stages': {}}
        history = manifest.setdefault('runner_history', [])
        if not any(entry['sha256'] == runner_hash for entry in history):
            history.append({'sha256': runner_hash, 'first_used_utc': utc()})
            save_json(manifest_path, manifest)
        for name in args.stages:
            run_stage(name, STAGES[name], out, manifest, args.deps.resolve(), environment, runner_hash)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--capture-jmh']:
        capture_jmh(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4:])
    elif sys.argv[1:2] == ['--heap-pilot']:
        run_heap_pilot(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        main()
