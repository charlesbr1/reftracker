"""Compile each mutation, lift it, then require Lean to reject the designated theorem."""
import os
from pathlib import Path
import re
import subprocess
import sys

directory, build = map(Path, sys.argv[1:])
production = directory / '../../src/main/java/reftracker'
source = (production/'RefTracker.java').read_text()
pool = (production/'PoolCheckout.java').read_text()
jdk = Path(os.environ['JAVA_HOME']) / 'bin'
lean = os.environ['LEAN']
mutants = [
    ('copy the original counter into the clone', 'copy.current = fresh;', 'copy.current = current;',
     'CloneState', 'clone_paths'),
    ('overwrite a live counter in the id setter', 'id = Objects.requireNonNull(key, "key");',
     'current.rights = RIGHT; id = Objects.requireNonNull(key, "key");', 'CounterDecoder', 'compiled_sites'),
    ('invoke recycle twice', 'if (tryRetire()) release();', 'if (tryRetire()) { release(); release(); }',
     'JavaReturns', 'outer_sites'),
    ('return the right before closing the handle', 'T held = item;\n            owner = null;',
     'T held = item;\n            held.releaseReference();\n            owner = null;',
     'BorrowClose', 'clear_before_call'),
    ('omit the return on interrupted close', 'item = null;\n                dropAfterFailure(held, failure);',
     'item = null;', 'BorrowClose', 'forwarding_paths'),
    ('reload the current cell before credit', 'Cell.RIGHTS.getAndAdd(cell, RIGHT);',
     'Cell.RIGHTS.getAndAdd(current, RIGHT);', 'CapturedReceiver', 'inspected'),
    ('throw instead of polling on fallback', 'T instance = stock.poll();', 'T instance = stock.remove();', 'PoolContracts', 'poll_once'),
    ('accept unequal ids', 'numericId == number', 'numericId != number', 'Refinement', 'matching'),
    ('credit three units per right', 'RIGHT * additional', '3L * additional', 'Refinement', 'owned_admission'),
    ('reuse a pinned cell', 'if (cell.pins != 0)', 'if (cell.pins == 0)', 'Refinement', 'extracted_retire'),
    ('grant an expired ticket', 'return ticket == PROBE_LIMIT - 1;', 'return ticket != PROBE_LIMIT - 1;', 'Contracts', 'ticket_gate'),
    ('drop the revival mark', 'Cell.SEALED);', '0L);', 'Contracts', 'probe_accounting'),
    ('take the no-write shortcut for numeric zero', '!zeroId && cell.pins == 0',
     'zeroId && cell.pins == 0', 'Contracts', 'sole_unkeyed_path'),
]
for i, (label, original, replacement, module, theorem) in enumerate(mutants):
    target = pool if original in pool else source
    if target.count(original) != 1:
        raise ValueError(f'{label}: expected one mutation site')
    mutant = build / f'mutant{i}'
    mutant.mkdir()
    (mutant / 'RefTracker.java').write_text(source.replace(original, replacement))
    (mutant / 'PoolCheckout.java').write_text(pool.replace(original, replacement))
    subprocess.run([jdk/'javac', '--release', '21', '-g:none', '-d', mutant, 'RefTracker.java', 'PoolCheckout.java'],
                   check=True, cwd=mutant)
    subprocess.run([sys.executable, directory/'lift.py', jdk/'javap', mutant, 'Lifted.lean'],
                   check=True, cwd=mutant, stdout=subprocess.DEVNULL)
    env = dict(os.environ, LEAN_PATH=os.pathsep.join(map(str, [mutant, build])))
    subprocess.run([lean, '-o', 'Lifted.olean', 'Lifted.lean'], check=True, cwd=mutant, env=env)

    # Only count a Lean error within the intended declaration. Parse/tool failures
    # and failures confined to other theorems are not evidence for this mutation.
    proof = (directory / f'{module}.lean').read_text()
    begin = re.search(rf'^(?:private )?theorem {theorem}\b', proof, re.M)
    end = re.search(r'^\s*$(?=\n\S)', proof[begin.end():], re.M)
    first = proof.count('\n', 0, begin.start()) + 1
    last = proof.count('\n', 0, begin.end() + end.start()) + 1 if end else len(proof.splitlines())
    (mutant / f'{module}.lean').write_text(proof)
    checked = subprocess.run([lean, f'{module}.lean'], cwd=mutant, env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    errors = re.findall(rf'^{module}\.lean:(\d+):\d+: error:', checked.stdout, re.M)
    if checked.returncode == 0 or not any(first <= int(n) <= last for n in errors):
        raise RuntimeError(f'{label}: expected rejection in {theorem}\n{checked.stdout}')
    print(f'PASS: {label} rejected in {theorem}', flush=True)
