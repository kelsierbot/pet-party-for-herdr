# Contributing

Pet Party uses Python 3.10 or later and the Herdr TUI CLI. Keep Herdr calls in
`src/pet_party/herdr.py`. Use fictional machine and agent names in fixtures.
Keep personal account data, prompt text, and terminal capture out of commits
and issue attachments.

## Local checks

```sh
python -m pip install -e .
python -m unittest discover -v
pet-party demo --plain
pet-party setup --dry-run --defaults --service none
```

To exercise real Herdr locally, use its tested release and a disposable home.
Build the plugin interpreter with `python plugin_entry.py build`. Then run
`python -m tests.smoke.compatibility --herdr /path/to/herdr`. The test owns its
server, session, plugin registry, and fake agent. It uses no plan quota.

Check tool update changes with `pet-party tool-updates run --dry-run`. It stops
no process and runs no update. Use fake executables in a temporary folder for
tests, as `tests/test_tool_updates.py` does.

Test changes to the wizard on the applicable OS. Inspect service definitions
with a dry run. Use a disposable user account for native service registration.
Keep screenshots fictional and clear metadata before committing them.

## Release review

Update the package, CLI and plugin versions together. Add user-facing changes
to the changelog. Run the Tests and Herdr compatibility workflows on the
release commit. Check the reports for each platform. Review the diff and Git
history for private data before tagging a release.

The Release workflow starts when a maintainer pushes a version tag. It checks
both workflow results before it builds any release archive. Review the
installer-check results after publication.
