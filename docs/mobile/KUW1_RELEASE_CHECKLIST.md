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
- [ ] The privacy page says that the device's model and app version are kept (from the security review)
- [ ] Privacy answers of both stores match what the app sends: account, device model and app version, and the push address once push is on
- [ ] Texts and pictures for the stores (see `docs/store`)
- [ ] The signing key is the existing one, kept outside this repository

**Going back.** Android does not install a lower version over a higher one: release the old code with a new number. The server's new tables may stay. An unwanted screen can be taken away by switching its feature off, without a release.

**Channels.** The tablet's own update channel (`frontend/public/apps`) is not touched by this work. Trial builds are signed with a throwaway key and are for testing only.
