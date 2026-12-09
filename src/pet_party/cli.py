"""Pet Party terminal commands."""

import argparse
import json
import os
import shutil
import sys
import time
import webbrowser
from pathlib import Path

from . import (
    agent_log,
    limits,
    pane,
    ranking,
    routing,
    runner,
    setup_wizard,
    slots,
    tool_updates,
)
from .herdr import display_text
from .paths import config_dir, exclusive, read_json, state_dir
from .tabnames import Namer
from .terminal import read_keys, terminal_mode

VERSION = "0.2.0"
CREDIT = "Made by Starshade. An unofficial add-on for Herdr TUI. Herdr is a separate project by its contributors."
DONATE = "https://ko-fi.com/F2F21E0DK0"
SUPPORT = "A donation is never required, but appreciated for Pet Party's development."


def parser():
    cli = argparse.ArgumentParser(prog="pet-party", description="Pixel pets and agent tools for Herdr TUI.")
    cli.add_argument("--version", action="version", version=f"%(prog)s {VERSION}\n{CREDIT}")
    cli.add_argument("--allow-untested-herdr", action="store_true",
                     help="allow mutations when Herdr is outside the tested range")
    commands = cli.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("setup", help="configure the add-on")
    setup.add_argument("--dry-run", action="store_true")
    setup.add_argument("--defaults", action="store_true", help="use default answers in a dry run")
    setup.add_argument("--service", choices=["systemd", "launchd", "windows", "cron", "none"])
    remove = commands.add_parser("uninstall", help="remove the service and managed settings")
    remove.add_argument("--dry-run", action="store_true")
    commands.add_parser("doctor", help="check Herdr TUI and service availability")
    commands.add_parser("about", help="show the version and credits")
    donate = commands.add_parser("donate", help="show the support link")
    donate.add_argument("--open", action="store_true", help="open Ko-fi in your browser")
    demo = commands.add_parser("demo", help="render the fictional pets and agent log")
    demo.add_argument("--plain", action="store_true")
    pets = commands.add_parser("pets", help="open the animated pets display")
    pets.add_argument("--half", action="store_true", help="use half-block text graphics")
    pets.add_argument("--demo", action="store_true")
    log = commands.add_parser("agent-log", help="show recent agent activity")
    log.add_argument("--watch", action="store_true")
    log.add_argument("--demo", action="store_true")
    meters = commands.add_parser("limits", help="show opt-in plan limits (experimental)")
    meters.add_argument("--watch", action="store_true")
    meters.add_argument("--json", action="store_true")
    meters.add_argument("--local", action="store_true", help="ignore the remote limits collector")
    meters.add_argument("--capture-claude", action="store_true")
    meters.add_argument("--demo", action="store_true")
    service = commands.add_parser("service", help="run the configured background jobs")
    service.add_argument("--once", action="store_true")
    service.add_argument("--config-dir", type=Path, help=argparse.SUPPRESS)
    service.add_argument("--state-dir", type=Path, help=argparse.SUPPRESS)
    name_tabs = commands.add_parser("tab-names", help="preview one live-tab rename cycle")
    name_tabs.add_argument("--dry-run", action="store_true", required=True)
    rank = commands.add_parser("ranking", help="fetch a model ranking proposal (experimental)")
    rank.add_argument("--apply", action="store_true")
    route = commands.add_parser("route", help="skip slots whose plan limit is full (experimental)")
    route.add_argument("--json", action="store_true")
    route.add_argument("--no-schedule", action="store_true", help="do not plan re-runs at reset times")
    route.add_argument("--schedule-only", action="store_true",
                       help="plan re-runs from the saved route without reading limits")
    route.add_argument("--config-dir", type=Path, help=argparse.SUPPRESS)
    route.add_argument("--state-dir", type=Path, help=argparse.SUPPRESS)
    updates = commands.add_parser(
        "tool-updates", help="keep your AI command-line tools up to date (opt-in)",
        description="Run the official update command of each AI command-line tool that is installed: "
                    "Claude Code, Codex, Antigravity CLI and OpenCode. A tool that updates itself is left "
                    "alone. A tool with a working agent in Herdr is skipped. Idle sessions of a tool get "
                    "TERM before its update, never KILL. Herdr is never updated. Turn the daily schedule "
                    "on in pet-party setup.")
    update = updates.add_subparsers(dest="operation", required=True)
    update.add_parser("status", help="show the schedule, the tools found and their update commands")
    update_run = update.add_parser("run", help="update the tools now")
    update_run.add_argument("--dry-run", action="store_true",
                            help="print the plan; stop no process and run no update")
    update_run.add_argument("--config-dir", type=Path, help=argparse.SUPPRESS)
    update_run.add_argument("--state-dir", type=Path, help=argparse.SUPPRESS)
    update.add_parser("off", help="remove the daily schedule")
    slot = commands.add_parser("slot", help="list or start configured model slots")
    sub = slot.add_subparsers(dest="operation", required=True)
    sub.add_parser("list")
    launch = sub.add_parser("run")
    launch.add_argument("slot")
    launch.add_argument("--pane", help="split this pane to the right (the default is a new tab)")
    launch.add_argument("--cwd")
    launch.add_argument("--prompt", help="send your task with the generated rules")
    launch.add_argument("--exact", action="store_true", help="start this slot even if its plan limit is full")
    return cli


def monitor(render, watch, interval):
    if not watch or not sys.stdin.isatty() or not sys.stdout.isatty():
        print(render())
        return
    with terminal_mode():
        print("\x1b[?1049h\x1b[?25l", end="", flush=True)
        try:
            while True:
                columns, rows = shutil.get_terminal_size((80, 24))
                page = render().splitlines()[:max(0, rows - 2)]
                lines = "\n".join(line[:columns] + ("\x1b[0m" if "\x1b" in line else "") for line in page)
                print(f"\x1b[H\x1b[2J{lines}\n\nq to close", flush=True)
                end = time.monotonic() + interval
                while time.monotonic() < end:
                    if read_keys(min(0.25, end - time.monotonic())).lower() in {"q", "\x03"}:
                        return
        finally:
            print("\x1b[?25h\x1b[?1049l", end="", flush=True)


def execute(args):
    cmd = args.command
    if cmd == "about":
        print(f"Pet Party for Herdr {VERSION}\n{CREDIT}\n{SUPPORT}")
        return 0
    if cmd == "donate":
        print(f"{SUPPORT}\n{DONATE}")
        if args.open:
            webbrowser.open(DONATE)
        return 0
    if cmd == "demo":
        print(pane.demo(plain=args.plain))
        print()
        print(agent_log.render(demo=True))
        return 0
    if cmd in {"service", "route", "tool-updates"}:
        if getattr(args, "config_dir", None):
            os.environ["PET_PARTY_CONFIG_DIR"] = str(args.config_dir)
        if getattr(args, "state_dir", None):
            os.environ["PET_PARTY_STATE_DIR"] = str(args.state_dir)
    settings = read_json(setup_wizard.settings_path(), {})
    herdr = setup_wizard.gui_herdr(
        settings if cmd != "setup" else {}, args.allow_untested_herdr)
    if cmd == "setup":
        if args.defaults and not args.dry_run:
            raise RuntimeError("--defaults requires --dry-run.")
        setup_wizard.setup(herdr, args.dry_run, args.defaults, args.service)
    elif cmd == "doctor":
        return 0 if setup_wizard.doctor(herdr) else 1
    elif cmd == "uninstall":
        setup_wizard.uninstall(herdr, args.dry_run)
    elif cmd == "service":
        runner.run(herdr, settings, args.once)
    elif cmd == "pets":
        pane.Pane(herdr, settings, "half" if args.half else "auto", args.demo).run()
    elif cmd == "agent-log":
        monitor(lambda: agent_log.render(demo=args.demo), args.watch, 2)
    elif cmd == "limits":
        if args.capture_claude:
            limits.capture(settings)
        else:
            def readings():
                return limits.DEMO if args.demo else limits.collect(settings, None if args.local else herdr)
            if args.json:
                print(json.dumps(readings()))
            else:
                styled = sys.stdout.isatty()
                def page():
                    if args.demo:
                        return limits.render(readings(), limits.demo_route(), styled)
                    route = routing.load() if "slots" in settings.get("features", []) else None
                    return limits.render(readings(), route, styled)
                monitor(page, args.watch, 60)
    elif cmd == "tab-names":
        for _, old, new in Namer(herdr, dry=True, colour=settings.get("tab_colours", False)).step(0):
            print(f"{display_text(old)} → {display_text(new)}")
    elif cmd == "ranking":
        with exclusive(state_dir() / "setup.lock") as locked:
            if not locked:
                raise RuntimeError("Another setup or ranking operation is running.")
            changed = ranking.run(settings, apply=args.apply)
        print(("Updated" if args.apply else "Proposed") + " slots: " + (", ".join(changed) or "none"))
    elif cmd == "route":
        if args.schedule_only:
            from . import reruns
            state = read_json(routing.route_path(), {}) or {}
            rows = reruns.schedule(settings.get("manager", "none"), routing.route_argv(settings),
                                   state.get("reruns", []))
        else:
            state, rows = routing.refresh(settings, herdr,
                                          schedule=not args.no_schedule)
            state = routing.load() or state
        if args.json:
            print(json.dumps(state))
        else:
            if not args.schedule_only:
                print(routing.render(state, style=sys.stdout.isatty()))
            for stamp, method, ok in rows:
                print(f"Re-run {routing.when(stamp)}: {method}" + ("" if ok else " (failed)"))
    elif cmd == "tool-updates":
        if args.operation == "status":
            print(tool_updates.status(settings))
        elif args.operation == "off":
            print("Daily tool updates are off. The schedule is removed." if setup_wizard.tool_updates_off()
                  else "Daily tool updates were not on.")
        else:
            with exclusive(state_dir() / "tool-updates.lock") as locked:
                if not locked:
                    raise RuntimeError("Another tool update is running.")
                return 0 if tool_updates.run(herdr, settings, args.dry_run) else 1
    elif cmd == "slot":
        if args.operation == "list":
            items = read_json(config_dir() / "slots.json", {}).get("slots", {})
            state = routing.load()
            styled = sys.stdout.isatty()
            for name, row in items.items():
                fields = (name, row.get("kind", "unknown"), row.get("model") or "default")
                text = "  ".join(display_text(field) for field in fields)
                target, skip = routing.resolve(name, state)
                if skip:
                    use = items.get(target, {}).get("model") or "default"
                    back = routing.when(skip.get("back_at")) if skip.get("back_at") else "after its reset"
                    text = (f"{routing.DIM}{text}{routing.CLEAR}" if styled else f"{text}  [skipped]")
                    text += f"  limit full, back {back}  in use now: {display_text(use)}"
                print(text)
        else:
            target, skip = (args.slot, None) if args.exact else routing.resolve(args.slot)
            if skip:
                back = routing.when(skip.get("back_at")) if skip.get("back_at") else "after its reset"
                print(f"{args.slot}: {skip['reason']}, back {back}. In use now: {target}.", file=sys.stderr)
            print(slots.launch(herdr, settings, target, args.pane, args.cwd, args.prompt))
    return 0


def main(argv=None):
    try:
        os.umask(0o077)
        return execute(parser().parse_args(argv))
    except EOFError:
        print("Setup input ended. Run setup in a terminal.", file=sys.stderr)
    except KeyboardInterrupt:
        return 130
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Pet Party could not finish ({type(error).__name__}). Check the configuration and run doctor.",
              file=sys.stderr)
    return 1
