"""Rebuild readable results after both JMH campaigns."""
import csv
import json
from pathlib import Path
from statistics import median
from subprocess import run
import sys

root=Path(__file__).resolve().parent
modes={'SANS_WORKER':'RefTracker sans Worker', 'AVEC_WORKER':'Version avec Worker',
       'MAIL_2017':'Source originale du mail', 'NETTY':'Netty direct', 'NEUF_GC':'Nouvelles instances / G1',
       'BARRIERE':'Réutilisation après le lot'}
def read(folder,file):
    with (folder/file).open() as f: return list(csv.DictReader(f))
def fmt(val,dec=3):
    return f'{float(val):.{dec}f}'.replace('.',',')
lines=['Comparaison directe sur Apple M2, HotSpot 27.0.1.1, G1, tas fixe de 128 Mio.',
       'Une opération correspond à un message rempli par un producteur puis lu par trois vrais threads.',
       'Chaque lecteur vérifie la séquence et lit tous les octets. Les débits ci-dessous sont en millions de messages/s.','']
for title,folder in [('Restitutions concurrentes',root/'mesures'),('Restitutions sous le même moniteur par objet',root/'mesures-serie')]:
    run([sys.executable,root/'controler.py',folder],check=True)
    cfg=json.loads((folder/'protocole.json').read_text())
    lines+= [f"{title}, {cfg['rounds']} rondes par taille et par mode", 'Taille     Mode                           Débit médian    Octets alloués/message']
    stats={(r['pool'],r['variante']):r for r in read(folder,'resultats.csv')}
    faults=json.loads((folder/'echecs.json').read_text()) if (folder/'echecs.json').exists() else []
    for size in cfg['stocks']:
        for m in cfg['modes']:
            if (size,m) in stats:
                row=stats[size,m]
                lines.append(f"{size:>6}     {modes[m]:<28}   {fmt(row['M_messages_s']):>7}           {fmt(row['octets_message']):>9}")
            else:
                n=sum(f['size']==size and f['mode']==m for f in faults)
                lines.append(f"{size:>6}     {modes[m]:<28}   {n}/{cfg['rounds']} essais invalides (objet absent au retour du lot)")
    lines+= ['','Différences de débit en pourcentage calculées dans chaque ronde, puis résumées par leur médiane.']
    for r in read(folder,'paires.csv'):
        if r['variante']!='SANS_WORKER':continue
        rate=float(r['mediane_paire_pct'])
        lines.append(f"{r['pool']} octets, sans Worker face à {modes[r['temoin']]} : {fmt(rate,2)} %, {r['rondes_devant']}/{r['rondes']} rondes devant.")
    lines.append('')
gc=read(root/'mesures','gc-par-jvm.csv')
for size in ['64','4096']:
    rows=[r for r in gc if r['variante']=='NEUF_GC' and r['octets_utiles']==size]
    lines.append(f"GC neuf à {size} octets : {fmt(median(float(r['mio_par_seconde']) for r in rows),0)} Mio/s alloués, {fmt(median(float(r['gc_nombre']) for r in rows),1)} collectes et {fmt(median(float(r['gc_temps_ms']) for r in rows),1)} ms de temps GC cumulé en médiane par JVM sur cinq itérations de 350 ms.")
lines+=['','Les temps GC proviennent du profil gc de JMH. Ils ne donnent pas de percentile de latence applicative. Les temps du stock, du remplissage, de la publication, du calcul, des rendez-vous et des retours entrent dans le débit. Le mode BARRIERE récupère les 16 trames ensemble, tandis que les modes à compteur peuvent recycler chaque instance séparément. L’expérience NEUF_GC confie uniquement de la mémoire gérée à la JVM.','Méthode et commandes de reproduction dans Protocole.txt ; sources et observations de toutes les JVM dans les deux dossiers de mesures.']
(root/'Resultats.txt').write_text('\n'.join(lines)+'\n')
