"""The Herdr CLI boundary. Commands use the CLI's normal JSON envelope."""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from threading import Thread

from .paths import read_json

VERSION_RANGE = read_json(Path(__file__).with_name("compatibility.json"))
MAX_OUTPUT = 4 * 1024 * 1024
VERSION = re.compile(r"herdr (\d+\.\d+\.\d+)([-+][\w.-]+)?")
SAFE_CODE = re.compile(r"[a-z][a-z_]{0,45}")


class HerdrError(RuntimeError):
    pass


CREDENTIAL = re.compile(
    r"(?i)\b(?:sk-[a-z0-9_-]{12,}|gh[pousr]_[a-z0-9]{12,}|"
    r"tk_[a-z0-9]{15,}|github_pat_[a-z0-9_]{12,}|eyJ[a-z0-9_-]+\.[a-z0-9_-]+\.[a-z0-9_-]+|(?:bearer|basic) +[a-z0-9_+/.=-]{12,})"
)


def display_text(value, maximum=80):
    """Strip control characters and bound text before it reaches a terminal."""
    text = "".join(ch for ch in str(value) if ch.isprintable())
    return CREDENTIAL.sub("[redacted]", text)[:maximum]


def version_tuple(value):
    return tuple(map(int, value.split(".")))


class Herdr:
    def __init__(self, binary=None, env=None, allow_untested=False):
        self.env = dict(os.environ if env is None else env)
        self.env["HERDR_DISABLE_SOUND"] = "1"
        if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
            library_path = self.env.pop("LD_LIBRARY_PATH_ORIG", None)
            self.env.pop("LD_LIBRARY_PATH", None)
            if library_path:
                self.env["LD_LIBRARY_PATH"] = library_path
        self.binary = binary or self.env.get("HERDR_BIN_PATH") or shutil.which(
            "herdr", path=self.env.get("PATH", os.defpath))
        self.allow_untested = allow_untested
        self._version = None
        self._server_checked_until = 0.0

    def text(self, *args, machine=None, timeout=8):
        if not self.binary:
            raise HerdrError("Herdr TUI is missing. Set HERDR_BIN_PATH or add herdr to PATH.")
        argv = [self.binary, *(["--machine", machine] if machine else []), *args]
        operation = " ".join(args[:2]) if args and args[0] in {
            "agent", "api", "machine", "pane", "plugin", "tab", "workspace", "status"
        } and len(args) > 1 else args[0]
        buffers = [bytearray(), bytearray()]
        exceeded = []
        try:
            with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, env=self.env, bufsize=0) as child:
                def drain(pipe, data):
                    try:
                        while chunk := os.read(pipe.fileno(), 65536):
                            if len(data) + len(chunk) > MAX_OUTPUT:
                                exceeded.append(True)
                                child.kill()
                                return
                            data.extend(chunk)
                    except (OSError, ValueError):
                        return

                readers = [Thread(target=drain, args=(pipe, data), daemon=True)
                           for pipe, data in zip((child.stdout, child.stderr), buffers)]
                for reader in readers:
                    reader.start()
                try:
                    code = child.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                    raise HerdrError(f"Herdr {operation} timed out.") from None
                for reader in readers:
                    reader.join(timeout=1)
                if exceeded or any(reader.is_alive() for reader in readers):
                    raise HerdrError(f"Herdr {operation} exceeded the output boundary.")
        except OSError:
            raise HerdrError(f"Could not run Herdr {operation}.") from None
        if code:
            error_code = None
            for data in buffers:
                try:
                    error = json.loads(data).get("error", {})
                    candidate = error.get("code")
                    if isinstance(candidate, str) and SAFE_CODE.fullmatch(candidate):
                        error_code = candidate
                        break
                except (ValueError, AttributeError):
                    continue
            detail = f" ({error_code})" if error_code else f" (exit {code})"
            raise HerdrError(f"Herdr {operation} failed{detail}.")
        return buffers[0].decode("utf-8", errors="replace")

    def json(self, *args, **kwargs):
        try:
            result = json.loads(self.text(*args, **kwargs))
        except ValueError:
            raise HerdrError("Herdr returned invalid JSON.") from None
        if isinstance(result, dict) and "error" in result:
            raise HerdrError("Herdr returned an API error.")
        return result.get("result", result) if isinstance(result, dict) else result

    def version(self, refresh=False):
        if refresh or self._version is None:
            match = VERSION.fullmatch(self.text("--version").strip())
            if not match:
                raise HerdrError("The selected executable did not identify itself as Herdr TUI.")
            self._version = match[1], match[2]
        return self._version

    def check_mutation(self, refresh=False):
        version, suffix = self.version(refresh)
        self._check_range(version, suffix, "CLI")
        if refresh:
            self._server_checked_until = 0

    def _check_range(self, version, suffix, component):
        bounds = VERSION_RANGE["minimum"], VERSION_RANGE["maximum_tested"]
        if not self.allow_untested and (suffix or not (
                version_tuple(bounds[0]) <= version_tuple(version) <= version_tuple(bounds[1]))):
            raise HerdrError(f"Herdr {component} {version}{suffix or ''} is outside the tested range "
                             f"({bounds[0]} to {bounds[1]}). Use --allow-untested-herdr to proceed.")

    def _check_api_for(self, args, machine):
        self.check_mutation()
        if machine or args[0] == "machine" or (args[0] == "plugin" and args[1] in {
                "link", "unlink", "install", "uninstall", "enable", "disable"}):
            return
        self.check_server()

    def check_server(self):
        if time.monotonic() < self._server_checked_until:
            return
        status = self.json("status", "server", "--json")
        if not status.get("running") or status.get("compatible") is False:
            raise HerdrError("The Herdr TUI server is unavailable or incompatible.")
        match = VERSION.fullmatch("herdr " + str(status.get("version")))
        if not match:
            raise HerdrError("The Herdr TUI server did not report a recognized version.")
        self._check_range(match[1], match[2], "server")
        self._server_checked_until = time.monotonic() + 30

    def mutate(self, *args, **kwargs):
        self._check_api_for(args, kwargs.get("machine"))
        return self.json(*args, **kwargs)

    def mutate_text(self, *args, **kwargs):
        self._check_api_for(args, kwargs.get("machine"))
        return self.text(*args, **kwargs)

    def schema_methods(self):
        schema = self.json("api", "schema", "--json")
        try:
            variants = schema["schemas"]["request"]["oneOf"]
            return {variant["properties"]["method"]["const"] for variant in variants}
        except (KeyError, TypeError):
            raise HerdrError("Herdr did not return its TUI API schema.") from None

    def machines(self):
        result = self.json("machine", "list", "--json")
        if not isinstance(result, list):
            raise HerdrError("Herdr returned an unexpected machine list.")
        return result

    def open_display(self, plugin_id, entrypoint, workspace=None):
        args = ["plugin", "pane", "open", "--plugin", plugin_id, "--entrypoint",
                entrypoint, "--placement", "tab", "--no-focus"]
        if workspace:
            args += ["--workspace", workspace]
        return self.mutate(*args)["plugin_pane"]["pane"]

    def agents(self, machine=None):
        return self.json("agent", "list", machine=machine)["agents"]

    def pane_read(self, pane, lines=100):
        return self.text("pane", "read", pane, "--source", "recent-unwrapped", "--lines", str(lines))

    def owns(self, pane_id, terminal_id):
        if not terminal_id:
            return False
        result = self.json("pane", "get", pane_id)
        return result["pane"].get("terminal_id") == terminal_id

    def new_tab(self, label, cwd=None, workspace=None):
        args = ["tab", "create", "--label", label, "--no-focus"]
        if cwd is not None:
            args += ["--cwd", str(cwd)]
        if workspace:
            args += ["--workspace", workspace]
        return self.mutate(*args)["root_pane"]

    def start_agent(self, name, kind, pane, args=()):
        return self.mutate("agent", "start", name, "--kind", kind, "--pane", pane,
                           "--", *args, timeout=38)

    def close_owned(self, pane_id, terminal_id):
        if not self.owns(pane_id, terminal_id):
            return False
        self.mutate("pane", "close", pane_id)
        return True

    def start_test_server(self):
        """Start a smoke-test server only with an explicit isolated config and endpoint."""
        if not self.env.get("HERDR_CONFIG_PATH") or not self.env.get("HERDR_SOCKET_PATH"):
            raise HerdrError("The smoke server requires an isolated config and endpoint.")
        return subprocess.Popen([self.binary, "server"], env=self.env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
