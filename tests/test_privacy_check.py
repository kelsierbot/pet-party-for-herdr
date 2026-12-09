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


if __name__ == "__main__":
    unittest.main()
