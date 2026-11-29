"""Rebuild and run the shared-object dispatch experiment on a complete local JDK."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
import platform
import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
DEPS = [
    ("org.jctools", "jctools-core", "4.0.7", "fab373e48733e00bdf7114edbdb49f54114b0237e088b161c05984a6705fed50"),
    ("io.netty", "netty-common", "4.2.21.Final", "7c501587b9496b79cc65822a4cf53b07b5067ebac9533b8484524b94ab182c74"),
    ("org.openjdk.jmh", "jmh-core", "1.37", "dc0eaf2bbf0036a70b60798c785d6e03a9daf06b68b8edb0f1ba9eb3421baeb3"),
    ("org.openjdk.jmh", "jmh-generator-annprocess", "1.37", "6a5604b5b804e0daca1145df1077609321687734a8b49387e49f10557c186c77"),
    ("net.sf.jopt-simple", "jopt-simple", "5.0.4", "df26cc58f235f477db07f753ba5a3ab243ebe5789d9f89ecf68dd62ea9a66c28"),
    ("org.apache.commons", "commons-math3", "3.6.1", "1e56d7b058d28b65abd256b8458e3885b674c1d588fa43cd7d1cbb9c7ef2b308"),
]
TRACKER = 'REF_ADOPT'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dependencies(directory):
    directory.mkdir(parents=True, exist_ok=True)
    jars = []
    for group, artifact, version, expected in DEPS:
        jar = directory/f'{artifact}-{version}.jar'
        if not jar.is_file():
            url = f"https://repo.maven.apache.org/maven2/{group.replace('.', '/')}/{artifact}/{version}/{jar.name}"
            with urlopen(url, timeout=45) as response:
                binary = response.read()
            if hashlib.sha256(binary).hexdigest() != expected:
                raise ValueError(f'Invalid dependency: {jar.name}')
            jar.write_bytes(binary)
        if sha(jar) != expected:
            raise ValueError(f'Invalid dependency: {jar.name}')
        jars.append(str(jar.resolve()))
    return os.pathsep.join(jars)


def pressure():
    at = datetime.now(timezone.utc).isoformat(timespec='seconds')
    load = os.getloadavg()[0] if hasattr(os, 'getloadavg') else ''
    media = ''
    if platform.system() == 'Darwin':
        listing = subprocess.check_output(['ps','-Ao','pcpu=,comm='],text=True)
        media = sum(float(parts[0]) for line in listing.splitlines()
                    if len(parts := line.split(None, 1)) == 2
                    and parts[1].endswith('/mediaanalysisd'))
    return at,load,media


def run():
    parser=argparse.ArgumentParser()
    parser.add_argument('--deps',type=Path,default=ROOT/'deps')
    parser.add_argument('--source',type=Path,default=ROOT.parent/'source/RefTracker.java')
    parser.add_argument('--resultdir',type=Path,default=ROOT/'mesures')
    parser.add_argument('--rounds',type=int,default=6)
    parser.add_argument('--warmups',type=int,default=4)
    parser.add_argument('--iterations',type=int,default=5)
    parser.add_argument('--period-ms',type=int,default=350)
    parser.add_argument('--seed',type=int,default=563641)
    parser.add_argument('--serialise', action='store_true')
    args=parser.parse_args()
    dest=args.resultdir.resolve()
    if dest.exists() and any(dest.iterdir()): parser.error('Use a new output directory')
    if min(args.rounds,args.iterations,args.warmups,args.period_ms) < 1: parser.error('Invalid run length')
    java=Path(os.environ['JAVA_HOME']).resolve()/'bin'
    cp=dependencies(args.deps)
    modes=['SANS_WORKER','AVEC_WORKER','MAIL_2017','NETTY','NEUF_GC','BARRIERE']
    sizes=['64','4096']
    if args.serialise: modes=['SANS_WORKER','MAIL_2017']
    failures=[]
    inputs={'SANS_WORKER':('candidate',args.source), 'AVEC_WORKER':('precedent',ROOT/'precedent/RefTracker.java'), 'MAIL_2017':('mail',ROOT/'mail/RefTracker.java')}
    harness=ROOT/('serialise/Partage.java' if args.serialise else 'bench/Partage.java')
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp=Path(tmpdir)
        java_sources=[]
        originals={}
        for name,(package,path) in inputs.items():
            code=path.read_bytes()
            originals[name]=code
            target=tmp/package/'RefTracker.java'
            target.parent.mkdir()
            target.write_bytes(f'package {package};\n'.encode()+code)
            java_sources.append(target)
        cls=tmp/'classes'; cls.mkdir()
        subprocess.run([java/'javac','--release','21','-proc:full','-cp',cp,'-processorpath',cp,'-d',cls,*java_sources,harness],check=True)
        dest.mkdir(exist_ok=True,parents=True)
        (dest/'raw').mkdir()
        for name,code in originals.items():
            snapshot=dest/'sources'/name/'RefTracker.java'
            snapshot.parent.mkdir(parents=True)
            snapshot.write_bytes(code)
        cfg={'sources':{k:hashlib.sha256(v).hexdigest() for k,v in originals.items()},
             'harness':sha(harness),'harness_file':str(harness.relative_to(ROOT)),
             'reference':'SANS_WORKER','ticketed':None,'netty_modes':{v:v for v in modes},
             'modes':modes,'stocks':sizes,'rounds':args.rounds,'iterations':args.iterations,'warmups':args.warmups,
             'period_ms':args.period_ms,'seed':args.seed,
             'jdk':subprocess.check_output([java/'java','--version'],text=True).strip(),'platform':platform.platform(),
             'collector':'G1','heap':'128 MiB','sizes_bytes':[int(x) for x in sizes]}
        (dest/'protocole.json').write_text(json.dumps(cfg,indent=2)+'\n'); print(cfg['sources'],flush=True)
        rng=random.Random(args.seed)
        orders={}
        for size in sizes:
            schedule=[]
            while len(schedule)<args.rounds:
                row=list(modes); rng.shuffle(row)
                rotations=[row[i:]+row[:i] for i in range(len(row))]
                rng.shuffle(rotations); schedule.extend(rotations)
            orders[size]=schedule
        fullcp=str(cls)+os.pathsep+cp
        with (dest/'ordre.csv').open('w',newline='') as order_file,(dest/'charge.csv').open('w',newline='') as load_file:
            order=csv.writer(order_file); load=csv.writer(load_file)
            order.writerow(['round','pool','variant'])
            load.writerow(['ronde','octets_utiles','variante','instant','utc','load_1min','mediaanalysisd_pct_cpu'])
            for i in range(args.rounds):
                size_order=list(sizes);rng.shuffle(size_order)
                for size in size_order:
                    for mode in orders[size][i]:
                        batch=[i+1,size,mode]
                        name=f'{i+1}-{size}-{mode}'; out=dest/'raw'/(name+'.json')
                        duration=f'{args.period_ms}ms'
                        cmd=[java/'java','-cp',fullcp,'org.openjdk.jmh.Main','bench.Partage.dispatch',
                             '-p','mode='+mode,'-p','size='+size,'-t','1','-f','1',
                             '-wi',str(args.warmups),'-w',duration,'-i',str(args.iterations),'-r',duration,
                             '-jvmArgs','-Xms128m -Xmx128m -XX:+UseG1GC','-prof','gc','-foe','true','-rf','json','-rff',out]
                        order.writerow(batch);order_file.flush()
                        load.writerow([*batch,'avant',*pressure()])
                        with out.with_suffix('.log').open('w') as log:
                            proc=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT)
                        load.writerow([*batch,'apres',*pressure()]);load_file.flush()
                        if proc.returncode:
                            logged=out.with_suffix('.log').read_text()
                            if args.serialise or mode != 'MAIL_2017' or 'java.lang.AssertionError: Stock exhausted' not in logged:
                                raise RuntimeError('Unexpected failure: '+name)
                            failures.append({'round':i+1,'size':size,'mode':mode,'reason':'Stock exhausted'})
                            (dest/'echecs.json').write_text(json.dumps(failures,indent=2)+'\n')
                            print(name,'ECHEC Stock exhausted',flush=True)
                            continue
                        doc,=json.loads(out.read_text())
                        print(name, f"{doc['primaryMetric']['score']/1e6:.3f}",flush=True)
        subprocess.run([sys.executable,ROOT/'controler.py',dest],check=True)
if __name__=='__main__': run()
