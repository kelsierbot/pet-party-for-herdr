"""Build the plugin interpreter or run a manifest entrypoint."""

from pathlib import Path
import sys
import venv


ROOT = Path(__file__).resolve().parent

if sys.argv[1:] == ["build"]:
    if sys.version_info < (3, 10):
        raise SystemExit("Pet Party needs Python 3.10 or newer.")
    venv.EnvBuilder(with_pip=False).create(ROOT / ".venv")
else:
    sys.path.insert(0, str(ROOT / "src"))
    from pet_party.cli import main
    raise SystemExit(main())
