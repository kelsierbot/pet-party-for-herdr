"""Check the working tree and local Git history for accidental disclosures."""

import argparse
import pathlib
import re
import subprocess

SENSITIVE = re.compile(
    rb"\b(?:gh[pousr]_[a-zA-Z0-9]{20,}|github_pat_[a-zA-Z0-9_]{20,}|"
    rb"sk-(?:proj-|ant-)?[a-zA-Z0-9_-]{20,}|AKIA[A-Z0-9]{16}|"
    rb"ASIA[A-Z0-9]{16}|AIza[\w-]{35}|xox[baprs]-[\w-]{10,}|"
    rb"glpat-[\w-]{20,}|npm_[a-zA-Z0-9]{36}|pypi-[\w-]{30,}|"
    rb"sk_(?:test|live)_[a-zA-Z0-9]{16,}|"
    rb"eyJ[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+)\b|"
    rb"-----BEGIN " rb"(?:RSA |OPENSSH |EC |DSA |ENCRYPTED )?PRIVATE KEY-----|"
    rb"https?://[^\s/@:]+:[^\s/@]+@"
)
FORBIDDEN_NAMES = {b"audit-report.md", b"auth.json", b".env"}
AUDIT_REPORT = b"AUDIT-REPORT.md"

# Keep the spellings split so this checker can scan its own source.
AUTHOR = b"Star" b"shade"
OWNER = b"kelsier" b"bot"
REPO_SLUG = rb"(" + OWNER + rb")/pet-party-for-herdr"
REPO_END = rb"(?=\.git(?:@|[\s\"'\x60]|$)|[/?#\s)\"'\x60]|$)"
APPROVED_USES = {
    OWNER: (
        re.compile(rb"https://github\.com/" + REPO_SLUG + REPO_END),
        re.compile(rb"(?m)^herdr plugin install " + REPO_SLUG + rb"$"),
        re.compile(rb"(?m)^brew install (" + OWNER + rb")/tap/pet-party$"),
        re.compile(rb"(?m)^\s+repository:\s+(" + OWNER + rb")/homebrew-tap$"),
        re.compile(rb"https://img\.shields\.io/github/v/release/" + REPO_SLUG + rb"(?=\))"),
    ),
    AUTHOR: (
        re.compile(rb"\bMade by (" + AUTHOR + rb")\."),
        re.compile(rb"\bCopyright (?:\xc2\xa9|\(c\)) \d{4} (" + AUTHOR + rb")(?=\.|\r?$)", re.M),
        re.compile(rb'(?m)^authors = \[\{name = "(' + AUTHOR + rb')"\}\]$'),
        re.compile(rb'(?m)^\s+git config user\.name "(' + AUTHOR + rb')"$'),
        re.compile(rb'(?m)^\s+git config user\.email "(' + AUTHOR.lower() + rb')@users\.noreply\.github\.com"$'),
    ),
}
APPROVED_GIT_IDENTITY = re.compile(
    rb"(?:author|committer|tagger) (" + AUTHOR + rb") <(" + AUTHOR.lower()
    + rb")@users\.noreply\.github\.com> \d+ [+-]\d{4}"
)

# GitHub writes the account noreply address into the test merge commits it makes
# for pull requests (refs/pull/N/merge). Allow it only there.
OWNER_ID = b"263451917"
GITHUB_MERGE_AUTHOR = re.compile(
    rb"author (" + OWNER + rb") <" + OWNER_ID + rb"\+(" + OWNER
    + rb")@users\.noreply\.github\.com> \d+ [+-]\d{4}"
)
GITHUB_COMMITTER = re.compile(rb"committer GitHub <noreply@github\.com> \d+ [+-]\d{4}")


def header_approvals(headers):
    """Return the approved spans for each header line of a commit or tag."""
    lines = headers.splitlines()
    by_github = any(GITHUB_COMMITTER.fullmatch(line) for line in lines)
    approvals = []
    for line in lines:
        identity = APPROVED_GIT_IDENTITY.fullmatch(line)
        if not identity and by_github:
            identity = GITHUB_MERGE_AUTHOR.fullmatch(line)
        approvals.append((line, (identity.span(1), identity.span(2)) if identity else ()))
    return approvals


def git(*args):
    return subprocess.check_output(["git", *args])


def personal_pattern(audit_report, extra_terms):
    terms = {AUTHOR.lower(), OWNER, *(term.encode().lower() for term in extra_terms)}
    if audit_report:
        audit = audit_report.read_bytes().lower()
        terms.update(re.findall(rb"(?m)^### owner identifier \xe2\x80\x94 (.+)$", audit))
        terms.update(re.findall(rb"(?m)^### ip address \xe2\x80\x94 ([\d.:]+)$", audit))
    terms.discard(b"")
    alternatives = b"|".join(map(re.escape, sorted(terms, key=lambda term: (-len(term), term))))
    return re.compile(rb"(?<![a-z0-9])(?:" + alternatives + rb")(?![a-z0-9])", re.I)


def check(data, label, personal, *, path=False, approved=()):
    hits = 0
    if path and data.lower().split(b"/")[-1] in FORBIDDEN_NAMES:
        print(f"{label}: private file name")
        hits += 1
    for pattern, reason in ((SENSITIVE, "credential pattern"), (personal, "personal term")):
        for match in pattern.finditer(data):
            if pattern is personal and match.span() in approved:
                continue
            line = data.count(b"\n", 0, match.start()) + 1
            print(f"{label}, line {line}: {reason}")
            hits += 1
    return hits


def check_content(data, label, personal):
    approved = {
        match.span(1)
        for patterns in APPROVED_USES.values()
        for pattern in patterns
        for match in pattern.finditer(data)
    }
    return check(data, label, personal, approved=approved)


def check_worktree(personal):
    audit_name = AUDIT_REPORT.decode()
    ignored = subprocess.run(["git", "check-ignore", "-q", "--", audit_name]).returncode
    if ignored or git("ls-files", "--", audit_name):
        print("The local audit report must be ignored and untracked")
        return 1
    matches = 0
    paths = dict.fromkeys(git("ls-files", "-z", "--cached", "--others").split(b"\0"))
    for number, raw_path in enumerate(paths, 1):
        if not raw_path or raw_path == AUDIT_REPORT:
            continue
        label = f"Working tree path #{number}"
        path_hits = check(raw_path, label, personal, path=True)
        matches += path_hits
        path = pathlib.Path(raw_path.decode(errors="surrogateescape"))
        if not path_hits:
            label = str(path)
        if path.is_symlink():
            matches += check(str(path.readlink()).encode(errors="surrogateescape"), label, personal)
        elif path.is_file():
            matches += check_content(path.read_bytes(), label, personal)
    return matches


def check_history(personal):
    matches = 0
    objects = git("cat-file", "--batch-all-objects", "--batch-check=%(objectname) %(objecttype)")
    for line in objects.splitlines():
        object_id, kind = line.decode().split()
        label = f"{kind} {object_id[:12]}"
        if kind == "tree":
            for entry in git("ls-tree", "-z", object_id).split(b"\0"):
                if entry:
                    matches += check(entry.partition(b"\t")[2], label, personal, path=True)
        elif kind == "blob":
            matches += check_content(git("cat-file", kind, object_id), label, personal)
        else:
            headers, _, message = git("cat-file", kind, object_id).partition(b"\n\n")
            for header, approved in header_approvals(headers):
                matches += check(header, label, personal, approved=approved)
            matches += check(message, label, personal)
    return matches


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-report", type=pathlib.Path, help="read private terms from the local audit")
    parser.add_argument("--term", action="append", default=[], help="add a private term to the check")
    args = parser.parse_args()
    personal = personal_pattern(args.audit_report, args.term)
    matches = check_worktree(personal) + check_history(personal)
    print(f"Scrub hits: {matches}")
    return bool(matches)


if __name__ == "__main__":
    raise SystemExit(main())
