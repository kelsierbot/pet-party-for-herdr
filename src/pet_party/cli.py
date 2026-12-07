"""Pet Party terminal commands."""

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import time
import webbrowser

from . import agent_log, limits, pane, ranking, runner, setup_wizard, slots
from .herdr import display_text
from .paths import config_dir, exclusive, read_json, state_dir
from .terminal import read_keys, terminal_mode
from .tabnames import Namer


VERSION = "0.1.0"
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
    slot = commands.add_parser("slot", help="list or start configured model slots")
    sub = slot.add_subparsers(dest="operation", required=True)
    sub.add_parser("list")
    launch = sub.add_parser("run")
    launch.add_argument("slot")
    launch.add_argument("--pane", help="split this pane to the right")
    launch.add_argument("--cwd")
    launch.add_argument("--prompt", help="send your task with the generated rules")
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
                lines = "\n".join(line[:columns] for line in page)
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
    if cmd == "service":
        if args.config_dir:
            os.environ["PET_PARTY_CONFIG_DIR"] = str(args.config_dir)
        if args.state_dir:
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
                monitor(lambda: limits.render(readings()), args.watch, 60)
    elif cmd == "tab-names":
        for _, old, new in Namer(herdr, dry=True).step(0):
            print(f"{display_text(old)} → {display_text(new)}")
    elif cmd == "ranking":
        with exclusive(state_dir() / "setup.lock") as locked:
            if not locked:
                raise RuntimeError("Another setup or ranking operation is running.")
            changed = ranking.run(settings, apply=args.apply)
        print(("Updated" if args.apply else "Proposed") + " slots: " + (", ".join(changed) or "none"))
    elif cmd == "slot":
        if args.operation == "list":
            items = read_json(config_dir() / "slots.json", {}).get("slots", {})
            for name, row in items.items():
                fields = (name, row.get("kind", "unknown"), row.get("model") or "default")
                print("  ".join(display_text(field) for field in fields))
        else:
            print(slots.launch(herdr, settings, args.slot, args.pane, args.cwd, args.prompt))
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
