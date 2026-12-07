"""Mini pet icons (8 x 6 px = 8 cols x 3 rows of half-blocks) and the legend
strips for the pets pane and the agent log. Colours come only from pets.PAL.

Mini keys: . clear  0/1/2 ramp dark/base/light  e eye (ink)  w white
           k gold accent  m mint  S screen  p pink
"""
from .pets import PAL, SPECIES, STATE_COL, outline

# Six by four painted pixels leave space for the ink contour in an 8×6 icon.
MINI = {
    "fable":   ("..k...", ".kk11.", "we11ew", ".wkkw."),
    "opus":    (".k.k..", "0kkk00", "0e21e0", ".0ww0."),
    "sonnet":  ("...21.", "...1ek", "222ww.", ".0010."),
    "haiku":   (".2..1.", "we11ew", ".0000.", "22ww11"),
    "codex":   ("..m...", "2SSSS1", "2mSSm0", ".1100."),
    "gemini":  ("..1...", "..21.1", ".22e11", "..w10."),
    "kimi":    (".p..p.", ".21.11", ".2e1e1", "ww1110"),
    "qwen":    ("..21..", ".1ewe1", "01wkw0", ".kw0k."),
    "minimax": ("..22..", ".2211.", ".e11e.", "p01.1p"),
}
NAMES = [("fable", "Fable", "owl"), ("opus", "Opus", "lion"),
         ("sonnet", "Sonnet", "bird"), ("haiku", "Haiku", "frog"),
         ("codex", "Codex", "robot"), ("gemini", "Gemini", "wisp"),
         ("kimi", "Kimi", "rabbit"), ("qwen", "Qwen", "penguin"), ("minimax", "MiniMax", "octopus")]
MARK = {"working": "◆", "idle": "z", "waiting": "!", "done": "✓", "error": "×"}
PLANS = [("c1", "Claude"), ("s1", "Codex"), ("b1", "Google"), ("o1", "OpenCode")]


def mini(sp, bg=None, dim=False):
    """3 rows of cells for one species key ('opus' or 'opus@agy')."""
    bg = bg or PAL["void"]
    s = SPECIES[sp]
    base = sp.split("@")[0]
    r0, r1, r2 = s["ramp"]
    cmap = {"0": r0, "1": r1, "2": r2, "e": "ink", "w": "white", "k": "gold",
            "m": "mint", "S": "scr", "p": "pink"}
    art = [[None] * 8 for _ in range(6)]
    for y, line in enumerate(MINI[base], start=1):
        for x, ch in enumerate(line, start=1):
            if ch != ".":
                art[y][x] = cmap[ch]
    outline(art)

    def col(ch):
        if ch is None:
            return bg
        c = PAL[ch]
        if dim:   # stopped rows: same shape, colour mixed half way to the background
            c = tuple((a + b) // 2 for a, b in zip(c, bg))
        return c
    rows = []
    for r in range(3):
        rows.append([("▀", col(t), col(b), False) for t, b in zip(art[2 * r], art[2 * r + 1])])
    return rows


def T(s, col="dim", bold=False):
    return [(ch, PAL[col], PAL["void"], bold) for ch in s]


def sp_cells(sp, label, sub):
    """An icon with text next to it: 'Fable' / 'owl' / blank (3 rows)."""
    m = mini(sp)
    return [m[0] + T(" " + label, "text"), m[1] + T(" " + sub, "dim"), m[2]]


def pad(cells, n):
    return (cells + T(" " * n))[:n]


def plan_cells(k, name):
    return [("■", PAL[k], PAL["void"], False)] + T(" " + name, "dim")


# ------------------------------------------------------------ pets legend
PETS_SIDE_W = 32


def pets_side():
    """Right strip: list of rows (cells), PETS_SIDE_W wide."""
    W = PETS_SIDE_W
    rows = [T("LEGEND", "text", True), T("creature = model", "dim")]
    for i in range(0, len(NAMES), 2):
        a = NAMES[i]
        ca = sp_cells(a[0], a[1], a[2])
        cb = sp_cells(*NAMES[i + 1]) if i + 1 < len(NAMES) else [[], [], []]
        rows += [pad(ca[j], 16) + cb[j] for j in range(3)] + [[]]
    rows += [T("body colour = plan", "dim"),
             pad(plan_cells(*PLANS[0]), 16) + plan_cells(*PLANS[1]),
             pad(plan_cells(*PLANS[2]), 16) + plan_cells(*PLANS[3]),
             [], T("mark = state", "dim"),
             T("◆", "gold") + T(" working  ") + T("z", "b2") + T(" idle  ") + T("✓", "g2") + T(" done"),
             T("!", "red") + T(" needs you, red rim"),
             T("×", "pink") + T(" error, pink rim"),
             [], T("card rows", "dim"),
             T("1 ", "dim") + T("job name", "text"),
             T("2 ", "dim") + T("state + age", "text"),
             T("  age = time in this state", "dim"),
             T("3 ", "dim") + T("machine it runs on", "text"),
             [], T("click or Enter:", "gold"),
             T("go to that model", "text"),
             T("? = full help", "dim")]
    return [pad(r, W) for r in rows]


def pets_bottom(width):
    """Folded legend for a small pane: text rows, no icons."""
    marks = [T("◆", "gold") + T(" working"), T("z", "b2") + T(" idle"), T("!", "red") + T(" needs you"),
             T("✓", "g2") + T(" done"), T("×", "pink") + T(" error"),
             T("card: job / state + age / machine")]
    names = [T(sub + " " + name) for sp, name, sub in NAMES]
    plans = (plan_cells("c1", "Claude ") + plan_cells("s1", "Codex ") + plan_cells("b1", "Google ") +
             plan_cells("o1", "OpenCode"))
    return wrap(marks, width, gap=1) + wrap(names + [plans], width, gap=2)


def icon_strip(width):
    """Icon + name + sub for each creature, then the plan chips. 3 rows per
    line of icons; a narrow pane gets more lines (local configuration)."""
    items = []
    for sp, name, sub in NAMES:
        c = sp_cells(sp, name, sub)
        w = 8 + 1 + max(len(name), len(sub)) + 2
        items.append([pad(r, w) for r in c])
    plans = (T("colour = plan: ") + plan_cells("c1", "Claude ") + plan_cells("s1", "Codex ")
             + plan_cells("b1", "Google ") + plan_cells("o1", "OpenCode"))
    lines, cur = [], None
    for it in items:
        if cur and len(cur[0]) + len(it[0]) > width:
            lines.append(cur)
            cur = None
        cur = it if cur is None else [cur[j] + it[j] for j in range(3)]
    lines.append(cur)
    last = lines[-1]
    tail = T("creature = model")
    if width >= len(last[0]) + max(len(tail), len(plans)):
        last[0] = last[0] + tail
        last[1] = last[1] + plans
        extra = []
    else:   # narrow pane: the chips go on their own row
        extra = wrap([tail, plans], width)
    rows = []
    for ln in lines:
        rows += [r[:width] for r in ln]
    return rows + extra


def pets_full(width):
    """Bottom strip for the pets tab, same style as the log legend (local configuration)."""
    marks = [T("◆", "gold") + T(" working"), T("z", "b2") + T(" idle"),
             T("✓", "g2") + T(" done"), T("!", "red") + T(" needs you, red rim"),
             T("×", "pink") + T(" error, pink rim")]
    card = [T("CARD", "text", True) + T(" job name / state + time in that state / machine")]
    return icon_strip(width) + wrap(marks, width) + wrap(card, width)


# ------------------------------------------------------------ log legend
def log_rows(width):
    """Bottom strip for the agent log."""
    cols = [T("START", "text", True) + T(" first seen or transcript start"),
            T("MACHINE", "text", True) + T(" where it runs"),
            T("JOB", "text", True) + T(" agent name"),
            T("MODEL", "text", True) + T(" + effort"),
            T("TASK", "text", True) + T(" first prompt or pane title"),
            T("STOP", "text", True) + T(" last seen"),
            T("RUN", "text", True) + T(" run time")]
    run = [T("running: ", "gold") + T("bright, ") + T("◆", "gold") + T(" working ") +
           T("z", "b2") + T(" idle ") + T("!", "red") + T(" needs you, run time counts up"),
           T("stopped: ", "text") + T("dim icon and text, stop time shown"),
           T("order: ", "text") + T("running on top, then newest first")]
    return icon_strip(width) + wrap(cols, width) + wrap(run, width)


def wrap(chunks, width, gap=3):
    """Lay out chunks (cell lists) on as many rows as the width needs."""
    rows, cur = [], []
    for c in chunks:
        if cur and len(cur) + gap + len(c) > width:
            rows.append(cur)
            cur = []
        cur = cur + (T(" " * gap) if cur else []) + c
    if cur:
        rows.append(cur)
    return [r[:width] for r in rows]
