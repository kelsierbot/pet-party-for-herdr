"""A local fake Pi agent for Herdr smoke tests. It has no account or network code."""

import os
import re
import sys
import time

from pet_party.herdr import Herdr


def main():
    os.environ["HERDR_AGENT"] = "pi"
    h = Herdr(allow_untested=True)
    pane = os.environ["HERDR_PANE_ID"]

    def state(value):
        h.mutate_text("pane", "report-agent", pane, "--source", "custom:pet-party-fixture",
                 "--agent", "pi", "--state", value)

    state("idle")
    for line in sys.stdin:
        if not line.strip():
            continue
        state("working")
        time.sleep(0.6)
        challenge = re.search(r"PET PARTY READY [a-f0-9]{12}$", line.strip())
        print(challenge[0] if challenge else "JOB DONE", flush=True)
        state("idle")


if __name__ == "__main__":
    main()
