"""Half-block fallback: print pet cards in 24-bit colour, no graphics protocol.

Each cell shows two sprite pixels: '▀' with fg = top pixel, bg = bottom pixel.
Card = 18 cols x 9 rows: col 0 = state rail, cols 1-16 = sprite (16x14 px ->
7 rows), col 17 = edge; row 7 = job, row 8 = state + age.

"""
from .pets import PAL, STATE_COL, W, frame

CARD_C = 18
WORD = {"working": "working", "idle": "idle", "waiting": "needs you",
        "done": "done", "error": "error"}
MARK = {"working": "◆", "idle": "z", "waiting": "!", "done": "✓", "error": "×"}

def bgpat(x, y):
    """Card fill with a sparse staggered dot lattice (same as the Kitty card)."""
    return PAL["card2"] if (y % 2 == 0 and (x + (y // 2) * 2) % 4 == 0) else PAL["card"]


def card_cells(sp, state, f, job, age):
    """Return 9 rows of cells: (char, fg rgb, bg rgb, bold)."""
    px = frame(sp, state, f)
    sc = PAL[STATE_COL[state]]
    rows = []
    for r in range(7):
        row = [("▎", sc, PAL["card"], False)]
        for x in range(W):
            top, bot = px[2 * r][x], px[2 * r + 1][x]
            t = PAL[top] if top else bgpat(x, 2 * r)
            b = PAL[bot] if bot else bgpat(x, 2 * r + 1)
            row.append(("▀", t, b, False))
        row.append(("▕", PAL["edge"], PAL["card"], False))
        rows.append(row)
    band = PAL["void2"]
    j = (" " + job[:16]).ljust(CARD_C - 1)
    rows.append([("▎", sc, band, False)] + [(ch, PAL["text"], band, True) for ch in j[1:]] +
                [("▕", PAL["edge"], band, False)])
    left = f" {MARK[state]} {WORD[state]}"
    line = left + age.rjust(CARD_C - 1 - len(left))
    cells = [("▎", sc, band, False)]
    for i, ch in enumerate(line[1:]):
        col = sc if i < len(left) - 1 else PAL["dim"]
        cells.append((ch, col, band, False))
    cells.append(("▕", PAL["edge"], band, False))
    rows.append(cells)
    return rows


def ansi(g):
    s = []
    for line in g:
        cur = ""
        for ch, fg, bg, bold in line:
            cur += f"\x1b[{'1;' if bold else '22;'}38;2;{fg[0]};{fg[1]};{fg[2]};48;2;{bg[0]};{bg[1]};{bg[2]}m{ch}"
        s.append(cur + "\x1b[0m")
    return "\n".join(s)

