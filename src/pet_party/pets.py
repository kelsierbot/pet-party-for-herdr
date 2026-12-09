"""Herdr pets: pixel creatures drawn by hand, pixel by pixel.

One module holds the palette, the species templates and the state
animation rules.
"""

# ---------------------------------------------------------------- palette
# Fixed palette. Every pixel in every output comes from here.
PAL = {
    # night UI
    "void":   (11, 13, 20),     # pane background
    "void2":  (17, 20, 31),     # background dot pattern
    "card":   (40, 47, 72),     # card fill
    "card2":  (47, 55, 83),     # card dither
    "edge":   (72, 84, 120),     # card bevel light
    "edgeD":  (8, 9, 14),       # card bevel dark / outline
    "ink":    (21, 16, 30),     # sprite outline
    "text":   (226, 221, 210),  # label text
    "dim":    (122, 131, 156),  # secondary text
    "white":  (246, 241, 228),
    # Provider colours.
    # Claude (Fable, Opus, Sonnet, Haiku) - coral 217,119,87
    "c0": (146, 66, 46), "c1": (217, 119, 87), "c2": (244, 172, 142),
    # ChatGPT / Codex - green 16,185,129
    "s0": (6, 110, 78), "s1": (16, 185, 129), "s2": (110, 231, 183),
    "mint": (190, 255, 228), "scr": (10, 36, 32),
    # Google / Gemini - blue 96,165,250
    "b0": (44, 98, 196), "b1": (96, 165, 250), "b2": (172, 208, 255),
    # OpenCode - violet 167,139,250
    "o0": (98, 72, 190), "o1": (167, 139, 250), "o2": (214, 200, 255),
    # done-state green (UI only)
    "g0": (52, 112, 44), "g2": (170, 226, 118),
    # shared accents
    "gold": (242, 190, 72), "goldD": (176, 118, 34),
    "pink": (240, 128, 150),
    "red": (255, 84, 104), "redD": (150, 30, 56),
}

# state colours (label + card stripe)
STATE_COL = {
    "working": "gold",
    "waiting": "red",
    "idle":    "b2",
    "done":    "g2",
    "error":   "pink",
}

# ---------------------------------------------------------------- species
# The rows are the coloured interior. Add the ink contour after posing so it
# follows moving feathers, feet and tentacles. Eyes are anchored on the face.
def species(name, title, ramp, art, eyes, breath, action, k="gold", p="pink", coil_offset=(0, 0)):
    rows = art.split()
    assert len(rows) == 12 and all(len(row) == 12 for row in rows), title
    assert all(0 <= y < 12 and len(row) == 12 for y, row in action.items()), title
    return dict(name=name, title=title, ramp=ramp, art=rows, eyes=eyes,
                breath=breath, action=action, k=k, p=p, coil_offset=coil_offset)


CORAL = ("c0", "c1", "c2")
GREEN = ("s0", "s1", "s2")
BLUE = ("b0", "b1", "b2")
VIOLET = ("o0", "o1", "o2")

# One tab marker for each brand ramp. Herdr draws every tab in the theme
# colours, so a colour emoji is the only mark that gives a tab the pet's colour.
RAMP_MARK = {CORAL: "\U0001F7E0", GREEN: "\U0001F7E2", BLUE: "\U0001F535", VIOLET: "\U0001F7E3"}


def tab_mark(sp):
    """The tab marker in the body colour of this pet. Unknown pet: no marker."""
    return RAMP_MARK.get(tuple(SPECIES.get(sp, {}).get("ramp", ())), "")

SPECIES = {
    "fable": species("Fable", "Quillowl", CORAL, """
        ............
        ....k.......
        ..kkk.......
        .2kk1111....
        .2www11www..
        .wwwwwwwww0.
        .1wwkkkww10.
        .2211k11100.
        .2212221100.
        .2112221100.
        ..00111100..
        ...kk..kk...
        """, ((3, 5), (8, 5)), 9, {
            1: "....k.......",
            2: "...kk.......",
            7: "22211k111001",
            8: "221122211001",
            9: ".1112221100."
        }),
    "opus": species("Opus", "Pridelet", CORAL, """
        ............
        ..k..k..k...
        ..kkkpkkk...
        ..1100000...
        .110222000..
        11022222000.
        10222222200.
        10222222100.
        1022wOw2100.
        .100www000..
        ..0122210...
        ...22.11....
        """, ((3, 6), (7, 6)), 10, {
            4: "1110222000..",
            9: ".100www0002.",
            10: "..0122210.2.",
            11: "...22......."
        }),
    "sonnet": species("Sonnet", "Lyrewren", CORAL, """
        ............
        .....22.....
        ....22211...
        ....221110..
        ....211110..
        ....2111wkk.
        2..22211www.
        2222110wwww.
        .211100www0.
        ..1100www0..
        ...000110...
        ....kk.kk...
        """, ((7, 4),), 9, {
            4: "....211110..",
            5: "2...2111wkk.",
            6: "22222211www.",
            7: ".222110wwww.",
            11: ".....kk.k..."
        }, p="goldD"),
    "haiku": species("Haiku", "Pondlet", CORAL, """
        ............
        ............
        ..22...11...
        .2222.1111..
        .2www11www0.
        .2www11www0.
        21111111110.
        11O11111O10.
        .1100000110.
        ..22www110..
        .222www1100.
        221..110.110
        """, ((3, 4), (8, 4)), 9, {
            6: ".1111111110.",
            9: ".222www1100.",
            10: ".221www1100.",
            11: ".22..110.11."
        }, coil_offset=(0, 1)),
    "codex": species("Codex", "Bitbox", GREEN, """
        ............
        ...mm.......
        .22222211...
        .2SSSSSSS0..
        22SSSSSSS00.
        21SSSSSSS00.
        .1SSSSSSS0..
        .111111100..
        ....00......
        ..2221110...
        .221111100..
        ..00..00....
        """, ((3, 4), (7, 4)), 9, {
            1: "....mm......",
            9: "222221110...",
            10: "...1111100..",
            11: "...00.00...."
        }),
    "gemini": species("Gemini", "Twinwisp", BLUE, """
        ............
        ...1........
        ...21.......
        ....21......
        ...221..1...
        ...221..11..
        ..22211110..
        .222211110..
        .22www1110..
        ..2www1110..
        ...211100...
        .....00011..
        """, ((3, 7), (7, 7)), 9, {
            1: "...11.......",
            2: "....21......",
            3: "....21......",
            4: "...221...1..",
            5: "...221..11..",
            11: ".....000...."
        }, coil_offset=(1, 0)),
    "kimi": species("Kimi", "Moonhop", VIOLET, """
        ............
        ...2....1...
        ...2p..11...
        ...2p..p1...
        ...22..p1...
        ...222111...
        ..22221110..
        .2221111110.
        .w2111p1110.
        www11111ww0.
        .w222111100.
        ..0022.110..
        """, ((4, 6), (8, 6)), 5, {
            1: "..22....1...",
            2: "..2p...11...",
            3: "...2p..p1...",
            11: "..0022..11.."
        }, coil_offset=(0, 1)),
    "qwen": species("Qwen", "Pengwen", VIOLET, """
        ............
        ....221.....
        ...222110...
        ...211110...
        ..11ww1ww0..
        ..1wwwwwww0.
        ..1wwkkwww0.
        .11wwwkwww00
        .10wwwwwww00
        10.1wwwww010
        ...0011100..
        ..kkk..kkk..
        """, ((4, 4), (8, 4)), 9, {
            7: "111wwwkwww00",
            8: "10.wwwwwww.0",
            9: "...1wwwww0..",
            11: "...kk..kkk.."
        }, coil_offset=(0, 1)),
    "minimax": species("MiniMax", "Octomax", VIOLET, """
        ............
        ............
        ...22211....
        ..2222111...
        .22ww11110..
        .2221111110.
        .2211111110.
        ..11111110..
        2..111111..1
        22.211111.11
        .22011.1111.
        ...p11..11p.
        """, ((3, 5), (8, 5)), 7, {
            8: "...111111..1",
            9: "2..211111.11",
            10: "222011.1111.",
            11: "...11p..p11."
        }),
}
ORDER = list(SPECIES)
STATES = ["working", "idle", "waiting", "done", "error"]
# Holds in quarter-second ticks. Rest between blinks and land after the proud hop.
FRAME_HOLDS = {"working": (2, 1, 1, 1), "idle": (11, 1), "waiting": (3, 2),
               "done": (6, 2), "error": (2, 1, 2, 1)}
NFRAMES = {state: len(holds) for state, holds in FRAME_HOLDS.items()}


def frame_at_tick(state, tick):
    holds = FRAME_HOLDS[state]
    phase = tick % sum(holds)
    for index, duration in enumerate(holds):
        if phase < duration:
            return index
        phase -= duration

W, H = 16, 14
GLYPH = {
    "spark": (".1.", "111", ".1."),
    "flare": (".1.", "111", ".1.", ".1."),
    "note":  (".11", ".1.", "11."),
    "z":     ("1111", "..11", ".11.", ".111"),
    "check": ("...1", "1.11", ".11."),
    "cloud": ("..1.", ".111", "1111", ".11."),
}


def blank():
    return [[None] * W for _ in range(H)]


def stamp(img, rows, x, y, colour):
    for j, row in enumerate(rows):
        for i, ch in enumerate(row):
            if ch != ".":
                img[y + j][x + i] = colour


def outline(img):
    """The contour follows the posed silhouette, including dark facial pixels."""
    body = {(x, y) for y, row in enumerate(img) for x, c in enumerate(row) if c}
    for x, y in body:
        for a, b in ((x-1, y), (x+1, y), (x, y-1), (x, y+1)):
            if 0 <= b < len(img) and 0 <= a < len(img[b]) and (a, b) not in body:
                img[b][a] = "ink"


def creature(key, state, f):
    sp = SPECIES[key]
    base = key.partition("@")[0]
    dark, mid, light = sp["ramp"]
    colours = {"0": dark, "1": mid, "2": light, "O": "ink", "w": "white",
               "k": sp["k"], "p": sp["p"], "S": "scr", "m": "mint"}
    f %= NFRAMES[state]
    blink = (state == "idle" and f == 1) or (state == "working" and f == 2)
    crouch = (state == "idle" and f == 1) or (state == "working" and f == 3)
    rise = (state == "working" and f in (1, 2)) or (state in ("waiting", "done") and f == 1)

    def height(y):
        return 1 + y + int(crouch and y < sp["breath"]) - int(rise)

    img = blank()
    for y, row in enumerate(sp["art"]):
        if crouch and y == sp["breath"]:
            continue
        if state == "working" and rise:
            row = sp["action"].get(y, row)
        for x, ch in enumerate(row):
            if ch != ".":
                img[height(y)][1 + x] = colours[ch]

    outline(img)
    eye = "mint" if base == "codex" else "ink"
    if state == "error" and base == "codex":
        # The two display eyes switch to a single fault cross inside the bezel.
        stamp(img, ("1..1", ".11.", "1..1"), 5, 4, eye)
        return img
    for i, (x, y) in enumerate(sp["eyes"]):
        x, y = 1 + x, height(y)
        if state == "error" and base == "sonnet":
            stamp(img, ("1.1", ".1.", "1.1"), x - 1, y - 1, eye)
        elif state == "error" and i == 0:
            # Draw one large spiral. Its open end and its pupil are separated
            # by a full pixel of face colour at this resolution.
            dx, dy = sp["coil_offset"]
            stamp(img, ("11111", "1...1", "1.1.1", "..111"), x - 2 + dx, y - 1 + dy, eye)
        elif state == "done":
            stamp(img, ("111", "1.1"), x - 1, y, eye)
        elif blink:
            stamp(img, ("11",), x - 1, y + 1, eye)
        elif state == "waiting":
            stamp(img, ("1",), x + 1, y, eye)
        else:
            stamp(img, ("1", "1"), x, y, eye)
    return img


def state_mark(key, state, f):
    """Upper-right HUD pixels. Leave clear air between the glyph and the pet."""
    mark = blank()
    if state == "working":
        if key.partition("@")[0] == "sonnet":
            stamp(mark, GLYPH["note"], 13, int(f == 3), "gold")
        elif f == 1:
            stamp(mark, GLYPH["flare"], 13, 0, "gold")
        else:
            stamp(mark, GLYPH["spark"], 13, (1, 0, 0, 1)[f], "gold")
    elif state == "idle":
        stamp(mark, GLYPH["z"], 12, f, "b2")
    elif state == "waiting":
        stamp(mark, ("1", "1", "1", ".", "1"), 14, 1-f, "red")
    elif state == "done":
        stamp(mark, GLYPH["check"], 12, 1-f, "g2")
    elif state == "error":
        stamp(mark, GLYPH["cloud"], 12, 0, "dim")
        mark[1][13] = "b2"
        stamp(mark, ("11",), 13, 3, "edge")
        stamp(mark, (".1", "1."), 14, 4 + f // 2, "b1" if f % 2 == 0 else "b2")
    return mark


def frame(key, state, f):
    f %= NFRAMES[state]
    img = creature(key, state, f)
    mark = state_mark(key, state, f)
    return [[c or m for c, m in zip(cr, mr)] for cr, mr in zip(img, mark)]
