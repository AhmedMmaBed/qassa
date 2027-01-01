# Before an app is released

- [ ] The pull requests are merged with the owner's approval, after the security review
- [ ] The server with the Phase 1 addresses is deployed. The app also works before that, without the new parts
- [ ] For the till: the server with `attempt` is deployed **before** the app. An older server ignores it, and a sale kept on the device after a lost answer could be posted twice
- [ ] The version number is raised in the app's `pubspec.yaml`
- [ ] Tests, analysis and the trial build are green
- [ ] Tried on a real Android phone and a real handheld; results written in the [testing matrix](KUW1_TESTING_MATRIX.md)
- [ ] Tried on an iPhone (needs the Apple developer account)
- [ ] An accountant has accepted the money screens
- [ ] A made-up company with made-up data and an account for the reviewers; no real customer's data
- [ ] The privacy page with the KUW1 app's own part is published. It is written (2 January 2027); the owner reads it first
- [ ] Privacy answers of both stores match what the app sends: account, device model and app version, and the push address once push is on
- [ ] Texts and pictures for the stores (see `docs/store`)
- [ ] The signing key is the existing one, kept outside this repository

## The order of a release
Each step waits for the owner's own word. Stop at the first step that fails.

1. **The server.** Rehearse on a copy of the real database first (`scripts/rehearse_upgrade.sh`): same rows, same totals, books agree. Take a backup. Publish outside working hours. The tablets with 1.8.0 keep working (tested, see the matrix).
2. **One tablet of our own.** Sign in to a company in training and go through "By hand on the first real till" in the [testing matrix](KUW1_TESTING_MATRIX.md).
3. **One shop or salon, one till, for a week.** Another till stays on the old version. Every evening: the sync screen shows nothing waiting or refused, the day's report equals the drawer and the dashboard, and no invoice appears twice.
4. **The rest of that customer's tills,** then the other customers in small groups.
5. **The KUW1 app** for the owner and one manager of the same customer, then for others on a plan that has it.

**Before changing a tablet that runs 1.8.0:** it was signed with another key, so the old app has to be removed first, and **removing it deletes whatever was not sent**. Connect it, open the sync screen and see zero waiting; only then remove it and install the new one. The manager registers the device again.

**Stop and go back when:** a sale is missing or doubled; totals differ from the dashboard; receipts stay refused; the till does not open.

**Going back.** Android does not install a lower version over a higher one: release the old code with a new number. The server's new tables may stay. An unwanted screen can be taken away by switching its feature off, without a release.

**Channels.** The tablet's own update channel (`frontend/public/apps`) is not touched by this work. Trial builds are signed with a throwaway key and are for testing only.
