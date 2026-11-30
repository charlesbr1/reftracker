"""Draw the bilingual ownership walkthroughs used by the architecture guide."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
WIDTH, HEIGHT = 960, 516
PAPER = '#f4f7f9'
CARD = '#ffffff'
INK = '#183343'
MUTED = '#486575'
GRID = '#b9ccd5'
ACTIVE = '#007869'
INSTANCE_A = '#007869'
INSTANCE_B = '#43669d'
TINT_A = '#e2f4ef'
TINT_B = '#e8effa'
DENIED = '#9a3627'
TINT_DENIED = '#fbece6'
PANEL_BOUNDS = ((26, 165), (199, 338), (372, 588), (622, 761), (795, 934))
CHECKOUT_BOUNDS = ((26, 206), (243, 423), (460, 658), (695, 934))
Text = tuple[str, str]


@dataclass(frozen=True)
class Token:
    instance: str
    sequence: int


A0 = Token('A', 0)
B1 = Token('B', 1)
B2 = Token('B', 2)


@dataclass(frozen=True)
class Step:
    title: Text
    caption: Text
    pool: tuple[str, ...]
    producer: Token | None = None
    ring: tuple[Token | None, Token | None] = (None, None)
    relay: Token | None = None
    slow: Token | None = None
    arrows: tuple[int, ...] = ()
    recycling: bool = False
    duration: int = 2000

    def rights(self, instance):
        holders = (self.producer, *self.ring, self.relay, self.slow)
        return sum(token is not None and token.instance == instance for token in holders)


STEPS = (
    Step(('Two instances are ready', 'Deux instances sont prêtes'),
         ('A and B are ready in the application pool. The ring has two slots for references.',
          'A et B sont disponibles dans le pool de l’application. L’anneau offre deux cases pour des références.'),
         ('A', 'B')),
    Step(('The producer borrows A', 'Le producteur emprunte A'),
         ('The producer fills A for sequence 0 while holding its first right.',
          'Le producteur remplit A pour la séquence 0 en détenant son premier droit.'),
         ('B',), producer=A0, arrows=(0,)),
    Step(('Slot 0 carries A', 'La case 0 transporte A'),
         ('Publishing gives the transport the reference and transfers the existing right.',
          'La publication transmet la référence et le droit existant au transport.'),
         ('B',), ring=(A0, None), arrows=(1,)),
    Step(('The relay adds a right', 'Le relais ajoute un droit'),
         ('The relay keeps its own right and gives another to the slow worker. Both can read A.',
          'Le relais garde son droit et en confie un autre au lecteur lent. Tous deux peuvent lire A.'),
         ('B',), relay=A0, slow=A0, arrows=(2, 3), duration=2400),
    Step(('The relay advances', 'Le relais avance'),
         ('The relay finishes reading A, returns its right and advances. The slow worker still owns A.',
          'Le relais finit de lire A, rend son droit et avance. Le lecteur lent garde son droit sur A.'),
         ('B',), slow=A0, duration=2200),
    Step(('Slot 1 carries B', 'La case 1 transporte B'),
         ('The producer borrows B and publishes it at sequence 1. The worker keeps its right to A.',
          'Le producteur emprunte B et la publie à la séquence 1. Le lecteur garde son droit sur A.'),
         (), ring=(None, B1), slow=A0, arrows=(1,)),
    Step(('B returns first', 'B revient en premier'),
         ('The relay processes B at sequence 1 in slot 1. B returns to the pool while A is still checked out.',
          'Le relais traite B à la séquence 1 dans la case 1. B revient au pool alors qu’A est encore empruntée.'),
         ('B',), slow=A0, duration=2600),
    Step(('Slot 0 now carries B', 'La case 0 transporte maintenant B'),
         ('The producer borrows B again. Sequence 2 reuses slot 0 while the worker still holds A from sequence 0.',
          'Le producteur réemprunte B. La séquence 2 réutilise la case 0, alors que le lecteur détient encore A de la séquence 0.'),
         (), ring=(B2, None), slow=A0, arrows=(1,), duration=2900),
    Step(('The delayed read sees A', 'Le lecteur retardé retrouve A'),
         ('The slow worker reads A through its reference. B’s new checkout has already finished.',
          'Le lecteur lent lit A via sa référence. Le nouvel emprunt de B est déjà terminé.'),
         ('B',), slow=A0, duration=2300),
    Step(('A returns after the read', 'A revient après la lecture'),
         ('The slow worker returns A’s last right. A can now go back to the pool.',
          'Le lecteur lent rend le dernier droit sur A. A peut maintenant retourner au pool.'),
         ('A', 'B'), recycling=True, duration=2800),
)


@dataclass(frozen=True)
class CheckoutStep:
    title: Text
    caption: Text
    key: str | None = None
    owner: bool = False
    reader: bool = False
    request: str | None = None
    accepted: bool | None = None
    recycling: bool = False
    duration: int = 2000

    def rights(self):
        return sum((self.owner, self.reader))


CHECKOUT_STEPS = (
    CheckoutStep(('A waits in the pool', 'A est disponible dans le pool'),
                 ('A has no live checkout and no key. No application right is outstanding.',
                  'A n’a aucun emprunt actif ni identifiant. L’application ne détient aucun droit.')),
    CheckoutStep(('The owner assigns numeric zero', 'Le propriétaire affecte le zéro numérique'),
                 ('The owner borrows A, fills it, sets checkout ID 0L and publishes the reference and key.',
                  'Le propriétaire emprunte A, la remplit, lui affecte l’identifiant 0L et publie la référence avec cette clé.'),
                 key='0L', owner=True),
    CheckoutStep(('The exact key adds a right', 'La clé exacte ajoute un droit'),
                 ('The diagnostic calls acquireReference(0L) on A. The live key matches and the call acquires a right.',
                  'Le diagnostic appelle acquireReference(0L) sur A. La clé active correspond et l’appel obtient un droit.'),
                 key='0L', owner=True, reader=True, request='0L', accepted=True, duration=2400),
    CheckoutStep(('The diagnostic keeps A checked out', 'Le diagnostic maintient A hors du pool'),
                 ('The initial owner returns its right. The diagnostic can finish reading under its own right.',
                  'Le propriétaire initial rend son droit. Le diagnostic peut finir de lire grâce à son propre droit.'),
                 key='0L', reader=True, duration=2200),
    CheckoutStep(('The last return rearms A', 'La dernière restitution réarme A'),
                 ('The diagnostic returns the last right. RefTracker clears key 0L and rearms A for the next checkout.',
                  'Le diagnostic rend le dernier droit. RefTracker efface la clé 0L et réarme A pour le prochain emprunt.'),
                 recycling=True, duration=2500),
    CheckoutStep(('A gets a new checkout', 'Un nouvel emprunt commence sur A'),
                 ('The owner borrows the same instance A and assigns a fresh key, 7L.',
                  'Le propriétaire réemprunte la même instance A et lui affecte une nouvelle clé, 7L.'),
                 key='7L', owner=True),
    CheckoutStep(('The old key is refused', 'L’ancienne clé est refusée'),
                 ('A delayed request still carries 0L. The live key is 7L, so that request acquires no right.',
                  'Une demande retardée porte encore 0L. La clé active vaut 7L, donc la demande n’obtient aucun droit.'),
                 key='7L', owner=True, request='0L', accepted=False, duration=2900),
    CheckoutStep(('The new key succeeds', 'La nouvelle clé permet l’acquisition'),
                 ('A request carrying 7L matches the live checkout. The diagnostic now holds a right to read A.',
                  'Une demande avec 7L correspond à l’emprunt actif. Le diagnostic détient maintenant un droit de lecture sur A.'),
                 key='7L', owner=True, reader=True, request='7L', accepted=True, duration=2400),
    CheckoutStep(('The original right is returned', 'Le droit initial est rendu'),
                 ('The diagnostic still holds its right after the owner returns the original right.',
                  'Le diagnostic détient encore son droit après la restitution du droit initial.'),
                 key='7L', reader=True, duration=2100),
    CheckoutStep(('A returns and clears key 7L', 'A revient au pool après la fermeture de 7L'),
                 ('When the diagnostic returns the last right, the checkout ends and A is ready to be reused.',
                  'Quand le diagnostic rend le dernier droit, l’emprunt se termine et A est prête à être réutilisée.'),
                 recycling=True, duration=2800),
)


def local(text, language):
    return text[language == 'fr']


def font_directory():
    module = find_spec('matplotlib')
    if module is None or module.origin is None:
        raise RuntimeError('Install Matplotlib or pass --font-dir with DejaVu Sans fonts')
    return Path(module.origin).parent / 'mpl-data' / 'fonts' / 'ttf'


def typefaces(directory):
    regular = directory / 'DejaVuSans.ttf'
    bold = directory / 'DejaVuSans-Bold.ttf'
    return {
        'title': ImageFont.truetype(bold, size=31),
        'step': ImageFont.truetype(bold, size=23),
        'label': ImageFont.truetype(bold, size=16),
        'caption': ImageFont.truetype(regular, size=17),
        'small': ImageFont.truetype(regular, size=14),
    }


def arrow(draw, points, color, width):
    draw.line(points, fill=color, width=width, joint='curve')
    (x0, y0), (x, y) = points[-2:]
    if y == y0:
        direction = 1 if x > x0 else -1
        head = ((x, y), (x - 7 * direction, y - 4), (x - 7 * direction, y + 4))
    else:
        direction = 1 if y > y0 else -1
        head = ((x, y), (x - 4, y - 7 * direction), (x + 4, y - 7 * direction))
    draw.polygon(head, fill=color)


def token_chip(draw, x, y, token, fonts):
    instance = token.instance if isinstance(token, Token) else token
    color = INSTANCE_A if instance == 'A' else INSTANCE_B
    background = TINT_A if instance == 'A' else TINT_B
    text = f'#{token.sequence}' if isinstance(token, Token) else ''
    width = 62 if text else 34
    draw.rounded_rectangle((x, y - 16, x + width, y + 16), radius=11, fill=background)
    draw.text((x + 17, y), instance, anchor='mm', fill=color, font=fonts['label'])
    if text:
        draw.text((x + 32, y), text, anchor='lm', fill=INK, font=fonts['small'])


def lane(draw, bounds, name, content, fonts):
    left, right = bounds
    draw.rounded_rectangle((left, 148, right, 339), radius=16, fill=CARD, outline=GRID, width=1)
    draw.text(((left + right) // 2, 177), name, anchor='mm', font=fonts['label'], fill=INK)
    for token, y in content:
        if token is None:
            draw.text(((left + right) // 2, y), '—', anchor='mm', font=fonts['small'], fill=MUTED)
        else:
            chip_width = 62 if isinstance(token, Token) else 34
            token_chip(draw, (left + right - chip_width) // 2, y, token, fonts)


def ring_lane(draw, slots, language, fonts):
    bounds = PANEL_BOUNDS[2]
    left, right = bounds
    lane(draw, bounds, local(('SPSC ring', 'Anneau SPSC'), language), (), fonts)
    prefix = local(('Slot', 'Case'), language)
    for index, token in enumerate(slots):
        y = 227 + 58 * index
        draw.rounded_rectangle((left + 14, y - 23, right - 14, y + 23), radius=9, outline=GRID, width=1)
        draw.text((left + 25, y), f'{prefix} {index}', anchor='lm', font=fonts['small'], fill=MUTED)
        if token is None:
            draw.text((right - 56, y), '—', anchor='mm', font=fonts['small'], fill=MUTED)
        else:
            token_chip(draw, right - 88, y, token, fonts)


def wrap(draw, text, font, width):
    words = text.split()
    line = words[0]
    output = []
    for word in words[1:]:
        new = f'{line} {word}'
        if draw.textlength(new, font=font) <= width:
            line = new
        else:
            output.append(line)
            line = word
    output.append(line)
    return output


def begin_frame(title, step_title, index, total, language, fonts):
    image = Image.new('RGB', (WIDTH, HEIGHT), PAPER)
    draw = ImageDraw.Draw(image)
    draw.text((26, 30), local(title, language), font=fonts['title'], fill=INK)
    draw.rounded_rectangle((26, 87, 75, 117), radius=8, fill=ACTIVE)
    draw.text((50, 102), f'{index}/{total}', anchor='mm', font=fonts['small'], fill=CARD)
    draw.text((88, 102), local(step_title, language), anchor='lm', font=fonts['step'], fill=INK)
    return image, draw


def draw_footer(draw, rights, caption, language, fonts):
    title = local(('Outstanding rights', 'Droits en cours'), language)
    draw.text((26, 381), title, anchor='lm', font=fonts['label'], fill=INK)
    for index, (instance, count) in enumerate(rights):
        x = 224 + index * 78
        color, tint = (INSTANCE_A, TINT_A) if instance == 'A' else (INSTANCE_B, TINT_B)
        draw.rounded_rectangle((x, 365, x + 64, 398), radius=10, fill=tint)
        draw.text((x + 32, 381), f'{instance} · {count}', anchor='mm', font=fonts['label'], fill=color)
    draw.line((26, 414, WIDTH - 26, 414), fill=GRID, width=1)
    lines = wrap(draw, local(caption, language), fonts['caption'], WIDTH - 52)
    for index, line in enumerate(lines):
        draw.text((26, 430 + 23 * index), line, font=fonts['caption'], fill=INK)


def render(step, index, language, fonts):
    title = ('An instance outlives its ring slot', 'Une instance survit au réemploi de sa case')
    image, draw = begin_frame(title, step.title, index, len(STEPS), language, fonts)

    pool = list(step.pool) or [None]
    lane(draw, PANEL_BOUNDS[0], 'Pool', zip(pool, (229, 279)), fonts)
    lane(draw, PANEL_BOUNDS[1], local(('Producer', 'Producteur'), language), ((step.producer, 246),), fonts)
    ring_lane(draw, step.ring, language, fonts)
    lane(draw, PANEL_BOUNDS[3], local(('Relay', 'Relais'), language), ((step.relay, 246),), fonts)
    lane(draw, PANEL_BOUNDS[4], local(('Slow worker', 'Lecteur lent'), language), ((step.slow, 246),), fonts)
    for i, (before, after) in enumerate(zip(PANEL_BOUNDS, PANEL_BOUNDS[1:])):
        active = i in step.arrows
        arrow(draw, ((before[1] + 5, 246), (after[0] - 5, 246)), ACTIVE if active else GRID, 3 if active else 2)
    if step.recycling:
        arrow(draw, ((864, 340), (864, 355), (95, 355), (95, 340)), ACTIVE, 2)

    draw_footer(draw, ((instance, step.rights(instance)) for instance in ('A', 'B')),
                step.caption, language, fonts)
    return image


def render_checkout(step, index, language, fonts):
    title = ('One instance, two checkout IDs', 'Une instance, deux identifiants d’emprunt')
    image, draw = begin_frame(title, step.title, index, len(CHECKOUT_STEPS), language, fonts)
    lane(draw, CHECKOUT_BOUNDS[0], 'Pool', ((None if step.rights() else 'A', 246),), fonts)
    owner = local(('Owner', 'Propriétaire'), language)
    lane(draw, CHECKOUT_BOUNDS[1], owner, (('A' if step.owner else None, 246),), fonts)
    lane(draw, CHECKOUT_BOUNDS[2], 'RefTracker', (), fonts)

    label = local(('Live key', 'Clé active'), language)
    draw.text((559, 221), label, anchor='mm', font=fonts['small'], fill=MUTED)
    key = step.key if step.key is not None else local(('No key', 'Aucune clé'), language)
    draw.rounded_rectangle((488, 239, 630, 283), radius=10, fill=TINT_A if step.key is not None else PAPER)
    draw.text((559, 261), key, anchor='mm', font=fonts['step'], fill=INK)

    item_y = 296 if step.request is not None else 246
    lane(draw, CHECKOUT_BOUNDS[3], local(('Diagnostic', 'Diagnostic'), language),
         (('A' if step.reader else None, item_y),), fonts)
    if step.request is not None:
        color, tint = (ACTIVE, TINT_A) if step.accepted else (DENIED, TINT_DENIED)
        heading = local(('Requested key', 'Clé demandée'), language)
        draw.text((814, 214), f'{heading} {step.request}', anchor='mm', font=fonts['small'], fill=INK)
        status = ('Right acquired', 'Droit acquis') if step.accepted else ('Refused', 'Refusée')
        draw.rounded_rectangle((730, 232, 898, 262), radius=8, fill=tint)
        draw.text((814, 247), local(status, language), anchor='mm', font=fonts['label'], fill=color)
        arrow(draw, ((691, 247), (662, 247)), color, 3)
    if step.recycling:
        arrow(draw, ((814, 340), (814, 355), (116, 355), (116, 340)), ACTIVE, 2)
    draw_footer(draw, (('A', step.rights()),), step.caption, language, fonts)
    return image


def palette_image():
    colors = [ImageColor.getrgb(value) for value in (PAPER, CARD, INK, MUTED, GRID, ACTIVE,
                                                    INSTANCE_B, TINT_A, TINT_B, DENIED, TINT_DENIED)]
    background = ImageColor.getrgb(CARD)
    for value in (INK, MUTED, ACTIVE, INSTANCE_B, GRID, DENIED):
        base = ImageColor.getrgb(value)
        for amount in (0.22, 0.47, 0.72):
            colors.append(tuple(round(left + amount * (right - left)) for left, right in zip(background, base)))
    palette = Image.new('P', (1, 1))
    palette.putpalette([component for color in colors for component in color])
    return palette


def write_animation(path, language, fonts, steps, renderer):
    palette = palette_image()
    frames = [renderer(step, index, language, fonts).quantize(palette=palette, dither=Image.Dither.NONE)
              for index, step in enumerate(steps, 1)]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=[step.duration for step in steps],
                   disposal=1, optimize=True)
    with Image.open(path) as generated:
        if generated.n_frames != len(steps) or generated.size != (WIDTH, HEIGHT):
            raise ValueError(f'incomplete animation {path}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    timelines = {'handoff': (STEPS, render), 'checkout-id': (CHECKOUT_STEPS, render_checkout)}
    parser.add_argument('--out', type=Path, default=ROOT / 'docs/charts')
    parser.add_argument('--font-dir', type=Path)
    parser.add_argument('--timeline', choices=tuple(timelines), help='Select one sequence')
    parser.add_argument('--preview', type=Path, help='Write one PNG instead of generating the GIFs')
    parser.add_argument('--lang', choices=('en', 'fr'), default='fr', help='Language for a preview')
    parser.add_argument('--step', type=int, default=8, help='Step for a preview')
    args = parser.parse_args()
    fonts = typefaces(args.font_dir or font_directory())
    if args.preview:
        steps, renderer = timelines[args.timeline or 'handoff']
        if not 1 <= args.step <= len(steps):
            parser.error(f'--step must be between 1 and {len(steps)} for this timeline')
        renderer(steps[args.step - 1], args.step, args.lang, fonts).save(args.preview)
        return
    args.out.mkdir(parents=True, exist_ok=True)
    selected = (args.timeline,) if args.timeline else timelines
    for timeline in selected:
        steps, renderer = timelines[timeline]
        for language in ('en', 'fr'):
            write_animation(args.out / f'architecture-{timeline}-{language}.gif', language, fonts, steps, renderer)


if __name__ == '__main__':
    main()
