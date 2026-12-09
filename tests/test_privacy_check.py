import contextlib
import importlib.util
import io
import pathlib
import unittest

SPEC = importlib.util.spec_from_file_location(
    "check_privacy", pathlib.Path(__file__).resolve().parent.parent / "ci" / "check_privacy.py"
)
check_privacy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_privacy)

AUTHOR = b"Star" b"shade"
NOREPLY = AUTHOR.lower() + b"@users.noreply.github.com"


def header_hits(header):
    personal = check_privacy.personal_pattern(None, [])
    identity = check_privacy.APPROVED_GIT_IDENTITY.fullmatch(header)
    approved = (identity.span(1), identity.span(2)) if identity else ()
    with contextlib.redirect_stdout(io.StringIO()):
        return check_privacy.check(header, "test", personal, approved=approved)


class GitIdentity(unittest.TestCase):
    def test_project_identity_is_allowed_for_author_committer_and_tagger(self):
        for role in (b"author", b"committer", b"tagger"):
            with self.subTest(role=role):
                self.assertEqual(header_hits(role + b" " + AUTHOR + b" <" + NOREPLY + b"> 1796789786 -0500"), 0)

    def test_other_email_beside_the_project_name_is_still_a_hit(self):
        owner = b"kelsier" b"bot"
        self.assertGreater(header_hits(b"tagger " + AUTHOR + b" <" + AUTHOR.lower() + b"@example.com> 1 +0000"), 0)
        self.assertGreater(header_hits(b"author " + owner + b" <" + owner + b"@example.com> 1 +0000"), 0)

    def test_tagger_line_with_extra_text_is_still_a_hit(self):
        self.assertGreater(header_hits(b"tagger " + AUTHOR + b" <" + NOREPLY + b"> 1 +0000 " + AUTHOR), 0)


OWNER = b"kelsier" b"bot"
GITHUB_NOREPLY = b"263451917+" + OWNER + b"@users.noreply.github.com"
GITHUB_COMMITTER = b"committer GitHub <noreply@github.com> 1796831443 +0000"


def headers_hits(*lines):
    personal = check_privacy.personal_pattern(None, [])
    hits = 0
    with contextlib.redirect_stdout(io.StringIO()):
        for line, approved in check_privacy.header_approvals(b"\n".join(lines)):
            hits += check_privacy.check(line, "test", personal, approved=approved)
    return hits


class GitHubMergeCommits(unittest.TestCase):
    def author(self, email):
        return b"author " + OWNER + b" <" + email + b"> 1796831443 +0000"

    def test_account_noreply_is_allowed_on_github_test_merges(self):
        self.assertEqual(headers_hits(b"tree 0", self.author(GITHUB_NOREPLY), GITHUB_COMMITTER), 0)

    def test_private_address_on_github_test_merges_is_a_hit(self):
        self.assertGreater(headers_hits(self.author(OWNER + b"@example.com"), GITHUB_COMMITTER), 0)

    def test_account_noreply_without_github_committer_is_a_hit(self):
        other = b"committer " + OWNER + b" <" + GITHUB_NOREPLY + b"> 1796831443 +0000"
        self.assertGreater(headers_hits(self.author(GITHUB_NOREPLY), other), 0)
        self.assertGreater(headers_hits(self.author(GITHUB_NOREPLY)), 0)

    def test_account_noreply_on_a_tag_is_a_hit(self):
        tagger = b"tagger " + OWNER + b" <" + GITHUB_NOREPLY + b"> 1 +0000"
        self.assertGreater(headers_hits(tagger, GITHUB_COMMITTER), 0)


if __name__ == "__main__":
    unittest.main()
