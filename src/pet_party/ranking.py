"""Optional weekly benchmark report for explicitly mapped model IDs."""

import csv
import io
import math
import re
import time
import urllib.request

from .paths import config_dir, read_json, state_dir, write_json
from .slots import JOBS


SOURCE = "https://vulcanbench.com/assets/data/swe-v4-board.csv"
WEEK = 7 * 86400


def normal(text):
    return re.sub(r"[^a-z0-9]+", "", text.casefold())


def scores(text):
    reader = csv.DictReader(io.StringIO(text))
    if not {"model", "combined_33"}.issubset(reader.fieldnames or ()):
        raise ValueError("Unexpected benchmark columns.")
    result = {}
    for row in reader:
        try:
            key = normal(row["model"])
            score = float(row["combined_33"])
        except (TypeError, ValueError):
            continue
        if key and math.isfinite(score):
            result[key] = max(result.get(key, score), score)
    if not result:
        raise ValueError("The benchmark had no scores.")
    return result


def fetch():
    request = urllib.request.Request(SOURCE, headers={"User-Agent": "Pet-Party/0.1"})
    with urllib.request.urlopen(request, timeout=15) as response:
        data = response.read(2_000_001)
    if len(data) > 2_000_000:
        raise ValueError("The benchmark file exceeded the size limit.")
    return scores(data.decode("utf-8-sig"))


def ranked(slots, score_map, aliases, scarce, managed):
    proposed = dict(slots)
    for job in ("code", "small"):
        def key(entry):
            model = entry.get("model") or ""
            return normal(aliases.get(model, model))
        keys = [job, *[f"{job}-b{i}" for i in range(1, len(slots) + 1)]]
        comparable = [name for name in keys if name in slots and slots[name] == managed.get(name)
                      and [slots[name].get("kind"), slots[name].get("model")] != scarce
                      and key(slots[name]) in score_map]
        ordered = sorted((slots[name] for name in comparable),
                         key=lambda entry: score_map[key(entry)], reverse=True)
        proposed.update(zip(comparable, ordered))
    return proposed


def run(settings, apply=False, scheduled=False, source=fetch):
    if "ranking" not in settings.get("features", []):
        raise RuntimeError("Enable experimental weekly ranking in setup first.")
    if apply and not settings.get("ranking_apply"):
        raise RuntimeError("Opt in to automatic slot updates in setup first.")
    state = state_dir() / "ranking.json"
    last = read_json(state, {})
    now = time.time()
    if scheduled and now - last.get("time", 0) < WEEK:
        return []
    board = source()
    path = config_dir() / "slots.json"
    config = read_json(path, {"slots": {}})
    slots = config["slots"]
    previous = config.get("generated_slots", {})
    proposed = ranked(slots, board, config.get("ranking_aliases", {}), settings.get("scarce"), previous)
    changes = [name for name in proposed if proposed[name] != slots[name]]
    if apply and changes:
        if read_json(path) != config:
            raise RuntimeError("Slots changed during ranking. Try again.")
        write_json(config_dir() / "slots.before-ranking.json", config)
        updated = {**config, "slots": proposed, "generated_slots": {
            **previous, **{name: proposed[name] for name in changes}
        }}
        write_json(path, updated)
    write_json(state, {"time": now, "source": SOURCE, "applied": apply, "changes": changes})
    return changes
