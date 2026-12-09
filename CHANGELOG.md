# Changelog

## Unreleased

- Daily tool updates (opt-in): the setup wizard asks if Pet Party keeps your AI command-line tools up to date each day. The job finds Claude Code, Codex, Antigravity CLI, and OpenCode, and runs only the official update command for each install method. Tools that update themselves are left alone.
- A tool with a working agent in Herdr is skipped. Idle sessions of a tool get TERM before its update, never KILL. Herdr is never updated. The log records old and new versions.
- New commands: `pet-party tool-updates status`, `run`, `run --dry-run`, and `off`. Schedules: systemd user timer, LaunchAgent, or cron. Not available on Windows.
- One agent in each tab: `pet-party slot run` makes a new tab and starts the agent in that tab's shell pane. The tab closes with the agent's pane. The current tab does not change.
- Colour-matched tabs (off by default): with `"tab_colours": true`, live tab names and new slot tabs start with a colour marker in the body colour of the agent's pet (🟠 Claude Code, 🟢 Codex, 🔵 Antigravity, 🟣 OpenCode). Herdr has no colour setting for one tab, so the marker is a colour emoji.
- The old split layout is an option: `pet-party slot run <slot> --pane <pane-id>`, the tab question in `pet-party setup`, or `"agent_layout": "split"`.

## 0.2.0 · Pet Party for Herdr

- Limit-aware routing (experimental): when a slot's plan limit is full, Pet Party uses the next backup and records the skipped slot as `preferred` with the reason and reset time. Any slot counts, first or backup, and any limit window.
- One-shot re-runs at each reset time + 5 minutes bring the preferred model back the same day: systemd user timers on Linux, LaunchAgents on macOS, self-deleting Task Scheduler tasks on Windows, and a service check for cron or manual mode.
- `pet-party slot list`, `pet-party route`, and the plan limits view show the preferred model dimmed and struck through, with "limit full, back <time>" and "in use now: <model>". `pet-party slot run` follows the route; `--exact` starts the named slot anyway.
- Plan limit readers keep reset times from Codex, Claude Code status-line JSON, and OpenCode when the provider sends them.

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
