# Pet Party for Herdr 0.1.0 review

## Ready for review

- The local repository uses the planned name `pet-party-for-herdr`. A read-only GitHub check found the target name available.
- The add-on includes pets, the activity log, live tab names, slots and rules, both watchers, and setup and uninstall. Plan limits and weekly ranking are experimental and opt-in.
- Local checks cover Linux unit tests, a temporary-home wizard dry run, an isolated Herdr 0.9.5 session with fake agents, and the Linux x64 standalone installer. The installer rejected an incorrect checksum. No user service was installed for these checks.

## Before publication

- Review the source and full history. Approve repository creation, the first push, and the first release separately.
- Run the GitHub test and compatibility matrices. Check real service registration and removal on each target OS. Check Windows plugin preview and WSL cron behavior.
- Capture the demo, pets in both graphics modes, agent log and live tabs, setup, and the plan limits example. Use fictional data. Strip image metadata.

## Open risks

- Real subscription readings and saved SSH connections need a check on a disposable profile.
- Provider usage formats and the public benchmark can change.
- macOS and Windows distribution builds have no developer signature. Hosted workflows and post-release installers await their first run.
