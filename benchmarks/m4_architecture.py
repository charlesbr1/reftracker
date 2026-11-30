"""Build the bilingual GIFs and interactive walkthroughs for the architecture guide."""
from __future__ import annotations

import argparse
from base64 import b64encode
from dataclasses import dataclass
from importlib.util import find_spec
from io import BytesIO
import json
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
SLOT_Y = (227, 285)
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
    reserved_slot: int | None = None
    handoff: int | None = None
    returning: int | None = None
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
         ('The producer holds the first right and fills A for sequence #0.',
          'Le producteur détient le premier droit et remplit A pour la séquence #0.'),
         ('B',), producer=A0, handoff=0),
    Step(('Slot 0 receives the reference to A', 'La case 0 reçoit la référence vers A'),
         ('The producer puts the reference in slot 0 and transfers its right.',
          'Le producteur dépose la référence dans la case 0 et transfère son droit.'),
         ('B',), ring=(A0, None), handoff=1),
    Step(('The relay receives the existing right', 'Le relais reçoit le droit existant'),
         ('The relay has the reference and the right. Slot 0 stays reserved until the relay finishes.',
          'Le relais reçoit la référence et le droit. La case 0 reste occupée jusqu’à la fin de son traitement.'),
         ('B',), relay=A0, reserved_slot=0, handoff=2, duration=2300),
    Step(('The relay adds a right', 'Le relais ajoute un droit'),
         ('The relay sends A’s reference and an extra right to the slow reader. Both rights are on the same instance.',
          'Le relais transmet la référence de A et un droit supplémentaire au lecteur lent. Les deux droits portent sur la même instance.'),
         ('B',), relay=A0, slow=A0, reserved_slot=0, handoff=3, duration=2600),
    Step(('Slot 0 becomes free', 'La case 0 se libère'),
         ('The relay returns its right and frees slot 0. The slow reader keeps its right to A.',
          'Le relais rend son droit et libère la case 0. Le lecteur lent garde son droit sur A.'),
         ('B',), slow=A0, duration=2200),
    Step(('The producer borrows B', 'Le producteur emprunte B'),
         ('The producer fills B for sequence #1 while the slow reader still holds A.',
          'Le producteur remplit B pour la séquence #1. Le lecteur lent garde son droit sur A.'),
         (), producer=B1, slow=A0, handoff=0),
    Step(('Slot 1 receives the reference to B', 'La case 1 reçoit la référence vers B'),
         ('The producer puts the reference to B in slot 1 and transfers its right.',
          'Le producteur dépose la référence vers B dans la case 1 et transfère son droit.'),
         (), ring=(None, B1), slow=A0, handoff=1),
    Step(('The relay reads B', 'Le relais lit B'),
         ('The relay receives the right to B and reads it. Slot 1 remains reserved during the read.',
          'Le relais reçoit le droit sur B et lit B. La case 1 reste occupée pendant la lecture.'),
         (), relay=B1, slow=A0, reserved_slot=1, handoff=2),
    Step(('B returns first', 'B revient en premier'),
         ('The relay returns the last right to B and frees slot 1. B goes back to the pool before A.',
          'Le relais rend le dernier droit sur B et libère la case 1. B retourne au pool avant A.'),
         ('B',), slow=A0, returning=3, duration=2400),
    Step(('The producer borrows B again', 'Le producteur réemprunte B'),
         ('The producer fills the same instance B for the next publication, sequence #2.',
          'Le producteur remplit la même instance B pour la publication suivante, la séquence #2.'),
         (), producer=B2, slow=A0, handoff=0),
    Step(('Slot 0 now receives B', 'La case 0 reçoit maintenant B'),
         ('Sequence #2 reuses slot 0 for the reference to B. The slow reader still holds A from sequence #0.',
          'La séquence #2 réutilise la case 0 pour la référence vers B. Le lecteur lent garde son droit sur A de la séquence #0.'),
         (), ring=(B2, None), slow=A0, handoff=1, duration=2800),
    Step(('The slow reader reads A', 'Le lecteur lent lit A'),
         ('The reader uses its reference to A. The right protects A through the end of this read.',
          'Le lecteur utilise sa référence vers A. Son droit protège A jusqu’à la fin de cette lecture.'),
         (), ring=(B2, None), slow=A0, duration=2300),
    Step(('A returns after the read', 'A revient après la lecture'),
         ('The slow reader returns A’s last right. A can now go back to the pool.',
          'Le lecteur lent rend le dernier droit sur A. A peut maintenant retourner au pool.'),
         ('A',), ring=(B2, None), returning=4, duration=2800),
)


@dataclass(frozen=True)
class CheckoutStep:
    title: Text
    caption: Text
    key: str | None = None
    producer: bool = False
    reader: bool = False
    request: str | None = None
    accepted: bool | None = None
    borrowing: bool = False
    recycling: bool = False
    duration: int = 2000

    def rights(self):
        return sum((self.producer, self.reader))


CHECKOUT_STEPS = (
    CheckoutStep(('A waits in the pool', 'A est disponible dans le pool'),
                 ('A is available. It has no active ID and no outstanding application right.',
                  'A est disponible. Elle n’a ni identifiant actif ni droit en cours.')),
    CheckoutStep(('The producer assigns ID 0L', 'Le producteur affecte l’identifiant 0L'),
                 ('The producer borrows A, fills it and shares its reference with checkout ID 0L. It keeps its own right.',
                  'Le producteur emprunte A, la remplit et partage sa référence avec l’identifiant 0L. Il garde son droit.'),
                 key='0L', producer=True, borrowing=True),
    CheckoutStep(('The reader acquires a right', 'Le lecteur acquiert un droit'),
                 ('The reader calls acquireReference(0L). The requested ID matches the active checkout and the call succeeds.',
                  'Le lecteur appelle acquireReference(0L). L’identifiant demandé correspond à l’emprunt actif et l’appel réussit.'),
                 key='0L', producer=True, reader=True, request='0L', accepted=True, duration=2500),
    CheckoutStep(('The reader keeps its right', 'Le lecteur garde son droit'),
                 ('The producer returns its right. The reader can finish reading A under its own right.',
                  'Le producteur rend son droit. Le lecteur peut finir de lire A grâce à son propre droit.'),
                 key='0L', reader=True, duration=2200),
    CheckoutStep(('A goes back to the pool', 'A retourne au pool'),
                 ('The reader returns the last right. RefTracker clears ID 0L and rearms A before the pool can lend it again.',
                  'Le lecteur rend le dernier droit. RefTracker efface l’identifiant 0L et réarme A avant le prochain emprunt.'),
                 recycling=True, duration=2500),
    CheckoutStep(('The producer assigns a new ID, 7L', 'Le producteur affecte un nouvel identifiant, 7L'),
                 ('The producer borrows the same instance A and shares its reference with the new ID, 7L.',
                  'Le producteur réemprunte la même instance A et partage sa référence avec le nouvel identifiant, 7L.'),
                 key='7L', producer=True, borrowing=True),
    CheckoutStep(('A request for 0L is refused', 'La demande pour 0L est refusée'),
                 ('The delayed request still carries 0L. The active ID is 7L, so the reader has no right to read A.',
                  'La demande retardée porte encore 0L. L’identifiant actif vaut 7L, donc le lecteur n’obtient aucun droit.'),
                 key='7L', producer=True, request='0L', accepted=False, duration=2900),
    CheckoutStep(('A request for 7L succeeds', 'La demande pour 7L aboutit'),
                 ('The reader acquires a right by requesting the active ID, 7L. The producer still holds its own right.',
                  'Le lecteur obtient un droit en demandant l’identifiant actif, 7L. Le producteur garde son propre droit.'),
                 key='7L', producer=True, reader=True, request='7L', accepted=True, duration=2400),
    CheckoutStep(('The producer returns its right', 'Le producteur rend son droit'),
                 ('The reader still holds the right it acquired with ID 7L.',
                  'Le lecteur détient encore le droit acquis avec l’identifiant 7L.'),
                 key='7L', reader=True, duration=2100),
    CheckoutStep(('A is available again', 'A redevient disponible'),
                 ('The reader returns the last right. RefTracker clears ID 7L and A goes back to the pool.',
                  'Le lecteur rend le dernier droit. RefTracker efface l’identifiant 7L et A retourne au pool.'),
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


def ring_lane(draw, slots, reserved_slot, language, fonts):
    bounds = PANEL_BOUNDS[2]
    left, right = bounds
    lane(draw, bounds, local(('Ring', 'Anneau'), language), (), fonts)
    prefix = local(('Slot', 'Case'), language)
    for index, (token, y) in enumerate(zip(slots, SLOT_Y)):
        reserved = index == reserved_slot
        draw.rounded_rectangle((left + 14, y - 23, right - 14, y + 23), radius=9,
                               fill=PAPER if reserved else CARD, outline=GRID, width=1)
        draw.text((left + 25, y), f'{prefix} {index}', anchor='lm', font=fonts['small'], fill=MUTED)
        if token is None:
            label = local(('In use', 'Occupée') if reserved else ('Free', 'Libre'), language)
            draw.text((right - 56, y), label, anchor='mm', font=fonts['small'], fill=MUTED)
        else:
            token_chip(draw, right - 88, y, token, fonts)


def move_right(draw, before, after, heights):
    start, end = before[1] + 5, after[0] - 5
    source_y, target_y = heights
    x = (start + end) // 2
    points = ((start, source_y), (end, target_y))
    if source_y != target_y:
        points = ((start, source_y), (x, source_y), (x, target_y), (end, target_y))
    arrow(draw, points, ACTIVE, 3)


def move_to_pool(draw, bounds, source):
    x = sum(bounds[source]) // 2
    pool_x = sum(bounds[0]) // 2
    arrow(draw, ((x, 340), (x, 355), (pool_x, 355), (pool_x, 340)), ACTIVE, 2)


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


def draw_footer(draw, rights, caption, language, fonts, legend=None):
    title = local(('Outstanding rights', 'Droits en cours'), language)
    draw.text((26, 381), title, anchor='lm', font=fonts['label'], fill=INK)
    for index, (instance, count) in enumerate(rights):
        x = 224 + index * 78
        color, tint = (INSTANCE_A, TINT_A) if instance == 'A' else (INSTANCE_B, TINT_B)
        draw.rounded_rectangle((x, 365, x + 64, 398), radius=10, fill=tint)
        draw.text((x + 32, 381), f'{instance} · {count}', anchor='mm', font=fonts['label'], fill=color)
    if legend is not None:
        draw.text((416, 381), local(legend, language), anchor='lm', font=fonts['small'], fill=MUTED)
    draw.line((26, 414, WIDTH - 26, 414), fill=GRID, width=1)
    lines = wrap(draw, local(caption, language), fonts['caption'], WIDTH - 52)
    for index, line in enumerate(lines):
        draw.text((26, 430 + 23 * index), line, font=fonts['caption'], fill=INK)


def render(step, index, language, fonts):
    title = ('A stays readable when slot 0 is reused', 'A reste lisible après le réemploi de la case 0')
    image, draw = begin_frame(title, step.title, index, len(STEPS), language, fonts)

    pool = list(step.pool) or [None]
    lane(draw, PANEL_BOUNDS[0], 'Pool', zip(pool, (229, 279)), fonts)
    lane(draw, PANEL_BOUNDS[1], local(('Producer', 'Producteur'), language), ((step.producer, 246),), fonts)
    ring_lane(draw, step.ring, step.reserved_slot, language, fonts)
    lane(draw, PANEL_BOUNDS[3], local(('Relay', 'Relais'), language), ((step.relay, 246),), fonts)
    lane(draw, PANEL_BOUNDS[4], local(('Slow reader', 'Lecteur lent'), language), ((step.slow, 246),), fonts)
    if step.handoff is not None:
        i = step.handoff
        source_y = target_y = 246
        if i == 1:
            target_y = next(y for y, token in zip(SLOT_Y, step.ring) if token is not None)
        if i == 2:
            source_y = SLOT_Y[step.reserved_slot]
        move_right(draw, PANEL_BOUNDS[i], PANEL_BOUNDS[i + 1], (source_y, target_y))
    if step.returning is not None:
        move_to_pool(draw, PANEL_BOUNDS, step.returning)

    draw_footer(draw, ((instance, step.rights(instance)) for instance in ('A', 'B')),
                step.caption, language, fonts, ('A / B = instance     # = sequence', 'A / B = instance     # = séquence'))
    return image


def render_checkout(step, index, language, fonts):
    title = ('One instance, two checkout IDs', 'Une instance, deux identifiants d’emprunt')
    image, draw = begin_frame(title, step.title, index, len(CHECKOUT_STEPS), language, fonts)
    lane(draw, CHECKOUT_BOUNDS[0], 'Pool', ((None if step.rights() else 'A', 246),), fonts)
    producer = local(('Producer', 'Producteur'), language)
    lane(draw, CHECKOUT_BOUNDS[1], producer, (('A' if step.producer else None, 246),), fonts)
    lane(draw, CHECKOUT_BOUNDS[2], 'RefTracker', (), fonts)

    label = local(('Active ID', 'Identifiant actif'), language)
    draw.text((559, 221), label, anchor='mm', font=fonts['small'], fill=MUTED)
    key = step.key if step.key is not None else local(('None', 'Aucun'), language)
    draw.rounded_rectangle((488, 239, 630, 283), radius=10, fill=TINT_A if step.key is not None else PAPER)
    draw.text((559, 261), key, anchor='mm', font=fonts['step'], fill=INK)

    item_y = 296 if step.request is not None else 246
    lane(draw, CHECKOUT_BOUNDS[3], local(('Reader', 'Lecteur'), language),
         (('A' if step.reader else None, item_y),), fonts)
    if step.borrowing:
        move_right(draw, CHECKOUT_BOUNDS[0], CHECKOUT_BOUNDS[1], (246, 246))
    if step.request is not None:
        color, tint = (ACTIVE, TINT_A) if step.accepted else (DENIED, TINT_DENIED)
        heading = local(('Requested ID', 'Identifiant demandé'), language)
        draw.text((814, 214), f'{heading} {step.request}', anchor='mm', font=fonts['small'], fill=INK)
        status = ('Right acquired', 'Droit acquis') if step.accepted else ('Request refused', 'Demande refusée')
        draw.rounded_rectangle((720, 232, 908, 262), radius=8, fill=tint)
        draw.text((814, 247), local(status, language), anchor='mm', font=fonts['label'], fill=color)
        arrow(draw, ((691, 247), (662, 247)), color, 3)
    if step.recycling:
        move_to_pool(draw, CHECKOUT_BOUNDS, 3)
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


def handoff_state(step, language):
    def name(token):
        return f'{token.instance} #{token.sequence}' if token else local(('no right', 'aucun droit'), language)

    slot = local(('Ring slot', 'Case de l’anneau'), language)
    slots = []
    for index, token in enumerate(step.ring):
        if index == step.reserved_slot:
            label = local(('reserved by relay', 'réservée au relais'), language)
        else:
            label = name(token) if token else local(('free', 'libre'), language)
        slots.append((f'{slot} {index}', label))
    pool = ', '.join(step.pool) or local(('empty', 'vide'), language)
    rights = local(('Rights', 'Droits'), language)
    return [('Pool', pool), (local(('Producer', 'Producteur'), language), name(step.producer)),
            *slots, (local(('Relay', 'Relais'), language), name(step.relay)),
            (local(('Slow reader', 'Lecteur lent'), language), name(step.slow)),
            (rights, f'A {step.rights("A")} · B {step.rights("B")}')]


def checkout_state(step, language):
    none = local(('none', 'aucun'), language)
    right = local(('right to A', 'droit sur A'), language)
    no_right = local(('no right', 'aucun droit'), language)
    request = none
    if step.request is not None:
        status = local(('right acquired', 'droit acquis') if step.accepted else ('refused', 'refusé'), language)
        request = f'{step.request} · {status}'
    pool = local(('empty', 'vide'), language) if step.rights() else 'A'
    return [('Pool', pool), (local(('Producer', 'Producteur'), language), right if step.producer else no_right),
            (local(('Active ID', 'Identifiant actif'), language), step.key or none),
            (local(('Requested ID', 'Identifiant demandé'), language), request),
            (local(('Reader', 'Lecteur'), language), right if step.reader else no_right),
            (local(('Rights', 'Droits'), language), f'A {step.rights()}')]


def interactive_frames(timelines, fonts):
    palette = palette_image()
    states = {'handoff': handoff_state, 'checkout-id': checkout_state}
    result = {}
    for language in ('en', 'fr'):
        result[language] = {}
        for timeline, (steps, renderer) in timelines.items():
            frames = []
            for index, step in enumerate(steps, 1):
                image = renderer(step, index, language, fonts).quantize(palette=palette, dither=Image.Dither.NONE)
                with BytesIO() as encoded:
                    image.save(encoded, format='PNG', optimize=True)
                    png = b64encode(encoded.getvalue()).decode('ascii')
                state = states[timeline](step, language)
                frames.append({
                    'title': local(step.title, language),
                    'caption': local(step.caption, language),
                    'alt': ' '.join(f'{label} ({value}).' for label, value in state),
                    'state': state,
                    'duration': step.duration,
                    'png': png,
                })
            result[language][timeline] = frames
    return result


INTERFACE = {
    'title': ('RefTracker architecture', 'Architecture de RefTracker'),
    'intro': (
        'Follow the same reference and rights through each step.',
        'Suivez la même référence et les droits à chaque étape.',
    ),
    'language': ('Language', 'Langue'),
    'timeline': ('Sequence', 'Parcours'),
    'handoff': ('Handoff and ring reuse', 'Passage de main et anneau'),
    'checkout': ('Checkout IDs', 'Identifiants d’emprunt'),
    'controls': ('Playback controls', 'Commandes de lecture'),
    'previous': ('Previous', 'Précédent'),
    'next': ('Next', 'Suivant'),
    'play': ('Play', 'Lire'),
    'pause': ('Pause', 'Pause'),
    'scrub': ('Choose a step', 'Choisir une étape'),
    'position': ('Step {current} of {total}', 'Étape {current} sur {total}'),
    'playing': ('Playing', 'Lecture en cours'),
    'paused': ('Paused', 'En pause'),
    'keys': (
        'Left and Right step through the sequence. Home and End jump to the first and last step. '
        'Space plays or pauses. Escape pauses.',
        'Les flèches gauche et droite changent d’étape. Début et Fin vont à la première et à la dernière étape. '
        'Espace lance la lecture ou la met en pause. Échap met en pause.',
    ),
}


INTERACTIVE_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RefTracker architecture</title>
<style>
  :root { color-scheme: light dark; font-family: system-ui, sans-serif; line-height: 1.45; }
  body { margin: 0; }
  main { max-width: 60rem; padding: clamp(.8rem, 3vw, 1.4rem); margin: auto; }
  h1, h2 { line-height: 1.2; }
  h1 { margin: 0 0 .45rem; }
  #player > p:first-child { margin: .45rem 0; }
  .settings, .controls, .transport-buttons { display: grid; gap: .5rem; }
  .settings { grid-template-columns: minmax(0, 8rem) minmax(0, 1fr); margin: .85rem 0; }
  .settings label, .seek { display: grid; gap: .2rem; min-width: 0; font-weight: 600; font-size: .9rem; }
  button, select { min-width: 0; min-height: 2.75rem; font: inherit; }
  select { width: 100%; padding: 0 .4rem; }
  button { border: 1px solid ButtonText; border-radius: .4rem; padding: .3rem .25rem; cursor: pointer; }
  #play { color: white; background: #146559; border-color: #146559; font-weight: 700; }
  button[aria-disabled="true"] { opacity: .55; cursor: default; }
  :focus-visible { outline: 2px solid currentColor; outline-offset: 3px; }
  .controls { grid-template-columns: minmax(14rem, 1fr) minmax(10rem, 1fr); align-items: end; }
  .transport-buttons { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .seek input { width: 100%; min-width: 0; height: 1.7rem; margin: 0; accent-color: #146559; }
  .status { display: flex; flex-wrap: wrap; gap: .45rem; margin: .6rem 0 .8rem; }
  #position { font-weight: 700; }
  figure { margin: 0; }
  #diagram { display: block; width: 100%; height: auto; border-radius: .45rem; }
  .step-state { display: none; }
  figcaption h2 { margin: .85rem 0 .25rem; font-size: 1.15rem; }
  figcaption p { margin: 0 0 .75rem; }
  .sr-only { position: absolute; width: 1px; height: 1px; padding: 0; overflow: hidden; clip-path: inset(50%); }
  @media (max-width: 40rem) {
    .settings { grid-template-columns: minmax(0, 6rem) minmax(0, 1fr); }
    .controls { grid-template-columns: minmax(0, 1fr); gap: .6rem; }
    #diagram { display: none; }
    .step-state { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .45rem; margin: .7rem 0; }
    .step-state div { padding: .35rem .5rem; border: 1px solid color-mix(in srgb, currentColor 30%, transparent);
                      border-radius: .35rem; overflow-wrap: anywhere; }
    .step-state dt { font-size: .82rem; }
    .step-state dd { margin: 0; font-weight: 700; }
  }
</style>
</head>
<body>
<main>
  <h1 data-message="title">RefTracker architecture</h1>
  <noscript>
    <p>JavaScript is needed for the controls. The architecture guide includes the complete written walkthroughs.</p>
    <p lang="fr">Les commandes nécessitent JavaScript. Le guide d’architecture décrit toutes les étapes par écrit.</p>
  </noscript>
  <section id="player" hidden>
    <p data-message="intro"></p>
    <div class="settings">
      <label><span data-message="language"></span>
        <select id="language"><option value="en" lang="en">English</option><option value="fr" lang="fr">Français</option></select>
      </label>
      <label><span data-message="timeline"></span>
        <select id="timeline"><option value="handoff" data-message="handoff"></option><option value="checkout-id" data-message="checkout"></option></select>
      </label>
    </div>
    <div id="controls" class="controls" role="group" aria-describedby="shortcuts">
      <div class="transport-buttons">
        <button type="button" id="previous" data-message="previous" aria-keyshortcuts="ArrowLeft"></button>
        <button type="button" id="play" aria-keyshortcuts="Space Escape"></button>
        <button type="button" id="next" data-message="next" aria-keyshortcuts="ArrowRight"></button>
      </div>
      <label class="seek"><span data-message="scrub"></span>
        <input type="range" id="seek" min="1" step="1" value="1">
      </label>
    </div>
    <p class="status">
      <span id="position"></span>
      <span aria-hidden="true">·</span>
      <span id="playback-status"></span>
    </p>
    <div id="announcement" class="sr-only" role="status" aria-atomic="true"></div>
    <figure>
      <img id="diagram" alt="" width="960" height="516">
      <figcaption>
        <h2 id="step-title"></h2>
        <p id="caption"></p>
        <dl class="step-state" id="step-state"></dl>
      </figcaption>
    </figure>
    <p id="shortcuts" data-message="keys"></p>
  </section>
</main>
<script type="application/json" id="walkthrough-data"><!-- FRAME DATA --></script>
<script>
"use strict";
const byId = (id) => document.getElementById(id);
const data = JSON.parse(byId("walkthrough-data").textContent);
const languageSelect = byId("language");
const timelineSelect = byId("timeline");
const play = byId("play");
const previous = byId("previous");
const next = byId("next");
const seek = byId("seek");
const diagram = byId("diagram");
const initial = location.hash.slice(1).match(/^(en|fr)(?:-(checkout-id))?$/);
let language = initial ? initial[1]
  : (navigator.language || "").toLowerCase().startsWith("fr") ? "fr" : "en";
let timeline = initial?.[2] || "handoff";
let index = 0;
let timer = null;
let playing = false;
const frames = () => data.frames[language][timeline];
const labels = () => data.interface[language];

function applyLanguage() {
  document.documentElement.lang = language;
  document.title = labels().title;
  languageSelect.value = language;
  for (const item of document.querySelectorAll("[data-message]")) {
    item.textContent = labels()[item.dataset.message];
  }
  byId("controls").setAttribute("aria-label", labels().controls);
}

function imageAndText(announce = false) {
  const steps = frames();
  const frame = steps[index];
  const position = labels().position.replace("{current}", index + 1).replace("{total}", steps.length);
  const status = playing ? labels().playing : labels().paused;
  const image = "data:image/png;base64," + frame.png;
  if (diagram.getAttribute("src") !== image) {
    diagram.src = image;
    byId("step-state").replaceChildren(...frame.state.map(([label, value]) => {
      const row = document.createElement("div");
      const term = document.createElement("dt");
      const detail = document.createElement("dd");
      term.textContent = label;
      detail.textContent = value;
      row.append(term, detail);
      return row;
    }));
  }
  diagram.alt = frame.alt;
  byId("step-title").textContent = frame.title;
  byId("caption").textContent = frame.caption;
  byId("position").textContent = position;
  byId("playback-status").textContent = status;
  seek.max = steps.length;
  seek.value = index + 1;
  seek.setAttribute("aria-valuetext", position + ". " + frame.title);
  previous.setAttribute("aria-disabled", String(index === 0));
  next.setAttribute("aria-disabled", String(index === steps.length - 1));
  play.textContent = playing ? labels().pause : labels().play;
  if (announce) byId("announcement").textContent = position + ". " + frame.title + ". " + status + ".";
}

function pause() {
  clearTimeout(timer);
  playing = false;
}

function goTo(value) {
  pause();
  index = Math.max(0, Math.min(value, frames().length - 1));
  imageAndText(true);
}

function schedule() {
  timer = setTimeout(() => {
    if (index === frames().length - 1) {
      pause();
      imageAndText(true);
    } else {
      index += 1;
      imageAndText();
      schedule();
    }
  }, frames()[index].duration);
}

function togglePlay() {
  if (playing) {
    pause();
    imageAndText(true);
    return;
  }
  if (index === frames().length - 1) index = 0;
  playing = true;
  imageAndText(true);
  schedule();
}

previous.addEventListener("click", () => { if (index > 0) goTo(index - 1); });
next.addEventListener("click", () => { if (index < frames().length - 1) goTo(index + 1); });
play.addEventListener("click", togglePlay);
seek.addEventListener("input", () => goTo(Number(seek.value) - 1));
timelineSelect.addEventListener("change", () => {
  timeline = timelineSelect.value;
  goTo(0);
});
languageSelect.addEventListener("change", () => {
  language = languageSelect.value;
  applyLanguage();
  goTo(index);
});
document.addEventListener("keydown", (event) => {
  if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) return;
  if (event.key === "Escape" && playing) {
    pause();
    imageAndText(true);
    return;
  }
  if (event.target.matches("input, select, textarea, [contenteditable]")) return;
  if (event.key === "ArrowLeft") goTo(index - 1);
  else if (event.key === "ArrowRight") goTo(index + 1);
  else if (event.key === "Home") goTo(0);
  else if (event.key === "End") goTo(frames().length - 1);
  else if (event.key === " " && !event.target.closest("button, a")) {
    if (!event.repeat) togglePlay();
  }
  else return;
  event.preventDefault();
});

applyLanguage();
timelineSelect.value = timeline;
imageAndText();
byId("player").hidden = false;
</script>
</body>
</html>
"""


def write_interactive(path, timelines, fonts):
    frames = interactive_frames(timelines, fonts)
    interface = {language: {key: local(value, language) for key, value in INTERFACE.items()}
                 for language in ('en', 'fr')}
    data = json.dumps({'frames': frames, 'interface': interface}, ensure_ascii=False, separators=(',', ':'))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(INTERACTIVE_HTML.replace('<!-- FRAME DATA -->', data.replace('<', '\\u003c')),
                    encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    timelines = {'handoff': (STEPS, render), 'checkout-id': (CHECKOUT_STEPS, render_checkout)}
    parser.add_argument('--out', type=Path, help='Write assets in this directory instead of the default docs paths')
    parser.add_argument('--font-dir', type=Path)
    parser.add_argument('--timeline', choices=tuple(timelines), help='Select one sequence')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--preview', type=Path, help='Write a preview PNG')
    modes.add_argument('--interactive-only', action='store_true', help='Write only the standalone HTML')
    parser.add_argument('--lang', choices=('en', 'fr'), default='fr', help='Language for a preview')
    parser.add_argument('--step', type=int, default=8, help='Step for a preview')
    args = parser.parse_args()
    if args.interactive_only and args.timeline:
        parser.error('--interactive-only includes both timelines')
    fonts = typefaces(args.font_dir or font_directory())
    if args.preview:
        steps, renderer = timelines[args.timeline or 'handoff']
        if not 1 <= args.step <= len(steps):
            parser.error(f'--step must be between 1 and {len(steps)} for this timeline')
        renderer(steps[args.step - 1], args.step, args.lang, fonts).save(args.preview)
        return
    if not args.interactive_only:
        charts = args.out or ROOT / 'docs/charts'
        charts.mkdir(parents=True, exist_ok=True)
        selected = (args.timeline,) if args.timeline else timelines
        for timeline in selected:
            steps, renderer = timelines[timeline]
            for language in ('en', 'fr'):
                write_animation(charts / f'architecture-{timeline}-{language}.gif', language, fonts, steps, renderer)
    if not args.timeline:
        write_interactive((args.out or ROOT / 'docs') / 'architecture-interactive.html', timelines, fonts)


if __name__ == '__main__':
    main()
