"""Measure the common acquire-by-id operation under actual contention, with a permanent root."""
import argparse, csv, hashlib, json, os, random, statistics, subprocess, sys, tempfile
from pathlib import Path
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base.parent/'bench'))
from mesurer import dependencies
p=argparse.ArgumentParser()
p.add_argument('--deps',type=Path,default=base/'deps')
p.add_argument('--out',type=Path,required=True)
a=p.parse_args()
out=a.out.resolve()
out.mkdir(parents=True,exist_ok=False)
jdk=Path(os.environ['JAVA_HOME'])/'bin'
cp=dependencies(a.deps)
modes=['MAIL_2017','SANS_WORKER','AVEC_WORKER']
rng=random.Random(32047)
with tempfile.TemporaryDirectory() as d:
    tmp=Path(d)
    sources=[]
    hashes={}
    for name,source in [('mail',base.parent/'bench/mail/RefTracker.java'),('candidate',base.parent/'source/RefTracker.java'),('precedent',base.parent/'bench/precedent/RefTracker.java')]:
        data=source.read_bytes()
        dest=tmp/name/'RefTracker.java'
        dest.parent.mkdir();dest.write_bytes(f'package {name};\n'.encode()+data)
        hashes[name]=hashlib.sha256(data).hexdigest()
        sources.append(dest)
    hashes['harnais']=hashlib.sha256((base/'ParId.java').read_bytes()).hexdigest()
    (out/'versions.json').write_text(json.dumps(hashes,indent=2)+'\n')
    cls=tmp/'classes';cls.mkdir()
    subprocess.run([jdk/'javac','--release','21','-proc:full','-cp',cp,'-processorpath',cp,'-d',cls,*sources,base/'ParId.java'],check=True)
    runs=[]
    label=list(modes);rng.shuffle(label)
    orders=[label[i:]+label[:i] for i in range(3)];rng.shuffle(orders)
    extra=list(modes);rng.shuffle(extra);orders.append(extra)
    for i,order in enumerate(orders,1):
        for mode in order:
            output=out/f'{i}-{mode}.json'
            cmd=[jdk/'java','-cp',str(cls)+os.pathsep+cp,'org.openjdk.jmh.Main','bench.ParId.acquireReadRelease','-p','mode='+mode,'-t','3','-f','1','-wi','4','-w','350ms','-i','5','-r','350ms','-jvmArgs','-Xms128m -Xmx128m -XX:+UseG1GC','-foe','true','-rf','json','-rff',output]
            with output.with_suffix('.log').open('w') as log:subprocess.run(cmd,check=True,stdout=log,stderr=subprocess.STDOUT)
            data,=json.loads(output.read_text())
            assert data['params']['mode']==mode and data['threads']==3 and data['forks']==1
            obs,=data['primaryMetric']['rawData'];assert len(obs)==5
            speed=statistics.mean(obs)/1e6
            runs.append((i,mode,speed))
            print(i,mode,round(speed,3),flush=True)
with (out/'forks.csv').open('w',newline='') as f:
    w=csv.writer(f);w.writerow(['ronde','variante','M_acquisitions_rendues_s']);w.writerows(runs)
for mode in modes:
    sample=[v for _,k,v in runs if k==mode]
    print(mode,'median',round(statistics.median(sample),3),'min/max',min(sample),max(sample))
