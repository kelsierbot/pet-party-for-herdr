> [!IMPORTANT]
> **TERMINAL ONLY.** This is an unofficial add-on for **Herdr TUI**, the `herdr` terminal program from `herdrdev/herdr`. It does **not** work with the Herdr desktop app, Herdr phone apps, `herdr-app`, or `herdr-core`. Those products have separate agents and sessions. No desktop, phone, or web interface is included.

# Pet Party for Herdr

![Pet Party for Herdr. Three pixel pets show working, done, and needs input.](assets/readme/banner.svg)

[![Tests](https://github.com/kelsierbot/pet-party-for-herdr/actions/workflows/ci.yml/badge.svg)](https://github.com/kelsierbot/pet-party-for-herdr/actions/workflows/ci.yml)
[![Herdr compatibility](https://github.com/kelsierbot/pet-party-for-herdr/actions/workflows/compatibility.yml/badge.svg)](https://github.com/kelsierbot/pet-party-for-herdr/actions/workflows/compatibility.yml)
[![Release](https://img.shields.io/github/v/release/kelsierbot/pet-party-for-herdr)](https://github.com/kelsierbot/pet-party-for-herdr/releases)
[![License MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
![Linux, macOS, Windows, and WSL](https://img.shields.io/badge/OS-Linux%20%7C%20macOS%20%7C%20Windows%20%7C%20WSL-475985)

Made by Starshade. An unofficial add-on for Herdr TUI. Herdr is a separate
project by its contributors.

<a href="https://ko-fi.com/F2F21E0DK0"><img alt="Support Pet Party on Ko-fi" src="https://storage.ko-fi.com/cdn/kofi6.png" height="36"></a>

## Why Pet Party

When agents share a terminal workspace, their states can be hard to see.
Pet Party gives each agent a pixel pet and keeps a short activity log. Live tab
names show which agents are working, idle, done, or waiting for input. An
optional marker gives each tab label the colour of its agent's pet.

The setup wizard lets you choose features and save model slots for recurring
tasks. Use a slot to open an agent in its own tab: one agent in each tab. Add a
prompt to pass the saved task rules to the agent. Reserve a scarce model for selected tasks and
add backups from the plans you already use.

## Views and automation

| Feature | What it does |
| --- | --- |
| Pets | Animates local agents and agents on saved machines that you select. |
| Agent log | Keeps recent start, state, and stop observations. |
| Live tab names | Updates labels with agent names and state icons, and an optional colour marker. Keeps manual labels until their agent set changes. |
| Model slots and rules | Stores a preferred model and backups for each task. Starts each slot agent in its own tab. |
| Agent watcher | Closes a tracked agent's pane, and with it the agent's tab, after the agent reports completion. Leaves input requests open. |
| Machine watch | Checks selected saved SSH machines each minute. Disables after three failed checks and re-enables machines that it disabled. |
| Daily tool updates · opt-in | Runs the official update command of each AI command-line tool once a day. Skips a tool with a working agent. Never updates Herdr. Off until you say yes in setup. Linux, macOS, and WSL. |
| Plan limits · experimental | Shows usage meters from selected providers when data is available. Off by default. |
| Limit-aware routing · experimental | Skips a slot whose plan limit is full and uses the next backup. Keeps the preferred model on record, dimmed, with "limit full, back 14:05" and "in use now". Plans a one-shot re-run at each reset time + 5 minutes, so the preferred model comes back the same day. Needs model slots and plan limits. |
| Weekly ranking · experimental | Compares selected coding models with a public benchmark. Suggests a slot order by default. Off until enabled. |

### Screenshots

All captures show real Pet Party output inside Herdr TUI 0.9.5 with fictional saved SSH machines (`studio-tower`, `render-mac`, `lab-pi`, and `travel-laptop`), workspaces, agents, and usage figures.

#### Pets (Kitty graphics)

Live pets for ten fictional agents across local and remote hosts and all five states (`working`, `needs you`, `done`, `idle`, and `error`), with Herdr's saved machines sidebar on the left, live tab names at the top, and the species legend below.

![Pet Party pets view in Kitty graphics mode inside Herdr TUI with the saved machines sidebar showing ten fictional agents across four online machines and five states.](assets/readme/pets-kitty.png)

#### Pets (half-block ANSI)

The same multi-machine workspace rendered with `pet-party pets --half` for terminals without Kitty graphics, including SSH sessions and Windows Terminal.

![Pet Party pets view in half-block ANSI mode inside Herdr TUI with the saved machines sidebar showing the same ten fictional agents.](assets/readme/pets-halfblock.png)

#### Agent log, live tab names, and slots

Recent agent activity across local and remote hosts alongside live tab label transitions, `pet-party doctor`, configured model slots, and Herdr's machines sidebar.

![Pet Party agent log, live tab name dry run, doctor check, and model slot list in a split Herdr tab with saved machines in the left sidebar.](assets/readme/agent-log-live-tabs.png)

#### Machine watch

Automatic SSH health tracking across saved hosts: `studio-tower`, `render-mac`, and `lab-pi` stay online with live remote pets while offline `travel-laptop` is disabled in Herdr's left sidebar and recorded with `"disabled_by_us": true` so it re-enables automatically when reachable again.

![Herdr TUI left sidebar with three online machines and one offline machine disabled by Pet Party machine watch, alongside herdr machine list, herdr machine status, machines.json state, and remote pets.](assets/readme/machine-watch.png)

#### Setup wizard

A dry-run review inside Herdr TUI showing preflight checks, detected CLIs, saved machines from the left sidebar, feature options, and planned paths before any changes apply.

![Pet Party setup wizard dry-run output inside Herdr TUI showing detected CLIs, saved machines, features, and planned paths.](assets/readme/setup-wizard.png)

#### Limit-aware routing (experimental)

`pet-party limits --demo` in a terminal: the Claude Code 5-hour window is full, so the `plan` job keeps `big-model` as the preferred model (dimmed and struck through) and uses its backup until the reset.

![Pet Party plan limits demo with a ROUTE section. The preferred model is dimmed and struck through, with limit full, back time, and the model in use now.](assets/readme/limit-routing.png)

#### Plan limits (experimental)

Opt-in usage meters across four fictional providers, JSON collector output, configured slots, and a compact split pets pane alongside Herdr's machines sidebar.

![Pet Party experimental plan limits meters, JSON output, model slots, and compact pets pane in Herdr TUI with saved machines in the left sidebar.](assets/readme/plan-limits.png)

## Requirements

<!-- compatibility-range --> Tested Herdr range: **0.9.5–0.9.5**.

Install **Herdr TUI** first and start its server. Then install Pet Party. The
plugin and source routes need Python 3.10 or later. Standalone archives include
a Python runtime. The machine watcher and optional remote limit source need an
OpenSSH client and already configured non-interactive access.

| Platform | Standalone build | Service | Graphics target |
| --- | --- | --- | --- |
| Linux | x64 and ARM64 | systemd user or cron | Half-block. Kitty when detected. |
| macOS | Intel and Apple silicon | LaunchAgent | Half-block. Kitty when detected. |
| Windows | x64, including x64 emulation on ARM64 | Task Scheduler | Half-block. |
| WSL | Linux x64 or ARM64 inside WSL | systemd user or cron | Half-block. Kitty when detected. |

The compatibility workflow covers the platform targets. Terminal rendering can
vary with the font and outer terminal. For an on-screen check, use Ghostty,
Kitty, WezTerm, Alacritty, foot, or Windows Terminal. Android and Termux are outside
the supported range. [Herdr TUI installation](https://herdr.dev/tui/docs/install/)

## Install

### Herdr plugin

Run this command from a terminal with the Herdr TUI CLI installed.

```sh
herdr plugin install kelsierbot/pet-party-for-herdr
```

Open **Pet Party Setup** from the Herdr plugin pane menu. On Linux and macOS the
plugin build uses `python3`. On Windows it uses the `py -3` launcher. Windows
plugin support is in preview. Use the standalone installation if the plugin
cannot open a pane. [Herdr plugin documentation](https://herdr.dev/tui/docs/plugins/)

### Homebrew (macOS and Linux)

```sh
brew install kelsierbot/tap/pet-party
pet-party setup
```

### Linux and macOS

Download the installer from Releases. Keep its matching checksum if you want to
verify the installer file before execution.

```sh
curl -fL -o pet-party-installer.sh https://github.com/kelsierbot/pet-party-for-herdr/releases/latest/download/pet-party-installer.sh
sh pet-party-installer.sh
pet-party setup
```

Add `~/.local/bin` to your shell's PATH if necessary. Use
`sh pet-party-installer.sh v0.2.0` to pin this version. macOS archives lack a Developer ID signature. Your local security policy can
affect the first launch.

### Windows

Run these commands in PowerShell. The installer adds the program directory to
your user PATH. Open a new terminal before you run setup.

```powershell
$uri = 'https://github.com/kelsierbot/pet-party-for-herdr/releases/latest/download/pet-party-installer.ps1'
Invoke-WebRequest $uri -OutFile .\pet-party-installer.ps1
.\pet-party-installer.ps1
```

```powershell
pet-party setup
```

Use the same x64 installer under Windows ARM64 emulation. Builds are unsigned.
Your device's execution policy may require you to verify and allow the
downloaded files. To upgrade a running standalone build on Windows, remove the
Pet Party service first and run setup again after the upgrade.

### WSL

Use the Linux commands **inside WSL**. Install and start **Herdr TUI inside the
same distribution**. Choose cron in setup if the systemd user manager is
unavailable. Start cron through your distribution's normal service tools.

### Python package from source

```sh
pipx install 'git+https://github.com/kelsierbot/pet-party-for-herdr.git@v0.2.0'
pet-party setup
```

A local checkout also supports `python -m pip install .`. You can use
`python -m pet_party` if the console entry point is outside your PATH.

## Set up your workspace

1. Start Herdr TUI and sign in to the agent CLIs you want to use.
2. Run `pet-party setup --dry-run` or preview the plan from a terminal.
3. Select your plans, model IDs, scarce model, saved machines, and features.
4. Answer the daily tool updates question. The default is no.
5. Review the configuration paths and service manager. Confirm to apply them.
6. Approve the optional one-agent smoke test if you want to spend plan quota.

The wizard merges generated entries into `slots.json` and keeps your custom
entries. It backs up changed configuration files in its own `backup` directory.
It writes default agent rules when you do not have a rules file. It leaves
provider sign-in, permission settings, and workspace trust to each provider.
For an offline preview of the setup review, run
`pet-party setup --dry-run --defaults --service none`.

The **none** service option leaves background work for a manual
`pet-party service` session. Cron runs a single pass per minute. A systemd,
LaunchAgent, or Task Scheduler service runs continuously in the background.
Plugin setup can keep your selected display tabs open. With the standalone or
Python route, open the views in Herdr panes with the commands below.

| File or directory | Linux and macOS | Windows |
| --- | --- | --- |
| Settings, slots, rules, backups | `${XDG_CONFIG_HOME:-~/.config}/pet-party` | `%APPDATA%\pet-party` |
| Runtime, logs, ownership records | `${XDG_STATE_HOME:-~/.local/state}/pet-party` | `%LOCALAPPDATA%\pet-party` |

Run `pet-party uninstall --dry-run` to preview service removal. Run
`pet-party uninstall` from the same user account to remove Pet Party's
service and owned settings. Review or delete the remaining backups and reports
when you no longer need them. If you installed the Herdr plugin, unregister it
after uninstalling the service with `herdr plugin uninstall pet-party.herdr`.

## Daily use

```sh
pet-party pets
pet-party agent-log --watch
pet-party slot list
pet-party slot run code --prompt "Run the unit tests and report the result."
```

Use the arrow keys or **h j k l** to move between pets. Press **Enter** to focus
an agent. **PgUp** and **PgDn** scroll. **?** opens help and **q** closes the
view. Use `pet-party pets --half` if a terminal has trouble with Kitty graphics.
Run `pet-party demo` for an overview with sample data and no Herdr server.

Slots include `code`, `plan`, `web`, `small`, `ops`, and `ask`, plus any
available backup slots such as `code-b1`. `--prompt` sends the task and the
rules to the new agent. Agents tracked by the watcher finish with a line that
contains only `JOB DONE`. A line that starts with `NEEDS OWNER:` leaves the pane
open. Agent state must also be idle or done before a completion marker can
close a pane.

#### One agent in each tab

`pet-party slot run` makes a new tab and starts the agent in that tab's shell
pane. The tab has no spare shell. Your current tab does not change. When the
watcher closes the agent's pane, Herdr closes the tab.

Colour markers are off by default. Set `"tab_colours": true` in
`settings.json` and restart the service. Each tab label then starts with a
marker in the body colour of the agent's pet, so a tab, its pet, and its agent
log line match:

| Marker | Pet colour | Agent kind |
| --- | --- | --- |
| 🟠 | Coral | Claude Code |
| 🟢 | Green | Codex / ChatGPT |
| 🔵 | Blue | Antigravity / Gemini |
| 🟣 | Violet | OpenCode |

Herdr 0.9 has no colour setting for one tab. Its theme colours apply to all
tabs, and it shows colour escape codes in a label as text. A colour emoji is
the mark that a label can carry. Your terminal's emoji font sets the exact hue.
A tab that holds agents of two colours gets both markers.

- To split a pane as before, run `pet-party slot run code --pane <pane-id>`.
  The agent opens to the right of that pane.
- To make the split the default, answer no to the tab question in
  `pet-party setup`, or set `"agent_layout": "split"` in `settings.json`.

### Daily tool updates

This part is opt-in. The wizard asks one question: "Keep your AI command-line
tools up to date each day". The default is no. If you say yes, it asks for a
time (default `04:30`, local time).

The job looks for Claude Code, Codex, Antigravity CLI, and OpenCode on your
PATH. For each tool it finds the install method and runs only the official
update command.

| Install method | Update command | Notes |
| --- | --- | --- |
| Global npm package | `npm install --global <package>@latest` | Uses the npm of the same prefix. Skips a prefix that needs administrator rights. |
| Homebrew formula or cask | `brew upgrade --formula <name>` or `brew upgrade --cask <name>` | Previews the upgrade first. Skips when Homebrew plans to change other packages or build from source. |
| Claude Code native installer | None. It updates itself. | If you turned its updater off, the job runs `claude update`. |
| Antigravity CLI | None. It updates itself. | |
| OpenCode install script | `opencode upgrade` | Left alone when `autoupdate` is `true` in your OpenCode config. |
| Any other method | None | The log tells you to update that tool by hand. |

Safety rules:

- The job never updates Herdr and never stops a Herdr process.
- An update that replaces program files needs the tool's sessions closed. The
  job asks Herdr for the tool's local agents. If one of them is not idle or
  done, the tool is skipped until the next day.
- If no agent of the tool works, the job sends TERM to that tool's idle
  processes and waits 10 seconds. It never sends KILL. If a process stays, the
  tool is skipped. Closed sessions are not started again.
- If Herdr does not answer, the tool is skipped while one of its processes
  runs.
- A tool that is already up to date keeps its sessions.
- Each run adds lines such as `Codex: 1.4.0 -> 1.5.0 (npm, exit 0)` to
  `tool-updates.log` in the state directory.

```sh
pet-party tool-updates status          # schedule, tools found, update commands
pet-party tool-updates run --dry-run   # print the plan; change nothing
pet-party tool-updates run             # update now
pet-party tool-updates off             # remove the daily schedule
```

| Service manager | Daily schedule |
| --- | --- |
| systemd | User timer `pet-party-tool-updates.timer` with `Persistent=true`, so a missed run starts later |
| LaunchAgent | `dev.pet-party.service.tool-updates` with one calendar time; a sleeping Mac runs it on wake |
| cron | A second marked cron block with one daily line |
| none | No schedule. Run `pet-party tool-updates run` yourself |
| Task Scheduler (Windows) | Not available. Windows has no TERM signal to close idle sessions safely. Use WSL for this part. |

To turn the part on or change its time, run `pet-party setup` again.
`pet-party uninstall` also removes the schedule. A dry run makes no network
request. A real run contacts the npm registry or Homebrew.

### Experimental features

- To show usage, enable plan limits and run `pet-party limits --watch`. Codex
  uses recent local usage records. Claude Code needs status-line JSON sent to
  `pet-party limits --capture-claude`. Add that command to your own status-line
  pipeline if you want this meter. Antigravity and OpenCode use their usage CLI
  commands, which may contact the provider. A remote collector needs the same
  setup and `pet-party` on its SSH command path.
- Limit-aware routing works when you enable both model slots and plan limits.
  `pet-party route` reads the meters and walks each job's slots in order
  (`code`, then `code-b1`, `code-b2`...). The first slot whose plan has room is
  "in use now". Each skipped slot, first or backup, is saved as `preferred`
  with the reason and the reset time in the state file `route.json`.
  `pet-party slot run code` then starts the slot in use and tells you why.
  Add `--exact` to start the named slot anyway. `pet-party slot list`,
  `pet-party route`, and the plan limits view show the preferred model dimmed
  and struck through, with "limit full, back <time>" and "in use now: <model>".
  Try it with sample data: `pet-party limits --demo`.
- Each route plans a one-shot re-run 5 minutes after every known reset time:

  | OS | Re-run method |
  | --- | --- |
  | Linux with systemd | Transient user timer `pet-party-route-<time>` (`systemd-run --user --on-calendar`) |
  | macOS | LaunchAgent `dev.pet-party.service.route.<time>` with one calendar time; the next route removes it |
  | Windows | Task Scheduler task `Pet Party for Herdr route <time>` that deletes itself after it expires |
  | cron or manual service (WSL without systemd, others) | The Pet Party service checks the saved re-run times each minute and routes when one passes |

  The service also routes again every 15 minutes. A full window with no
  reset time in the provider data stays skipped for one hour, then the router
  checks it again. Set `limit_full_at` in `settings.json` (default `100`) to
  skip a plan earlier. `pet-party route --no-schedule` routes without timers,
  and `--schedule-only` plans timers from the saved route.
- To preview a slot order, enable weekly ranking and run `pet-party ranking`.
  It fetches the public VulcanBench coding board and compares generated
  `code` and `small` choices. Set optional `ranking_aliases` in `slots.json`
  to match your CLI model IDs to benchmark labels. Automatic updates require a
  separate opt-in. Each update saves the previous slots file.

## Privacy and troubleshooting

Pet Party has no telemetry and plays no sound. Herdr manages its own notification
settings. The agent log keeps names, states, and times locally. It does not
store prompts or transcripts. The watcher checks a short section of tracked
pane output for completion markers and discards that text. Keep names neutral
if the terminal is visible to someone else.

- Run `pet-party doctor` to check the Herdr executable, running server, and API
  schema. Use `HERDR_BIN_PATH` if Herdr is outside your PATH.
- If a machine is offline, check its saved SSH profile in Herdr first. Machine
  watch uses strict host key checking and never asks for a password. It leaves
  machines unchanged when SSH reports an authentication or host key error.
- If the server is unavailable, verify that the add-on runs under the same
  account and connects to the same Herdr TUI session. A desktop or phone
  session cannot supply the TUI API.
- If a Herdr update falls outside the tested range, use the demo and read-only
  commands while the compatibility workflow runs. For an explicit override,
  put `--allow-untested-herdr` before the subcommand.

The weekly workflow checks the minimum and latest stable Herdr releases. It
also reports on preview builds. Required failures get a GitHub issue for the
affected version and platform. [Compatibility reports](https://github.com/kelsierbot/pet-party-for-herdr/actions/workflows/compatibility.yml)

## Development

Run the checks below from a checkout. The [contribution guide](CONTRIBUTING.md)
covers isolated smoke tests and the release process.

```sh
python -m pip install -e .
python -m unittest discover -v
pet-party demo --plain
```

## Support

A donation is **never required, but appreciated** for Pet Party's development.

<a href="https://ko-fi.com/F2F21E0DK0"><img alt="Support Pet Party on Ko-fi" src="https://storage.ko-fi.com/cdn/kofi6.png" height="36"></a>

## License

The MIT license lets you use, modify, and redistribute Pet Party if you keep
its license and copyright notice. Copyright © 2026 Starshade.
[MIT license](LICENSE) · [Credits](CREDITS.md) · [Ko-fi](https://ko-fi.com/F2F21E0DK0)
