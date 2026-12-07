"""Check tracked paths and Git history for common accidental disclosures."""

import re
import subprocess


SENSITIVE = re.compile(
    rb"\b(?:gh[pousr]_[a-zA-Z0-9]{20,}|github_pat_[a-zA-Z0-9_]{20,}|"
    rb"sk-(?:proj-|ant-)?[a-zA-Z0-9_-]{20,}|AKIA[A-Z0-9]{16}|"
    rb"eyJ[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+)\b|"
    rb"-----BEGIN " rb"(?:RSA |OPENSSH |EC )?PRIVATE KEY-----"
)
FORBIDDEN_NAMES = {b"audit-report.md", b"auth.json", b".env"}


def git(*args):
    return subprocess.check_output(["git", *args])


def main():
    matches = 0
    for line in git("rev-list", "--objects", "--all").splitlines():
        object_id, _, path = line.partition(b" ")
        if path.lower().split(b"/")[-1] in FORBIDDEN_NAMES:
            print(f"Private file name in object {object_id[:12].decode()}")
            matches += 1
        if git("cat-file", "-t", object_id).strip() == b"blob":
            if SENSITIVE.search(git("cat-file", "blob", object_id)):
                print(f"Credential pattern in object {object_id[:12].decode()}")
                matches += 1
    return bool(matches)


if __name__ == "__main__":
    raise SystemExit(main())
