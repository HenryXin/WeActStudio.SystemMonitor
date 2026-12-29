# Pages of Cursor account usage drawn on the 80x160 display.

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from library.cursor_usage import format_tokens

WIDTH = 80
TOP = 27
HEIGHT = 160 - TOP

BG = (12, 14, 20)
LINE = (48, 54, 70)
WHITE = (235, 238, 245)
MUTED = (140, 148, 165)
ACCENT = (120, 170, 255)
GREEN = (110, 220, 150)
ORANGE = (255, 170, 90)
PURPLE = (190, 150, 255)
RED = (255, 110, 110)

MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')
FONT_DIR = Path(__file__).parent.parent / 'res' / 'fonts' / 'fusion-pixel'
_fonts = {}


def _font(size, base=None):
    key = (size, base)
    if key not in _fonts:
        base = base or size
        _fonts[key] = ImageFont.truetype(str(FONT_DIR / f'fusion-pixel-{base}px-monospaced-zh_hans.otf'), size)
    return _fonts[key]


def _date(value):
    return f'{MONTHS[value.month - 1]} {value.day}' if value else 'n/a'


class _Page:
    def __init__(self, title):
        self.image = Image.new('RGB', (WIDTH, HEIGHT), BG)
        self.draw = ImageDraw.Draw(self.image)
        self.draw.fontmode = '1'
        self.center(2, title, ACCENT, 10)
        self.rule(14)

    def text(self, x, y, value, color=WHITE, size=10, anchor='la', base=None):
        self.draw.text((x, y), str(value), font=_font(size, base), fill=color, anchor=anchor)

    def center(self, y, value, color=WHITE, size=10, base=None):
        self.text(WIDTH // 2, y, value, color, size, 'ma', base)

    def row(self, y, label, value, color=WHITE, size=10):
        self.text(4, y, label, MUTED, size)
        self.text(WIDTH - 4, y, value, color, size, 'ra')

    def rule(self, y):
        self.draw.line([4, y, WIDTH - 5, y], fill=LINE)

    def bar(self, y, percent, color=ACCENT, height=5):
        x0, x1 = 4, WIDTH - 5
        self.draw.rectangle([x0, y, x1, y + height - 1], outline=color)
        filled = int((x1 - x0) * max(0.0, min(100.0, percent)) / 100)
        if filled:
            self.draw.rectangle([x0, y, x0 + filled, y + height - 1], fill=color)


def _plan_page(usage):
    page = _Page(f"{usage['plan_name'][:10]} plan")
    page.center(16, f"{usage['percent']:.0f}%", WHITE, 20, base=10)
    page.bar(38, usage['percent'], height=6)
    page.row(47, 'Auto', f"{usage['auto_percent']:.0f}%", GREEN)
    page.bar(59, usage['auto_percent'], GREEN, 3)
    page.row(65, 'API', f"{usage['api_percent']:.0f}%", ORANGE)
    page.bar(77, usage['api_percent'], ORANGE, 3)
    page.rule(84)
    page.row(86, 'From', _date(usage['starts_at']))
    page.row(97, 'Reset', _date(usage['resets_at']))
    resets_at = usage['resets_at']
    if resets_at:
        page.row(108, 'at', resets_at.strftime('%H:%M'))
    return page


def _tokens_page(usage, title, tokens):
    page = _Page(title)
    page.center(18, format_tokens(tokens['total']), WHITE, 20, base=10)
    page.center(40, 'total tokens', MUTED, 8)
    page.rule(52)
    total = tokens['total'] or 1
    for i, (label, key, color) in enumerate((('In', 'input', GREEN), ('Out', 'output', ORANGE),
                                             ('Cache', 'cache', PURPLE))):
        y = 57 + i * 21
        page.row(y, label, format_tokens(tokens[key]), color)
        page.bar(y + 12, tokens[key] * 100 / total, color, 3)
    return page


def _models_page(usage):
    page = _Page('By model')
    models = usage['models']
    if not models:
        page.center(50, 'No usage yet', MUTED)
        return page
    shown = models[:4]
    if len(models) > 4:
        shown = models[:3] + [(f'{len(models) - 3} others', sum(total for _, total in models[3:]))]
    total = usage['total'] or 1
    colors = (ACCENT, GREEN, ORANGE, PURPLE)
    for i, (name, count) in enumerate(shown):
        y = 18 + i * 26
        color = colors[i]
        name = name[7:] if name.startswith('cursor-') else name
        if len(name) <= 14:
            page.text(4, y, name, WHITE, 10)
        else:
            page.text(4, y + 1, name[:18], WHITE, 8)
        page.text(4, y + 11, format_tokens(count), color, 10)
        page.text(WIDTH - 4, y + 11, f'{count * 100 / total:.0f}%', MUTED, 10, 'ra')
    return page


PAGES = (
    _plan_page,
    lambda usage: _tokens_page(usage, 'Cycle tokens', usage),
    lambda usage: _tokens_page(usage, 'Today tokens', usage['today_tokens']),
    _models_page,
)


def render(usage, error, index):
    if usage is None:
        page = _Page('Usage')
        page.center(55, 'n/a', WHITE, 20, base=10)
        page.center(HEIGHT - 10, error or 'loading', RED if error else MUTED, 8)
        return page.image

    index %= len(PAGES)
    page = PAGES[index](usage)
    # Page indicator dots and update status share the footer.
    for i in range(len(PAGES)):
        x = 4 + i * 5
        page.draw.rectangle([x, HEIGHT - 7, x + 2, HEIGHT - 5], fill=ACCENT if i == index else LINE)
    status = error or 'upd ' + usage['updated_at'].strftime('%H:%M')
    page.text(WIDTH - 4, HEIGHT - 10, status, RED if error else MUTED, 8, 'ra')
    return page.image
