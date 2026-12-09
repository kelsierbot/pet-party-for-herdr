"""Set live tab labels from local agent state. Keep manual labels pinned.

Optional ("tab_colours": true): a tab label starts with one colour marker for
each agent colour in the tab. The marker has the body colour of the agent's pet
(pets.RAMP_MARK). Herdr has no colour setting for one tab, so the marker is a
colour emoji.
"""

from .fleet import agent_species
from .herdr import display_text
from .paths import config_dir, read_json, state_dir, write_json
from .pets import RAMP_MARK, tab_mark

KEEP = {"pets", "agent log"}
EMPTY = "shell"
MAX_NAMES = 26          # widest name part before the "+N" short form
TICK = 0.5              # seconds per spinner frame (calm; each frame = 1 rename)

SPIN = {
    "claude": "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏",
    "codex": "⠁⠈⠐⠠⢀⡀⠄⠂",
    "opencode": "⣾⣽⣻⢿⡿⣟⣯⣷",
}
SPIN_OTHER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
MARK = {"done": "✓", "idle": "◦", "unknown": "◦", "blocked": "!"}
ICONS = set("".join(SPIN.values()) + SPIN_OTHER + "".join(MARK.values()) + "✓◦!"
            + "".join(RAMP_MARK.values()))
SLOTS_EVERY = 20        # steps between two reads of slots.json (10 s)


def strip_icons(label):
    """The text part of a label: icons and "+N" removed, spaces collapsed."""
    words = []
    for w in label.split():
        w = "".join(c for c in w if c not in ICONS)
        if w and not (w.startswith("+") and w[1:].isdigit()):
            words.append(w)
    return " ".join(words)


def icon(agent, frame):
    st = agent.get("agent_status") or "unknown"
    if st == "working":
        sp = SPIN.get(agent.get("agent") or "", SPIN_OTHER)
        return sp[frame % len(sp)]
    return MARK.get(st, "◦")


def agent_name(a):
    return display_text(a.get("name") or a.get("agent") or "agent", 42)


def colours(agents, slots):
    """One marker for each pet colour in the tab, in pane order."""
    marks = []
    for a in agents:
        mark = tab_mark(agent_species(a, slots))
        if mark and mark not in marks:
            marks.append(mark)
    return "".join(marks)


def render(base, agents, frame, main, slots=None):
    """`slots` = the saved model slots. None draws the label with no colour marker."""
    text = plain(base, agents, frame, main)
    marks = colours(agents, slots) if slots is not None else ""
    return marks + " " + text if marks else text


def plain(base, agents, frame, main):
    icons = [icon(a, frame) for a in agents]
    if main:
        return (base + " " + "".join(icons)).strip() if icons else base
    if base is not None:                     # pinned text
        return ("".join(icons) + " " + base).strip() if icons else base
    if not agents:
        return EMPTY
    if len(agents) == 1:
        return icons[0] + " " + agent_name(agents[0])
    names = [agent_name(a) for a in agents]
    full = " ".join(i + " " + n for i, n in zip(icons, names))
    if len(" ".join(names)) <= MAX_NAMES:
        return full
    return "".join(icons) + " " + names[0] + " +%d" % (len(agents) - 1)


class Namer:
    def __init__(self, herdr, dry=False, path=None, colour=False):
        self.h = herdr
        self.dry = dry
        self.colour = colour
        self.slots = {}
        self.path = path or state_dir() / "tab-names.json"
        self.state = read_json(self.path, {})
        self.dirty = False

    def save(self):
        if self.dirty and not self.dry:
            write_json(self.path, self.state)
            self.dirty = False

    def step(self, frame, protected=()):
        if self.colour and frame % SLOTS_EVERY == 0:
            slots = read_json(config_dir() / "slots.json", {})
            self.slots = slots.get("slots", {}) if isinstance(slots, dict) else {}
        tabs = self.h.json("tab", "list")["tabs"]
        agents = self.h.agents()
        by_tab = {}
        for a in agents:
            by_tab.setdefault(a.get("tab_id"), []).append(a)
        first = {}
        for t in tabs:                       # list order = tab bar order
            first.setdefault(t.get("workspace_id"), t["tab_id"])
        live = set()
        out = []
        for t in tabs:
            tid, label = t["tab_id"], t.get("label") or ""
            live.add(tid)
            if tid in protected or label.casefold() in KEEP:
                continue
            ags = sorted(by_tab.get(tid, []), key=lambda a: a.get("pane_id", ""))
            panes = sorted(a.get("pane_id", "") for a in ags)
            main = first.get(t.get("workspace_id")) == tid
            st = self.state.get(tid)
            if st is None:
                # a new tab, or the first run: the main tab keeps its own name,
                # a job tab becomes dynamic.
                st = {"set": label, "original": label, "pin": strip_icons(label) if main or (not ags and not label.isdecimal()) else None,
                      "panes": panes}
                self.state[tid] = st
                self.dirty = True
            elif strip_icons(label) != strip_icons(st["set"]):
                # renamed by someone else (icon changes are only ours): pin it
                st.update(pin=strip_icons(label) or None, panes=panes, original=label)
                self.dirty = True
            if st["pin"] is not None and not main and panes != st["panes"]:
                st.update(pin=None, panes=panes)     # agents changed: dynamic again
                self.dirty = True
            if main and not st["pin"]:
                st["pin"] = str(t.get("number") or 1)
            want = render(st["pin"], ags, frame, main, self.slots if self.colour else None)
            if not ags and not main and st["pin"] is not None and label == st.get("original"):
                want = label                 # a new tab keeps its marker until its agent shows
            if want in KEEP:
                want += " ·"
            if want != label:
                if self.dry:
                    out.append((tid, label, want))
                else:
                    self.h.mutate("tab", "rename", tid, want)
                if strip_icons(want) != strip_icons(st["set"]):
                    self.dirty = True        # save text changes, not frames
                st["set"] = want
        for tid in list(self.state):
            if tid not in live:
                del self.state[tid]
                self.dirty = True
        self.save()
        return out


def restore(herdr):
    path = state_dir() / "tab-names.json"
    state = read_json(path, {})
    if state:
        tabs = herdr.json("tab", "list")["tabs"]
        for tab in tabs:
            tid = tab["tab_id"]
            label = tab.get("label") or ""
            record = state.get(tid, {})
            original = record.get("original")
            if original is not None and strip_icons(label) == strip_icons(record["set"]) and label != original:
                herdr.mutate("tab", "rename", tid, original)
    path.unlink(missing_ok=True)
