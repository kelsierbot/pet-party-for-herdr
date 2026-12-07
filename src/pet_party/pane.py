"""Display animated pixel pets for local and selected remote Herdr agents."""

import base64
import os
import re
import shutil
import sys
import threading
import time
import zlib

from . import minis
from .fleet import Fleet, KIND_SP, model_species, variant
from .halfblock import CARD_C, WORD, MARK, ansi, card_cells
from .herdr import HerdrError, display_text
from .paths import config_dir, read_json
from .pets import PAL, SPECIES, STATE_COL, W, H, frame, frame_at_tick
from .terminal import read_keys, terminal_mode

CARD_R = 10                # rows 0-6 sprite, 7 job, 8 state + age, 9 machine
KEYS = re.compile(r"\x1b\[<[0-9;]*[Mm]|\x1b\[[0-9;]*[A-Za-z~]|\x1bO[A-D]|\x1b|.", re.S)
TOP = 3                    # first card row (0 header, 1 rule, 2 gap)
TICK = 0.25                # animation step, s
POLL = 2.0                 # herdr agent list period, s (each machine)
ALERT = ("waiting", "error")
STATUS = {"idle": "idle", "working": "working", "blocked": "waiting",
          "done": "done"}            # 'unknown' -> idle, then error after 20 s
UNKNOWN_ERR = 20.0
ICON = {   # 5x5 state icons for the Kitty card (same as mockup.py)
    "working": ["..1..", ".111.", "11111", ".111.", "..1.."],
    "idle":    ["11111", "...1.", "..1..", ".1...", "11111"],
    "waiting": ["..1..", "..1..", "..1..", ".....", "..1.."],
    "done":    ["....1", "...11", "1.11.", "111..", ".1..."],
    "error":   ["1...1", ".1.1.", "..1..", ".1.1.", "1...1"],
}
HELP = [
    ("HERDR PETS", "text", True),
    ("", "dim", False),
    ("One card for each agent on your selected Herdr machines.", "text", False),
    ("The creature shows the model. The colour shows the plan.", "text", False),
    ("", "dim", False),
    ("  Quillowl = Fable     Pridelet = Opus     Lyrewren = Sonnet", "c2", False),
    ("  Pondlet  = Haiku     Bitbox   = GPT      Twinwisp = Gemini", "c2", False),
    ("  Moonhop  = Kimi      Pengwen  = Qwen     Octomax  = MiniMax", "o2", False),
    ("  coral = Claude plan   green = ChatGPT plan   blue = Google plan   violet = OpenCode", "dim", False),
    ("", "dim", False),
    ("  ◆ working    z idle    ✓ done", "gold", False),
    ("  ! needs you  (red rim: the model waits for you)", "red", False),
    ("  × error      (pink rim: herdr lost the model state)", "pink", False),
    ("  The age is the time in this state, since this pane saw it.", "dim", False),
    ("  The last card row is the machine the model runs on.", "dim", False),
    ("  A machine that does not answer shows dim in the header: 'build-host offline'.", "dim", False),
    ("", "dim", False),
    ("  click a card      go to that model (its pane gets the focus)", "text", False),
    ("  Enter             go to the selected model", "text", False),
    ("  arrows, h j k l   move the selection (the white frame)", "text", False),
    ("  PgUp, PgDn        scroll", "text", False),
    ("  ?                 show or close this help", "text", False),
    ("  q                 quit", "text", False),
    ("", "dim", False),
    ("Push a key to go back.", "dim", False),
]
DEMO = [("fable", "working", "sample-design", 240), ("opus", "working", "sample-check", 720),
        ("sonnet", "waiting", "sample-docs", 60), ("haiku", "done", "sample-preview", 180),
        ("codex", "idle", "sample-plan", 1500), ("gemini", "working", "web-research", 420),
        ("kimi", "working", "sample-refactor", 95), ("qwen", "error", "sample-debug", 120),
        ("minimax", "idle", "sample-lookup", 3600)]


# ------------------------------------------------------------ data
def age_text(s):
    s = int(max(0, s))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m"
    if s < 86400:
        return f"{s // 3600}h"
    return f"{s // 86400}d"


class Poller(threading.Thread):
    def __init__(self, herdr, settings, demo):
        super().__init__(daemon=True)
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.demo = demo
        self.slots = {}
        self.agents, self.offline, self.err = [], [], None
        self.count = 0
        self.seen = {}
        self.fleet = None if demo else Fleet(herdr, settings.get("machines", []), POLL)

    def run(self):
        try:
            while not self.stop.is_set():
                self.poll()
                if self.demo:
                    return
                self.stop.wait(POLL)
        finally:
            if self.fleet:
                self.fleet.close()

    def poll(self):
        now = time.time()
        if self.demo:
            self.agents = [
                dict(pid=f"demo{i}", sp=sp, state=st, job=job, since=now - age,
                     target=job, machine="demo", remote=False)
                for i, (sp, st, job, age) in enumerate(DEMO)
            ]
            self.count = 1
            return
        try:
            self.slots = read_json(config_dir() / "slots.json", {}).get("slots", {})
        except (OSError, ValueError):
            self.slots = {}
        agents, offline, err, seen = [], [], None, {}
        rows = self.fleet.snapshot()
        for machine, label, raw, failure in rows:
            if failure:
                offline.append(label)
                if machine is None:
                    err = failure
            for entry in raw or []:
                pane_id = entry.get("pane_id")
                if not pane_id:
                    continue
                key = (machine, pane_id)
                status = entry.get("agent_status", "unknown")
                old_status, since = self.seen.get(key, (status, now))
                if status != old_status:
                    since = now
                seen[key] = (status, since)
                kind, name = entry.get("agent"), entry.get("name")
                model = self.slots.get(name, {}).get("model")
                if not model:
                    model = self.slots.get((name or "").split("@", 1)[0], {}).get("model")
                sp = variant(model_species(model) or KIND_SP.get(kind, "opus"), kind)
                state = STATUS.get(status, "error" if now - since > UNKNOWN_ERR else "idle")
                agents.append(dict(pid=key, sp=sp, state=state,
                                   job=display_text(name or kind or "agent", 42),
                                   since=since, target=pane_id, machine=label,
                                   remote=machine is not None, machine_id=machine))
        self.seen = seen
        with self.lock:
            self.agents, self.offline, self.err, self.count = agents, offline, err, len(rows)


def kitty_ok():
    if os.name == "nt":
        return False
    os.write(1, b"\x1b_Gi=31,s=1,v=1,a=q,t=d,f=24;AAAA\x1b\\\x1b[c")
    end = time.monotonic() + 0.4
    reply = ""
    while time.monotonic() < end:
        reply += read_keys(0.05)
        if "_Gi=31;OK" in reply:
            return True
        if re.search(r"\x1b\[\?[\d;]+c", reply):
            break
    return False


def sgr(fg, bg, bold):
    """bg None = the default background: a Kitty image at z=-1 shows only there."""
    b = "49" if bg is None else f"48;2;{bg[0]};{bg[1]};{bg[2]}"
    return f"\x1b[{'1' if bold else '22'};38;2;{fg[0]};{fg[1]};{fg[2]};{b}m"


def encode(cells):
    out, last = [], None
    for ch, fg, bg, bold in cells:
        k = (fg, bg, bold)
        if k != last:
            out.append(sgr(fg, bg, bold))
            last = k
        out.append(ch)
    return "".join(out)


# ------------------------------------------------------------ kitty cards
def card_rgb(sp, state, f, cw, ch):
    """The whole card as one RGB image (sprite + chrome + label band + icon)."""
    w, h = CARD_C * cw, CARD_R * ch
    U = max(2, round(cw / 4))
    c = PAL.__getitem__
    data = bytearray(bytes(c("card")) * (w * h))

    def rectangle(bounds, fill):
        left, top, right, bottom = bounds
        left, right = max(0, left), min(right, w - 1)
        stripe = bytes(fill) * (right - left + 1)
        for y in range(max(0, top), min(bottom, h - 1) + 1):
            start = (w * y + left) * 3
            data[start:start + len(stripe)] = stripe
    pw, ph = cw, ch / 2
    for y in range(H):                      # dot lattice, same spots as halfblock.bgpat
        for x in range(W):
            if y % 2 == 0 and (x + (y // 2) * 2) % 4 == 0:
                X, Y = int(cw + x * pw + pw / 2 - U / 2), int(y * ph + ph / 2 - U / 2)
                rectangle([X, Y, X + U - 1, Y + U - 1], fill=c("card2"))
    rectangle([0, 7 * ch, w, h], fill=c("void2"))
    rectangle([U, 7 * ch, w - U, 7 * ch + U - 1], fill=c("edge"))
    px = frame(sp, state, f)
    for y in range(H):
        for x in range(W):
            if px[y][x]:
                X0, Y0 = cw + x * pw, round(y * ph)
                rectangle([X0, Y0, X0 + pw - 1, round((y + 1) * ph) - 1], fill=c(px[y][x]))
    alert = state in ALERT
    sc = STATE_COL[state]
    rim = sc if alert else "edge"
    rectangle([0, 0, w - 1, U - 1], fill=c("edgeD"))
    rectangle([0, h - U, w - 1, h - 1], fill=c("edgeD"))
    rectangle([0, 0, U - 1, h - 1], fill=c("edgeD"))
    rectangle([w - U, 0, w - 1, h - 1], fill=c("edgeD"))
    rectangle([U, U, w - U - 1, 2 * U - 1], fill=c(sc))
    rectangle([U, 2 * U, w - U - 1, 3 * U - 1], fill=c(sc) if alert else c("edge"))
    rectangle([U, 2 * U, 2 * U - 1, h - 2 * U], fill=c(rim))
    rectangle([w - 2 * U, 2 * U, w - U - 1, h - 2 * U], fill=c(rim) if alert else c("edgeD"))
    rectangle([U, h - 2 * U, w - U - 1, h - U - 1], fill=c(rim) if alert else c("edgeD"))
    for (x, y) in ((0, 0), (w - U, 0), (0, h - U), (w - U, h - U)):
        rectangle([x, y, x + U - 1, y + U - 1], fill=c("void"))
    r = SPECIES[sp]["ramp"]
    for i, k in enumerate((r[2], r[1], r[0])):
        rectangle([3 * U + i * 3 * U, 4 * U, 6 * U + i * 3 * U - 1, 6 * U - 1], fill=c(k))
    ip = max(2, round(cw / 4))
    ix, iy = cw + U // 2, 8 * ch + (ch - 5 * ip) // 2
    for yy, row in enumerate(ICON[state]):
        for xx, v in enumerate(row):
            if v == "1":
                rectangle([ix + xx * ip, iy + yy * ip, ix + xx * ip + ip - 1,
                             iy + yy * ip + ip - 1], fill=c(sc))
    return data, w, h


class Kitty:
    """One image id per card slot. A frame change resends that slot's image
    (a=T, ~3 KB zlib) with the same id + placement id, so it replaces in place.
    Herdr drops every placement of an image on a=d,d=i even with p=, so slots
    never share an image id and nothing is deleted while it is on screen."""
    BASE = 7100

    def __init__(self, cw, ch):
        self.cw, self.ch = cw, ch
        self.data = {}              # frame key -> (b64 chunks, w, h)
        self.placed = {}            # slot -> (frame key, row, col)

    def payload(self, key):
        if key not in self.data:
            if len(self.data) > 200:
                self.data.clear()
            rgb, width, height = card_rgb(*key, self.cw, self.ch)
            encoded = base64.b64encode(zlib.compress(rgb)).decode()
            self.data[key] = ([encoded[i:i + 4096] for i in range(0, len(encoded), 4096)],
                              width, height)
        return self.data[key]

    def place(self, slot, key, row, col, out):
        if self.placed.get(slot) == (key, row, col):
            return
        chunks, w, h = self.payload(key)
        iid = self.BASE + slot
        out.append(f"\x1b[{row + 1};{col + 1}H")
        for i, part in enumerate(chunks):
            m = 1 if i < len(chunks) - 1 else 0
            head = (f"a=T,i={iid},p=1,f=24,s={w},v={h},o=z,c={CARD_C},r={CARD_R},"
                    f"z=-1,C=1,q=2,m={m}" if i == 0 else f"m={m},q=2")
            out.append(f"\x1b_G{head};{part}\x1b\\")
        self.placed[slot] = (key, row, col)

    def unplace(self, slot, out):
        if self.placed.pop(slot, None):
            out.append(f"\x1b_Ga=d,d=I,i={self.BASE + slot},q=2\x1b\\")

    def clear(self, out):
        for s in list(self.placed):
            self.unplace(s, out)

    free_all = clear


# ------------------------------------------------------------ the pane
class Pane:
    def __init__(self, herdr, settings, mode, demo):
        self.herdr = herdr
        self.mode_arg, self.demo = mode, demo
        self.sel, self.scroll, self.help = 0, 0, False
        self.hits, self.flash = [], (None, 0)
        self.tick, self.prev, self.cache = 0, {}, {}
        self.kitty = None
        self.rows = self.cols = 0
        self.poller = Poller(herdr, settings, demo)

    # -- cells
    def bd(self, r, n, c0=0):
        """Backdrop cells: night void with a sparse staggered dot lattice."""
        v, dot = PAL["void"], PAL["card"]
        return [("·" if r % 2 and (c + 2 * ((r // 2) % 2)) % 4 == 0 else " ", dot, v, False)
                for c in range(c0, c0 + n)]

    def text_cells(self, s, col, bold=False):
        return [(ch, PAL[col], PAL["void"], bold) for ch in s]

    def card(self, a, f, age):
        mach = a.get("machine", "")
        key = (a["sp"], a["state"], f, a["job"][:16], age, mach, self.kitty is not None)
        if key in self.cache:
            return self.cache[key]
        rows = card_cells(a["sp"], a["state"], f, a["job"], age)
        sc = PAL[STATE_COL[a["state"]]]
        band = PAL["void2"]
        m = (" " + mach[:16]).ljust(CARD_C - 1)
        rows.append([("▎", sc, band, False)] +
                    [(ch, PAL["b2" if a.get("remote") else "dim"], band, False) for ch in m[1:]] +
                    [("▕", PAL["edge"], band, False)])
        if a["state"] in ALERT:        # red / pink rim on the right edge too
            for r in rows:
                r[-1] = ("▕", sc, r[-1][2], False)
        if self.kitty:   # the image draws chrome, sprite and icon; text only, default bg
            def clear(c):
                return (" ", c[1], None, False)

            def keep(c):
                return (c[0], c[1], None, c[3])
            rows = [[(" ", PAL["card"], None, False)] * CARD_C for _ in range(7)] + \
                   [[clear(rows[7][0])] + [keep(c) for c in rows[7][1:-1]] + [clear(rows[7][-1])],
                    [clear(rows[8][0]), clear(rows[8][1])] + [keep(c) for c in rows[8][2:-1]]
                    + [clear(rows[8][-1])],
                    [clear(rows[9][0])] + [keep(c) for c in rows[9][1:-1]] + [clear(rows[9][-1])]]
        if len(self.cache) > 600:
            self.cache.clear()
        self.cache[key] = rows
        return rows

    def frame_no(self, a, i):
        return frame_at_tick(a["state"], self.tick + i * 3)

    def legend_mode(self):
        """full: icon strip at the bottom (local configuration);
        bottom: 2 text rows; fold: footer only."""
        if self.rows >= TOP + CARD_R + 1 + 1 + len(minis.pets_full(self.cols - 2)):
            return "full"
        if self.rows >= TOP + CARD_R + 1 + 4:
            return "bottom"
        return "fold"

    def legend_rows(self):
        mode = self.legend_mode()
        if mode == "full":
            return minis.pets_full(self.cols - 2)
        if mode == "bottom":
            return minis.pets_bottom(self.cols - 2)
        return []

    def card_area(self):
        """(columns, rows) left for the cards."""
        mode = self.legend_mode()
        n = len(self.legend_rows())
        w = self.cols
        h = self.rows - TOP - 1 - (n + 1 if n else 0)
        return w, h

    def layout(self, n):
        w, h = self.card_area()
        ncol = max(1, (w - 1) // (CARD_C + 1))
        vis = max(1, h // (CARD_R + 1))
        total = (n + ncol - 1) // ncol
        return ncol, vis, total

    def compose(self):
        R, C = self.rows, self.cols
        with self.poller.lock:
            agents, err = list(self.poller.agents), self.poller.err
            offline = list(self.poller.offline)
        grid = [self.bd(r, C) for r in range(R)]
        places = []
        self.hits = []

        def put(r, c, cells):
            if 0 <= r < R and c < C:
                row = grid[r]
                cells = cells[:C - c]
                row[c:c + len(cells)] = cells

        if self.help:
            for i, (s, col, bold) in enumerate(HELP):
                put(1 + i, 2, self.text_cells(s, col, bold))
            return grid, places

        # header
        n = {s: sum(1 for a in agents if a["state"] == s) for s in STATE_COL}
        hdr = self.text_cells(" PETS ", "text", True) + \
            self.text_cells(f" {len(agents)} model{'s' if len(agents) != 1 else ''}   ", "dim")
        for st in ("waiting", "error", "working", "done", "idle"):
            label = f"{n[st]} needs you" if st == "waiting" else str(n[st])
            hot = st in ALERT and n[st]
            hdr += self.text_cells(MARK[st] + " ", STATE_COL[st]) + \
                self.text_cells(label + "   ", STATE_COL[st] if hot else "dim")
        nm = self.poller.count
        hdr += self.text_cells(f"{nm - len(offline)} machines", "dim")
        for m in offline:
            hdr += self.text_cells("   " + m + " offline", "edge")
        put(0, 0, hdr)
        put(1, 1, [("─", PAL["edge"], PAL["void"], False)] * max(0, C - 2))

        ncol, vis, total = self.layout(len(agents))
        if agents:
            self.sel = min(self.sel, len(agents) - 1)
            srow = self.sel // ncol
            if srow < self.scroll:
                self.scroll = srow
            elif srow >= self.scroll + vis:
                self.scroll = srow - vis + 1
            self.scroll = max(0, min(self.scroll, max(0, total - vis)))
        now = time.time()
        for i, a in enumerate(agents):
            gr, gc = divmod(i, ncol)
            if not (self.scroll <= gr < self.scroll + vis):
                continue
            r0 = TOP + (gr - self.scroll) * (CARD_R + 1)
            c0 = 1 + gc * (CARD_C + 1)
            f = self.frame_no(a, i)
            for r, cells in enumerate(self.card(a, f, age_text(now - a["since"]))):
                put(r0 + r, c0, cells)
            places.append((r0, c0, (a["sp"], a["state"], f)))
            self.hits.append((r0, c0, i))
            if i == self.sel:            # selection: thin white frame in the gaps
                wt, v = PAL["white"], PAL["void"]
                if self.flash[0] == a["pid"] and now - self.flash[1] < 1.5:
                    wt = PAL["gold"]     # just clicked: gold frame for 1.5 s
                put(r0 - 1, c0, [("▁", wt, v, False)] * CARD_C)
                put(r0 + CARD_R, c0, [("▔", wt, v, False)] * CARD_C)
                for r in range(CARD_R):
                    put(r0 + r, c0 - 1, [("▕", wt, v, False)])
                    put(r0 + r, c0 + CARD_C, [("▏", wt, v, False)])
        if not agents:
            put(TOP, 1, self.text_cells("No models in herdr now. The pets come when one starts.",
                                        "dim"))
        # footer
        more = []
        if self.scroll > 0:
            more.append("↑ more")
        if self.scroll + vis < total:
            more.append("↓ more")
        # legend (local configuration)
        mode = self.legend_mode()
        leg = self.legend_rows()
        if leg:
            put(R - 2 - len(leg), 1, [("─", PAL["edge"], PAL["void"], False)] * max(0, C - 2))
            for i, cells in enumerate(leg):
                put(R - 1 - len(leg) + i, 1, cells)
        foot = "click or Enter: go to that model   arrows: move   ? help   q quit"
        if mode == "fold":
            foot = "click or Enter: go to that model   ? help + legend   q quit"
        if self.demo:
            foot = "demo cards   arrows move   ? help   q quit"
        fc = self.text_cells(" " + foot, "dim")
        if more:
            fc += self.text_cells("   " + "  ".join(more), "b2")
        fl = [a for a in agents if a["pid"] == self.flash[0]]
        if fl and time.time() - self.flash[1] < 3:
            a = fl[0]
            where = f" on {a['machine']} (its Herdr window)" if a.get("remote") else ""
            fc = self.text_cells(f" → going to {a['job']}{where}", "gold")
        if err:
            fc = self.text_cells(" herdr agent list failed: " + err, "red")
        put(R - 1, 0, fc)
        return grid, places

    # -- output
    def draw(self, full=False):
        out = []
        if full:
            out.append("\x1b[0m\x1b[2J")
            self.prev = {}
            if self.kitty:
                self.kitty.clear(out)
        grid, places = self.compose()
        for r, row in enumerate(grid):
            old = self.prev.get(r)
            if old == row:
                continue
            if old is None or len(old) != len(row):
                spans = [(0, len(row))]
            else:                         # changed runs, joined across small gaps
                spans, start, last = [], None, -9
                for c in range(len(row)):
                    if row[c] != old[c]:
                        if start is None:
                            start = c
                        elif c - last > 3:
                            spans.append((start, last + 1))
                            start = c
                        last = c
                if start is not None:
                    spans.append((start, last + 1))
            for a, b in spans:
                out.append(f"\x1b[{r + 1};{a + 1}H" + encode(row[a:b]))
            self.prev[r] = row
        if self.kitty:
            for slot, (r0, c0, key) in enumerate(places):
                self.kitty.place(slot, key, r0, c0, out)
            for slot in [s for s in self.kitty.placed if s >= len(places)]:
                self.kitty.unplace(slot, out)
        if out:
            os.write(1, ("".join(out) + "\x1b[0m").encode())

    # -- input
    def key(self, data):
        with self.poller.lock:
            agents = list(self.poller.agents)
        if self.help:
            self.help = False
            return "full"
        ncol, vis, total = self.layout(len(agents))
        s = data
        if s in ("q", "Q", "\x03"):
            return "quit"
        if s == "?":
            self.help = True
            return "full"
        n = len(agents)
        if not n:
            return None
        mv = {"\x1b[A": -ncol, "k": -ncol, "\x1bOA": -ncol, "\x1b[B": ncol, "j": ncol,
              "\x1bOB": ncol, "\x1b[C": 1, "l": 1, "\x1bOC": 1, "\x1b[D": -1, "h": -1,
              "\x1bOD": -1, "\x1b[5~": -ncol * vis, "\x1b[6~": ncol * vis}
        if s in mv:
            self.sel = max(0, min(n - 1, self.sel + mv[s]))
            return "draw"
        if s.startswith("\x1b[<"):      # SGR mouse: \x1b[<b;x;yM (press) / m (release)
            try:
                b, x, y = (int(v) for v in s[3:-1].split(";"))
            except ValueError:
                return None
            if s[-1] == "M" and b in (64, 65):          # wheel
                self.sel = max(0, min(n - 1, self.sel + (ncol if b == 65 else -ncol)))
                return "draw"
            if s[-1] != "M" or b != 0:
                return None
            for r0, c0, i in self.hits:
                if r0 <= y - 1 < r0 + CARD_R and c0 <= x - 1 < c0 + CARD_C:
                    self.sel = i
                    self.focus(agents[i])
                    return "draw"
            return None
        if s in ("\r", "\n"):
            self.focus(agents[self.sel])
            return "draw"
        return None

    def focus(self, a):
        """Jump to the model's pane: herdr agent focus (remote: --machine)."""
        self.flash = (a["pid"], time.time())
        if self.demo:
            return
        def focus_agent():
            try:
                self.herdr.mutate("agent", "focus", a["target"], machine=a["machine_id"])
            except HerdrError as error:
                with self.poller.lock:
                    self.poller.err = str(error)
        threading.Thread(target=focus_agent, daemon=True).start()

    def run(self):
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            raise RuntimeError("The pets pane needs a terminal. Use demo for a static preview.")
        with terminal_mode():
            os.write(1, b"\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[?1000h\x1b[?1006h")
            try:
                if self.mode_arg != "half" and (kitty_ok() or self.mode_arg == "kitty"):
                    self.kitty = Kitty(12, 24)
                self.poller.start()
                while True:
                    width, height = shutil.get_terminal_size((80, 24))
                    resized = (self.cols, self.rows) != (width, height)
                    self.cols, self.rows = width, height
                    self.tick += 1
                    self.draw(full=resized)
                    full = False
                    for key in KEYS.findall(read_keys(TICK)):
                        response = self.key(key)
                        if response == "quit":
                            return
                        full |= response == "full"
                    if full:
                        self.draw(full=True)
            finally:
                self.poller.stop.set()
                out = []
                if self.kitty:
                    self.kitty.free_all(out)
                out.append("\x1b[0m\x1b[2J\x1b[?1006l\x1b[?1000l\x1b[?7h\x1b[?25h\x1b[?1049l")
                os.write(1, "".join(out).encode())


def demo(plain=False):
    if plain:
        return "\n".join(f"{job:18} {SPECIES[sp]['title']:12} {WORD[state]}"
                         for sp, state, job, _ in DEMO)
    pane = Pane(None, {}, "half", True)
    pane.cols, pane.rows = 80, 48
    pane.poller.poll()
    return ansi(pane.compose()[0])
