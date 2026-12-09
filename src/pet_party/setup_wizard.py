"""Review and apply a per-user setup plan."""

import os
import shutil
import sys
import time
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from . import agent_watch, machine_watch, pane, slots, tool_updates
from .herdr import Herdr, HerdrError, display_text
from .paths import atomic_write, config_dir, exclusive, json_text, read_json, state_dir
from .services import (
    Service,
    ServiceError,
    default_manager,
    supported_managers,
    unit_path,
)

FEATURES = {
    "pets": "Animated pets",
    "agent-log": "Agent activity log",
    "tab-names": "Live tab names",
    "slots": "Model slots and agent rules",
    "agent-watcher": "Close tracked panes on the completion marker",
    "machine-watch": "Check selected SSH machines and reconnect them",
    "limits": "Plan limits (experimental)",
    "ranking": "Weekly model ranking (experimental)",
}
CORE = tuple(FEATURES)[:-2]
SETTINGS = "settings.json"
PLUGIN_ID = "pet-party.herdr"
ROUTING_ENV = ("HERDR_CONFIG_PATH", "HERDR_SOCKET_PATH", "XDG_CONFIG_HOME", "XDG_STATE_HOME",
               "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR")


def settings_path():
    return config_dir() / SETTINGS


def runtime_args():
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).resolve())]
    return [str(Path(getattr(sys, "_base_executable", sys.executable)).resolve()),
            str(state_dir() / "runtime" / "launch.py")]


def service_for(settings):
    return Service(settings.get("manager", "none"), tuple(settings.get("service_argv", [])))


def gui_herdr(settings, allow_untested=False, env=None):
    environment = dict(os.environ if env is None else env)
    saved = settings.get("herdr_env", {})
    # A pane already bound to a server supplies its own endpoint.
    if not environment.get("HERDR_SOCKET_PATH"):
        environment = {**environment, **saved}
    return Herdr(env=environment, allow_untested=allow_untested or settings.get("allow_untested", False))


def doctor(herdr):
    version, suffix = herdr.version(refresh=True)
    from .herdr import VERSION_RANGE
    print(f"Herdr TUI {version}{suffix or ''}")
    print(f"Tested with Herdr {VERSION_RANGE['minimum']} through {VERSION_RANGE['maximum_tested']}.")
    status = herdr.json("status", "server", "--json")
    running = status.get("running") and status.get("compatible") is not False
    print(f"Server: {'ready' if running else 'unavailable or incompatible'}")
    if not {"pane.list", "agent.list", "tab.list"}.issubset(herdr.schema_methods()):
        raise HerdrError("Herdr did not return its TUI API schema.")
    print("API schema: available")
    print(f"Service: {default_manager()}")
    return bool(running)


def ask(prompt, default="", defaults=False):
    if defaults:
        return default
    answer = input(f"{prompt}" + (f" [{default}]" if default else "") + " ").strip()
    return answer or default


def yes(prompt, default=False, defaults=False):
    while True:
        response = ask(f"{prompt} (yes/no)", "yes" if default else "no", defaults).casefold()
        if response in {"yes", "y", "no", "n"}:
            return response.startswith("y")
        print("Enter yes or no.")


def selections(title, items, default=(), defaults=False, maximum=None):
    if not items:
        print(f"{title} — no choices available.")
        return []
    print(title)
    keys = list(items)
    for index, key in enumerate(keys, 1):
        print(f"  {index}. {items[key]}")
    default_text = ",".join(str(keys.index(key) + 1) for key in default if key in items) or "none"
    while True:
        answer = ask("Enter numbers separated by commas, or none.", default_text, defaults)
        if answer.casefold() == "none":
            return []
        try:
            indexes = list(dict.fromkeys(int(part.strip()) for part in answer.split(",")))
            if not indexes or any(not 1 <= i <= len(keys) for i in indexes):
                raise ValueError
        except ValueError:
            print("Enter only the listed numbers.")
            continue
        if maximum and len(indexes) > maximum:
            print(f"Select at most {maximum}.")
            continue
        return [keys[i - 1] for i in indexes]


def survey(herdr, old, dry_run, defaults, service_mode):
    print("Pet Party setup. Use your agent tools to sign in before setup.")
    try:
        ready = doctor(herdr)
        if not dry_run:
            herdr.check_mutation()
            if not ready:
                raise HerdrError("Start the Herdr TUI server first.")
            herdr.check_server()
    except HerdrError as error:
        if not dry_run:
            raise
        print(f"Preflight: {error}")
    detected = {key: name + (" (CLI found)" if shutil.which(key) else " (CLI missing from PATH)")
                for key, name in slots.PLANS.items()}
    plans = selections("Select subscriptions with a signed-in CLI.", detected, old.get("plans", {}), defaults)
    names = {}
    for key in plans:
        while True:
            value = ask(f"Plan name for {slots.PLANS[key]}.", old.get("plans", {}).get(key) or "default", defaults)
            if value and value == display_text(value, 64):
                names[key] = value
                break
            print("Enter a plan name with up to 64 printable characters.")
    models = []
    for key in plans:
        saved = [model or "default" for kind, model in old.get("models", []) if kind == key]
        while True:
            value = ask(f"Model IDs for {slots.PLANS[key]}, in order. Use commas between IDs.",
                        ",".join(saved) or "default", defaults)
            model_ids = list(dict.fromkeys(model.strip() for model in value.split(",")))
            if len(model_ids) <= 8 and all(slots.MODEL_ID.fullmatch(model) for model in model_ids):
                models.extend((key, "" if model == "default" else model) for model in model_ids)
                break
            print("Enter up to eight model IDs without spaces.")
    scarce = None
    allowed = []
    if models:
        pool = {index: f"{slots.PLANS[kind]} / {model or 'default'}"
                for index, (kind, model) in enumerate(models)}
        saved_scarce = [index for index, model in enumerate(models) if list(model) == old.get("scarce")]
        scarce_ids = selections("Select the preferred scarce model, if any.", pool,
                                saved_scarce, defaults, maximum=1)
        if scarce_ids:
            scarce = models[scarce_ids[0]]
            allowed = selections("Select tasks that can use the scarce model.", slots.JOBS,
                                 old.get("scarce_jobs", ("code",)), defaults)
    try:
        machines = {row["id"]: display_text(row.get("label") or row["id"]) for row in herdr.machines()}
    except HerdrError:
        if not dry_run:
            raise
        machines = {}
    selected = selections("Select saved machines to observe. The local session is always included.",
                          machines, old.get("machines", []), defaults)
    print("Machine watch uses non-interactive SSH. Recent agent metadata stays on this machine.")
    print("Limits may query provider CLIs. Weekly ranking downloads a public benchmark.")
    features = selections("Select features. Experimental features are off by default.",
                          FEATURES, old.get("features", CORE), defaults)
    layout = old.get("agent_layout", "tab")
    if "slots" in features:
        layout = "tab" if yes("Open each slot agent in its own tab. Answer no to split the current pane",
                              layout != "split", defaults) else "split"
    collector = None
    if "limits" in features and selected:
        requested = selections("Select an optional limits collector. Use none for this machine.",
                               {key: machines[key] for key in selected},
                               (old.get("limits_collector"),), defaults, maximum=1)
        collector = requested[0] if requested else None
    apply_ranking = "ranking" in features and yes(
        "Allow weekly ranking to reorder generated coding slots", old.get("ranking_apply", False), defaults)
    mode = service_mode or default_manager()
    if service_mode is None:
        modes = {key: key for key in supported_managers()}
        choice = selections("Select a background service manager.", modes,
                            (old.get("manager", mode),), defaults, maximum=1)
        mode = choice[0] if choice else "none"
    if mode not in supported_managers():
        raise ServiceError("The selected service manager does not support this OS.")
    updates, update_time = tool_update_choice(old, mode, defaults)
    plugin = os.environ.get("HERDR_PLUGIN_ID") == PLUGIN_ID
    displays = plugin and any(key in features for key in ("pets", "agent-log", "limits")) and yes(
        "Keep the selected views open in Herdr tabs", default=True, defaults=defaults)
    workspace = os.environ.get("HERDR_WORKSPACE_ID") if displays else None
    arguments = [*runtime_args(), "service", "--config-dir", str(config_dir()),
                 "--state-dir", str(state_dir())]
    setting = {
        **old, "schema": 1, "features": features, "plans": names, "machines": selected,
        "limits_collector": collector, "scarce": list(scarce) if scarce else None,
        "scarce_jobs": allowed, "models": models, "agent_layout": layout,
        "ranking_apply": apply_ranking, "keep_displays": displays, "workspace": workspace,
        "manager": mode, "service_argv": arguments,
        "tool_updates": updates, "tool_updates_at": update_time,
        "tool_updates_argv": [*runtime_args(), "tool-updates", "run", "--config-dir", str(config_dir()),
                              "--state-dir", str(state_dir())],
        "herdr_env": {**{key: herdr.env[key] for key in ROUTING_ENV if herdr.env.get(key)},
                      "HERDR_BIN_PATH": herdr.binary, "PATH": herdr.env.get("PATH", os.defpath)},
        "allow_untested": herdr.allow_untested,
    }
    entries = slots.templates(models, scarce, allowed) if "slots" in features else {}
    return setting, entries


def tool_update_choice(old, mode, defaults):
    """Ask the opt-in question for daily tool updates. Return (on, time)."""
    saved = old.get("tool_updates_at", tool_updates.DEFAULT_TIME)
    if not tool_updates.supported():
        print("Daily tool updates are not available on Windows.")
        return False, saved
    print("Daily tool updates run the official update command of each AI command-line tool once a day.")
    print("A tool with a working agent is skipped. Idle sessions of a tool close before its update. "
          "Herdr is never updated.")
    print(tool_updates.summary(tool_updates.detect_all()))
    if not yes("Keep your AI command-line tools up to date each day", old.get("tool_updates", False), defaults):
        return False, saved
    if mode not in tool_updates.MANAGERS:
        print("This service manager has no schedule. Start an update with pet-party tool-updates run.")
        return True, saved
    while True:
        answer = ask("Time for the daily update, as HH:MM in 24-hour form.", saved, defaults)
        try:
            hour, minute = tool_updates.clock(answer)
            return True, f"{hour:02d}:{minute:02d}"
        except ValueError as error:
            print(error)


def tool_updates_off():
    """Remove the daily schedule and record the part as off. Other settings stay."""
    with exclusive(state_dir() / "setup.lock") as locked:
        if not locked:
            raise RuntimeError("Another setup is running.")
        settings = read_json(settings_path(), {})
        if not settings.get("tool_updates"):
            return False
        tool_updates.timer_for(settings).remove()
        atomic_write(settings_path(), json_text({**settings, "tool_updates": False}).encode())
        return True


def merge_slots(previous, entries):
    values = dict(previous.get("slots", {}))
    generated = previous.get("generated_slots", {})
    for name, prior in generated.items():
        if values.get(name) == prior:
            values.pop(name)
    own = {name: entry for name, entry in entries.items() if name not in values}
    values.update(own)
    return {**previous, "slots": values, "generated_slots": own}


def rule_content(watch):
    base = Path(__file__).with_name("rules.example.txt").read_text(encoding="utf-8")
    if watch:
        base += ("End a completed task with JOB DONE on its own line.\n"
                 "If you need input, use NEEDS OWNER: followed by your question.\n")
    return base.encode()


def file_bytes(path):
    return path.read_bytes() if path.is_file() else None


def restore_file(path, content):
    if content is None:
        path.unlink(missing_ok=True)
    else:
        atomic_write(path, content)


def install(settings, entries, previous):
    new_service, old_service = service_for(settings), service_for(previous)
    new_timer, old_timer = tool_updates.timer_for(settings), tool_updates.timer_for(previous)
    root = config_dir()
    old_slots = read_json(root / "slots.json", {})
    changes = {}
    if "slots" in settings["features"] or old_slots.get("generated_slots"):
        changes[root / "slots.json"] = json_text(merge_slots(old_slots, entries)).encode()
    rules = root / "rules.txt"
    old_rule = file_bytes(rules)
    if "slots" in settings["features"] and (old_rule is None or (
            previous.get("owned_rules") and old_rule == rule_content(
                "agent-watcher" in previous.get("features", [])))):
        changes[rules] = rule_content("agent-watcher" in settings["features"])
        settings["owned_rules"] = True
    if not getattr(sys, "frozen", False):
        runtime = state_dir() / "runtime"
        root_package = Path(__file__).parent
        for source in root_package.rglob("*"):
            if source.is_file() and source.suffix in {".py", ".json", ".txt"}:
                target = runtime / "pet_party" / source.relative_to(root_package)
                changes[target] = source.read_bytes()
        changes[runtime / "launch.py"] = b"import sys\nsys.dont_write_bytecode = True\nfrom pet_party.cli import main\nraise SystemExit(main())\n"
        settings["runtime_files"] = {str(path.relative_to(runtime)): sha256(data).hexdigest()
                                     for path, data in changes.items() if runtime in path.parents}
    changes[settings_path()] = json_text(settings).encode()
    backup = {path: file_bytes(path) for path in changes}
    old_removed = False
    timer_removed = False
    new_started = False
    if new_service.manager != old_service.manager or not previous:
        new_service.ensure_owned(unit_path(new_service.manager), False)
    if new_timer.changed() and (new_timer.manager != old_timer.manager or old_timer.changed()):
        raise ServiceError("A tool update schedule file with this name already exists.")
    # The service reads config on startup. Stop it before updating managed files.
    try:
        if previous:
            old_timer.remove()
            timer_removed = True
            old_service.remove()
            old_removed = True
        for path, content in changes.items():
            if path.parent == root and backup[path] is not None and backup[path] != content:
                atomic_write(root / "backup" / path.name, backup[path])
            if backup[path] != content:
                atomic_write(path, content)
        new_started = True
        new_service.install()
        new_timer.install()
    except (OSError, ServiceError):
        failures = []
        if new_started:
            try:
                new_timer.remove(partial=True)
                new_service.remove(partial=True)
            except (OSError, ServiceError):
                failures.append("new service")
        for path, content in backup.items():
            try:
                restore_file(path, content)
            except OSError:
                failures.append(path.name)
        if timer_removed:
            try:
                if old_removed:
                    old_service.install()
                old_timer.install()
            except (OSError, ServiceError):
                failures.append("previous service")
        if failures:
            raise RuntimeError("Setup rollback needs repair: " + ", ".join(failures)) from None
        raise


def smoke_agent(herdr, kind, settings):
    name = "pet-party-test-" + uuid4().hex[:8]
    challenge = "PET PARTY READY " + uuid4().hex[:12]
    record = herdr.new_tab("Pet Party test", cwd=Path.home())
    path, row = agent_watch.register(record, "smoke", name=name, challenge=challenge)
    try:
        herdr.start_agent(name, kind, row["pane"])
        herdr.mutate("agent", "prompt", name, f"Reply with a single line that contains exactly: {challenge}")
        result = agent_watch.wait_for_smoke(herdr, path, row)
        if result != "done":
            raise RuntimeError(f"The smoke agent result was {result}. Inspect the test pane.")
        selected = {"agent-log", "tab-names"}.intersection(settings["features"])
        if selected and settings["manager"] not in {"none", "cron"}:
            deadline = time.monotonic() + 10
            while selected and time.monotonic() < deadline:
                if "agent-log" in selected:
                    log = read_json(state_dir() / "agent-log.json", {})
                    if any(agent.get("name") == name for agent in log.get("active", {}).values()):
                        selected.remove("agent-log")
                if "tab-names" in selected:
                    tab = herdr.json("tab", "get", row["tab"])["tab"]
                    if name in tab["label"]:
                        selected.remove("tab-names")
                if selected:
                    time.sleep(0.5)
            if selected:
                missing = ", ".join(sorted(selected))
                print(f"Background checks did not observe the test: {missing}. Check the service log.")
            else:
                print("The selected background views observed the test agent.")
        elif selected:
            print("Live view checks need a continuously running service.")
        agent_watch.forget_or_close(herdr, path, row, close=True)
        print("Smoke agent passed. The watcher verified the response and closed the test pane.")
    except HerdrError:
        raise RuntimeError("The smoke agent could not finish. Inspect the test pane.") from None


def setup(herdr, dry_run=False, defaults=False, service_mode=None):
    previous = read_json(settings_path(), {})
    settings, entries = survey(herdr, previous, dry_run, defaults, service_mode)
    print("\nSetup changes")
    print(f"  Settings: {settings_path()}")
    if "slots" in settings["features"] or (config_dir() / "slots.json").is_file():
        print(f"  Slots: {config_dir() / 'slots.json'} ({len(entries)} proposed entries)")
    if "slots" in settings["features"]:
        print(f"  Rules: {config_dir() / 'rules.txt'}")
        print("  Slot agents: " + ("split the current pane" if settings.get("agent_layout") == "split"
                                 else "one agent in each tab"))
    print(f"  Previous settings: {config_dir() / 'backup'}")
    print(f"  State and background logs: {state_dir()}")
    if not getattr(sys, "frozen", False):
        print(f"  Service runtime: {state_dir() / 'runtime'}")
    print(f"  Background mode: {service_for(settings).describe()}")
    if settings.get("tool_updates"):
        print(f"  Daily tool updates: {tool_updates.timer_for(settings).describe()}")
        print(f"  Tool update log: {state_dir() / tool_updates.LOG_NAME}")
    elif previous.get("tool_updates"):
        print(f"  Remove daily tool updates: {tool_updates.timer_for(previous).describe()}")
    if settings.get("keep_displays"):
        print("  Open the selected plugin panes in the current Herdr workspace.")
    if previous.get("manager") and previous["manager"] != settings["manager"]:
        print(f"  Remove previous background mode: {service_for(previous).describe()}")
    if dry_run:
        print("Dry run complete. No files, services, panes, or agent prompts changed.")
        return
    if not yes("Apply these changes"):
        print("Setup cancelled.")
        return
    with exclusive(state_dir() / "setup.lock") as locked:
        if not locked or read_json(settings_path(), {}) != previous:
            raise RuntimeError("Another setup changed the configuration. Run setup again.")
        install(settings, entries, previous)
    if not doctor(herdr):
        raise RuntimeError("Setup is saved, but the Herdr server is unavailable.")
    print(pane.demo(plain=True))
    print("Setup is ready. Use pet-party uninstall to remove its managed files and services.")
    choices = {key: slots.PLANS[key] for key in settings["plans"] if shutil.which(key)}
    if choices and yes("Start one smoke-test agent? The test can use plan quota"):
        selected = selections("Select one CLI for the smoke test.", choices, maximum=1)
        if selected:
            smoke_agent(herdr, selected[0], settings)


def uninstall(herdr, dry_run=False):
    settings = read_json(settings_path(), {})
    if not settings:
        print("No Pet Party setup is recorded.")
        return
    service = service_for(settings)
    print(f"{'Would remove' if dry_run else 'Remove'} {service.describe()}.")
    timer = tool_updates.timer_for(settings)
    if settings.get("tool_updates"):
        print(f"{'Would remove' if dry_run else 'Remove'} daily tool updates: {timer.describe()}.")
    if dry_run:
        return
    with exclusive(state_dir() / "setup.lock") as locked:
        if not locked:
            raise RuntimeError("Another setup is running.")
        timer.remove()
        service.remove()
        with exclusive(state_dir() / "runner.lock") as stopped:
            if not stopped:
                raise RuntimeError("The service is still active. Stop any manual service and retry.")
            machine_watch.restore(herdr)
            for path, row in agent_watch.records("display"):
                agent_watch.forget_or_close(herdr, path, row, close=True)
            from .tabnames import restore
            restore(herdr)
            slot_file = config_dir() / "slots.json"
            if slot_file.is_file():
                remaining = merge_slots(read_json(slot_file), {})
                remaining.pop("generated_slots", None)
                if set(remaining) != {"slots"} or remaining["slots"]:
                    atomic_write(slot_file, json_text(remaining).encode())
                else:
                    slot_file.unlink()
            rules = config_dir() / "rules.txt"
            if settings.get("owned_rules") and file_bytes(rules) == rule_content(
                    "agent-watcher" in settings.get("features", [])):
                rules.unlink()
            runtime = state_dir() / "runtime"
            for relative, digest in settings.get("runtime_files", {}).items():
                path = runtime / relative
                if runtime.resolve() in path.resolve().parents and path.is_file():
                    if sha256(path.read_bytes()).hexdigest() == digest:
                        path.unlink()
            settings_path().unlink()
    print("Pet Party services and managed settings removed. Backups and reports are available for review.")
