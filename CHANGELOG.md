# Changelog

## Unreleased

- Release: bump the Homebrew formula from the release workflow. A release made by the workflow token does not start other release workflows, so the tap stayed at 0.1.0.
- Release: the Windows installer check stops programs left in its scratch folder and retries the delete, so a locked `herdr.exe` no longer fails it after the checks pass.

## 0.1.1 · Pet Party for Herdr

- Attach the standalone archives and installers that 0.1.0 did not publish.
- Fix the Herdr compatibility checks on Windows and WSL.

## 0.1.0 · Pet Party for Herdr

- Show animated pixel pets for local agents and selected saved machines.
- Read recent agent activity and let tab labels follow agent state.
- Configure model slots, backups, and task rules with a terminal wizard.
- Watch tracked agent panes for explicit completion and input requests.
- Reconnect saved machines that the machine watcher disabled.
- Set up user services on Linux, macOS, Windows, or a system with cron.
- Opt in to experimental plan limits and weekly model ranking.
