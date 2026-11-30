"""Keep every Java snippet in both READMEs tied to the compiled, exercised example."""
import re
from pathlib import Path
from textwrap import indent
from urllib.parse import unquote, urlsplit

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

# Include diagrams and data links in both language editions.

public_docs = [root / 'README.md', root / 'README.fr.md',
               root / 'research/bridge/README.md', *sorted((root / 'docs').glob('*.md'))]
for doc in public_docs:
    for target in re.findall(r'\]\(([^()\s]+)\)', doc.read_text()):
        uri = urlsplit(target)
        if uri.scheme or uri.netloc or not uri.path:
            continue
        if not (doc.parent / unquote(uri.path)).exists():
            raise SystemExit(f'{doc.relative_to(root)}: missing local link {target}')
print(f'Verified local file links in {len(public_docs)} public documents')
