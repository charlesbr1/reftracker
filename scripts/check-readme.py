"""Keep every Java snippet in both READMEs tied to the compiled, exercised example."""
import re
from pathlib import Path
from textwrap import indent

root = Path(__file__).resolve().parents[1]
example = (root / 'examples/WorkerHandoff.java').read_text()
english = None
for name in ('README.md', 'README.fr.md'):
    blocks = re.findall(r'^```java\n(.+?)^```$', (root / name).read_text(), re.M | re.S)
    if not blocks:
        raise SystemExit(f'{name}: missing Java examples')
    for block in blocks:
        if not any(indent(block, ' ' * depth) in example for depth in (4, 8)):
            raise SystemExit(f'{name}: example differs from WorkerHandoff.java\n{block}')
    if english is not None and blocks != english:
        raise SystemExit('The translated README shows different Java examples')
    english = blocks
print(f'Verified {len(english)} Java snippets in each README')
