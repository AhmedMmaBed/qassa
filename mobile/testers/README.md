# Trial of KUW1 Booking on 4 virtual phones

Settings for [mobile-agent-testers](https://github.com/pierridotite/mobile-agent-testers), which runs in a repository of its own. Made-up data on test.kuw1.com only, never kuw1.com: the testers make real bookings.

In the testers' repository:
1. `personas.json`: add the four here to its own list. `briefs/kuw1_booking.md`: copy `brief.md`.
2. `.fvmrc` in its root: `{"flutter": "3.47.8"}`, the version our CI uses.
3. `results_public.pem`: a key pair of our own. The private half is never committed.
4. Secrets, set by the owner: `ARTIFACT_PASSPHRASE`, and `ANTHROPIC_API_KEY` or `CLAUDE_CODE_OAUTH_TOKEN`. Variable `MAX_BUDGET_USD`: `1` (per phone).

test.kuw1.com needs `QASSA_WHATSAPP_ADAPTER=console`: nothing is sent, and the app shows the login code on the screen. With `disabled` nobody can sign in there.

```
gh workflow run agent-testers.yml -f source_repo=AhmedMmaBed/qassa -f app_dir=mobile -f app_id=app.qassa.qassa_app -f framework=flutter \
  -f android_personas=noura,khaled -f ios_personas=amal,george -f brief=briefs/kuw1_booking.md \
  -f build_args="--dart-define=API_URL=https://test.kuw1.com --dart-define=PRIVACY_URL=https://test.kuw1.com/privacy"
```
