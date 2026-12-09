"""Run the selected background jobs with one service process."""

import os
import time

from . import agent_watch, machine_watch, ranking, routing
from .agent_log import AgentLog, service_logger
from .fleet import Fleet
from .herdr import HerdrError
from .paths import exclusive, state_dir
from .setup_wizard import PLUGIN_ID
from .tabnames import Namer

DISPLAYS = {"pets", "agent-log", "limits"}


def maintain_displays(herdr, settings):
    desired = (DISPLAYS.intersection(settings["features"]) if settings.get("keep_displays") else set())
    live_tabs = set()
    existing = set()
    for path, row in agent_watch.records("display"):
        try:
            if not herdr.owns(row["pane"], row["terminal"]):
                path.unlink(missing_ok=True)
                continue
        except HerdrError as error:
            if agent_watch.gone(error):
                path.unlink(missing_ok=True)
                continue
            raise
        if row["view"] not in desired:
            agent_watch.forget_or_close(herdr, path, row, close=True)
            continue
        existing.add(row["view"])
        live_tabs.add(row["tab"])
    if desired - existing:
        workspaces = herdr.json("workspace", "list")["workspaces"]
        seen = {row["workspace_id"] for row in workspaces}
        if not seen:
            return live_tabs
        workspace = settings.get("workspace")
        if workspace not in seen:
            workspace = workspaces[0]["workspace_id"]
        for name in sorted(desired - existing):
            entry = f"{name}-windows" if os.name == "nt" else name
            opened = herdr.open_display(PLUGIN_ID, entry, workspace)
            _, row = agent_watch.register(opened, "display", view=name)
            live_tabs.add(row["tab"])
    return live_tabs


def run(herdr, settings, once=False):
    if not settings:
        raise RuntimeError("Run setup before starting the service.")
    os.environ["PATH"] = herdr.env.get("PATH") or os.defpath
    with exclusive(state_dir() / "runner.lock") as locked:
        if not locked:
            if once:
                return
            raise RuntimeError("The Pet Party service is already running.")
        _loop(herdr, settings, once)


def _loop(herdr, settings, once):
    features = settings["features"]
    log = service_logger()
    activity = AgentLog() if "agent-log" in features else None
    fleet = Fleet(herdr, settings.get("machines", [])) if activity and not once else None
    tab_names = (Namer(herdr, colour=settings.get("tab_colours", False))
                 if "tab-names" in features else None)
    machine_ids = settings.get("machines", [])
    deadlines = {}

    def job(name, seconds, run_job):
        now = time.monotonic()
        if now < deadlines.get(name, 0):
            return
        try:
            run_job()
        except HerdrError as error:
            log.warning("%s: %s", name, error)
        except (OSError, RuntimeError, ValueError, KeyError, TypeError) as error:
            log.warning("%s failed (%s).", name, type(error).__name__)
        finally:
            deadlines[name] = now + seconds

    def log_step():
        if fleet:
            activity.step(fleet.snapshot())
        else:
            machines = [(None, "local")]
            selected = set(machine_ids)
            if selected:
                machines.extend((r["id"], r.get("label") or "saved machine") for r in herdr.machines()
                                if r["id"] in selected and r["enabled"])
            data = []
            for machine, label in machines:
                try:
                    data.append((machine, label, herdr.agents(machine), None))
                except HerdrError:
                    continue
            activity.step(data)

    def rank_step():
        with exclusive(state_dir() / "setup.lock") as locked:
            if locked:
                ranking.run(settings, apply=settings.get("ranking_apply", False), scheduled=True)

    protected = set()
    frame = 0
    try:
        while True:
            if tab_names or set(features) & {"pets", "agent-log", "limits", "agent-watcher", "machine-watch"}:
                if time.monotonic() >= deadlines.get("version", 0):
                    try:
                        herdr.check_mutation(refresh=True)
                        deadlines["version"] = time.monotonic() + 60
                    except HerdrError as error:
                        log.warning("%s", error)
                        if once:
                            return
                        time.sleep(30)
                        continue
            job("views", 15, lambda: replace_protected(herdr, settings, protected))
            if tab_names:
                job("tab names", 1, lambda current=frame: tab_names.step(current, protected))
            if activity:
                job("agent log", 3, log_step)
            if "agent-watcher" in features:
                job("agent watcher", 3, lambda: agent_watch.step(herdr, herdr.agents()))
            marked = (state_dir() / "machines.json").is_file()
            if "machine-watch" in features and machine_ids:
                job("machine watch", 60, lambda: machine_watch.step(herdr, machine_ids))
            elif marked:
                job("machine watch cleanup", 60, lambda: machine_watch.restore(herdr))
            if "ranking" in features:
                job("ranking", 3600, rank_step)
            if {"slots", "limits"}.issubset(features):
                job("route", 60, lambda: routing.service_step(settings, herdr))
            if once:
                break
            frame += 1
            time.sleep(0.5)
    finally:
        if fleet:
            fleet.close()


def replace_protected(herdr, settings, protected):
    result = maintain_displays(herdr, settings)
    protected.clear()
    protected.update(result)
