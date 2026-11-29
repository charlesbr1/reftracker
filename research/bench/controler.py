"""Verify each JMH fork and rebuild the numerical summaries from raw data."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
from statistics import mean, median


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write(path, header, rows):
    with path.open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)


def median_interval(data):
    """Central order-statistic interval using the two-sided binomial sign law."""
    n = len(data)
    rank = 1
    def coverage(k):
        return 1-2*sum(math.comb(n,b) for b in range(k))/2**n
    while 2*(rank+1) <= n and coverage(rank+1) >= .95:
        rank += 1
    ordered = sorted(data)
    return ordered[rank-1], ordered[-rank], coverage(rank)


def main():
    parser = argparse.ArgumentParser()
    root = Path(__file__).resolve().parent
    parser.add_argument('resultdir', nargs='?', default=root/'mesures', type=Path)
    dest = parser.parse_args().resultdir
    c = json.loads((dest/'protocole.json').read_text())
    for name, expected_sha in c['sources'].items():
        assert digest(dest/'sources'/name/'RefTracker.java') == expected_sha, name
    assert digest(root/c.get('harness_file','bench/Partage.java')) == c['harness']
    reference_name = c['reference']
    ticket_name = c.get('ticketed','NETTY_TICKETS')
    netty_modes = c.get('netty_modes', {'NETTY_TICKETS':'NETTY_TICKETS','NETTY_DIRECT':'NETTY_DIRECT'})
    n = c['rounds']
    with (dest/'ordre.csv').open() as f:
        order = list(csv.DictReader(f))
    assert len(order) == n*len(c['stocks'])*len(c['modes'])
    values = {}
    allocations = {}
    forks = []
    garbage = []
    expected = set()
    for i in range(1,n+1):
        for stock in c['stocks']:
            for mode in c['modes']:
                expected.add((i, stock, mode))
    observed = {(int(r['round']), r['pool'], r['variant']) for r in order}
    assert expected == observed
    assert len(list((dest/'raw').glob('*.json'))) == len(order)
    assert len(list((dest/'raw').glob('*.log'))) == len(order)
    errors_path=dest/'echecs.json'
    failures=json.loads(errors_path.read_text()) if errors_path.exists() else []
    failed = {(r['round'],r['size'],r['mode']) for r in failures}
    assert len(failed)==len(failures) and failed.issubset(expected)
    for r in order:
        i, stock, mode = int(r['round']), r['pool'], r['variant']
        p = dest/'raw'/f'{i}-{stock}-{mode}.json'
        if (i,stock,mode) in failed:
            assert mode=='MAIL_2017' and 'java.lang.AssertionError: Stock exhausted' in p.with_suffix('.log').read_text()
            assert not p.read_text().strip()
            continue
        fork, = json.loads(p.read_text())
        assert '<failure>' not in p.with_suffix('.log').read_text()
        assert fork['benchmark']=='bench.Partage.dispatch'
        assert fork['params']=={'mode':netty_modes.get(mode,'REF_ADOPT'), 'size':stock}
        assert fork['threads']==fork['forks']==1
        assert fork['warmupIterations']==c['warmups'] and fork['measurementIterations']==c['iterations']
        per_iter = f"{c['period_ms']} ms"
        assert fork['measurementTime']==per_iter
        assert fork['warmupTime']==per_iter
        assert set(('-Xms128m','-Xmx128m','-XX:+UseG1GC')).issubset(fork['jvmArgs'])
        met = fork['primaryMetric']
        gc = fork['secondaryMetrics']['gc.alloc.rate.norm']
        assert met['scoreUnit']=='ops/s' and gc['scoreUnit']=='B/op'
        one, = met['rawData']
        by, = gc['rawData']
        assert len(one)==len(by)==c['iterations']
        speed, allocated = mean(one)/1e6, mean(by)
        assert math.isclose(speed, met['score']/1e6)
        assert math.isclose(allocated, gc['score'])
        assert all(math.isfinite(v) and v > 0 for v in one)
        assert all(math.isfinite(v) and v >= 0 for v in by)
        values[stock,mode,i], allocations[stock,mode,i] = speed, allocated
        forks.append((i,stock,mode,speed,allocated))
        metrics=fork['secondaryMetrics']
        count = int(metrics['gc.count']['score'])
        gc_time = metrics['gc.time']['score'] if 'gc.time' in metrics else 0
        assert count >= 0 and gc_time >= 0
        garbage.append((i,stock,mode,allocated,metrics['gc.alloc.rate']['score'],count,gc_time))
    write(dest/'gc-par-jvm.csv',['ronde','octets_utiles','variante','octets_par_message','mio_par_seconde','gc_nombre','gc_temps_ms'],garbage)
    write(dest/'forks.csv',['ronde','pool','variante','M_messages_s','octets_message'], forks)
    summary = []
    paired = []
    for stock in c['stocks']:
        for mode in c['modes']:
            available=[i for i in range(1,n+1) if (i,stock,mode) not in failed]
            if len(available)!=n: continue
            rates = [values[stock,mode,i] for i in available]
            alloc = [allocations[stock,mode,i] for i in available]
            summary.append((stock,mode,median(rates),min(rates),max(rates),median(alloc),min(alloc),max(alloc)))
            controls = [other for other in c['modes'] if other != mode]
            for control in controls:
                if control not in c['modes']:
                    continue
                if len(available)!=n or any((i,stock,control) in failed for i in range(1,n+1)):
                    continue
                reference = [values[stock,control,i] for i in range(1,n+1)]
                differences = [100*(x/y-1) for x,y in zip(rates,reference)]
                lo,hi,coverage = median_interval(differences)
                paired.append((stock,mode,control,100*(median(rates)/median(reference)-1),median(differences),
                               sum(v>0 for v in differences),n,lo,hi,coverage*100,*differences))
    write(dest/'resultats.csv',['pool','variante','M_messages_s','min_fork','max_fork','octets_message',
                                'min_octets','max_octets'],summary)
    write(dest/'paires.csv',['pool','variante','temoin','rapport_medianes_pct','mediane_paire_pct',
                            'rondes_devant','rondes','borne_inf_paire_pct','borne_sup_paire_pct',
                            'couverture_nominale_pct',*[f'ronde_{i}_pct' for i in range(1,n+1)]],paired)
    print(f"{len(order)} JVM, {len(failed)} échecs, {(len(order)-len(failed))*c['iterations']} mesures contrôlées")


if __name__ == '__main__':
    main()
