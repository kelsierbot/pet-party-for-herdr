"""Poll the local session and the saved machines selected in setup."""

import threading
import time

from .herdr import HerdrError, display_text

KIND_SP = {"codex": "codex", "agy": "gemini", "gemini": "gemini",
           "claude": "opus", "opencode": "kimi"}


class Poll(threading.Thread):
    """An offline machine cannot delay the other machines."""

    def __init__(self, herdr, machine, period):
        super().__init__(daemon=True)
        self.herdr, self.machine, self.period = herdr, machine, period
        self.snapshot = (None, None)
        self.stop = threading.Event()

    def run(self):
        while not self.stop.is_set():
            try:
                self.snapshot = self.herdr.agents(self.machine), None
            except (HerdrError, KeyError, TypeError):
                self.snapshot = None, "unavailable"
            self.stop.wait(self.period if self.snapshot[1] is None else 15)


class Fleet:
    def __init__(self, herdr, selected, period=3):
        self.herdr, self.selected, self.period = herdr, set(selected), period
        self.watch = {}
        self.machines = {None: "local"}
        self.refresh_at = 0

    def snapshot(self):
        if self.selected and time.monotonic() >= self.refresh_at:
            self.refresh_at = time.monotonic() + 30
            try:
                self.machines = {None: "local", **{
                    row["id"]: display_text(row.get("label") or row["id"], 40)
                    for row in self.herdr.machines()
                    if row.get("id") in self.selected and row.get("enabled")
                }}
            except HerdrError:
                pass
        for machine in self.watch.keys() - self.machines.keys():
            self.watch.pop(machine).stop.set()
        for machine in self.machines.keys() - self.watch.keys():
            poll = self.watch[machine] = Poll(self.herdr, machine, self.period)
            poll.start()
        return [(machine, label, *self.watch[machine].snapshot)
                for machine, label in self.machines.items()]

    def close(self):
        for poll in self.watch.values():
            poll.stop.set()


KIND_RAMP = {"claude": ("c0", "c1", "c2"), "codex": ("s0", "s1", "s2"),
             "agy": ("b0", "b1", "b2"), "opencode": ("o0", "o1", "o2")}


def variant(sp, kind):
    """Species key: shape from the model, body colour from the plan (agent kind)."""
    from .pets import SPECIES
    ramp = KIND_RAMP.get(kind)
    base = SPECIES[sp]
    # codex and gemini keep their own ramp under another kind, but not under
    # OpenCode: there the body is the OpenCode violet like every pet.
    if not ramp or ramp == base["ramp"] or (sp in ("codex", "gemini") and kind != "opencode"):
        return sp
    key = sp + "@" + kind
    if key not in SPECIES:
        d = dict(base)
        d["ramp"] = ramp
        if d["p"] == base["ramp"][0]:
            d["p"] = ramp[0]
        SPECIES[key] = d
    return key


def model_species(s):
    """Species from a model word: any case, provider prefix (opencode-go/,
    litellm/, anthropic/) or a gguf file name."""
    s = (s or "").lower().strip()
    for k in ("kimi", "qwen", "minimax"):
        if k in s:
            return k
    for k in ("fable", "opus", "sonnet", "haiku"):
        if k in s:
            return k
    if "gemini" in s:
        return "gemini"
    if "gpt" in s or "codex" in s:
        return "codex"
    return None


def agent_species(agent, slots):
    """The pet of one agent row: the model of its slot, then its agent kind.
    The pets pane and the tab markers use this one rule."""
    kind, name = agent.get("agent"), agent.get("name") or ""
    model = slots.get(name, {}).get("model") or slots.get(name.split("@", 1)[0], {}).get("model")
    return variant(model_species(model) or KIND_SP.get(kind, "opus"), kind)
