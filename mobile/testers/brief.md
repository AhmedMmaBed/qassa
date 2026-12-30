# Brief: KUW1 Booking (customers book a salon appointment)

Read AGENT_BRIEF.md first: its tools, rules and final report all apply.

- The app talks to a TEST server with made-up salons, prices and staff. Nothing here is a real
  customer or a real appointment.
- First screen: type the salon code in your persona's goal. Then type your persona's phone number,
  exactly as written there, and no other number, except one wrong on purpose if your goal asks for it.
- The login code is shown on the screen by this test copy ("test code"). Type that code. That it is
  shown is not a bug: the real server sends it by WhatsApp and never shows it.
- The server gives one phone at most 3 codes in 10 minutes, 60 seconds apart. If it says to wait,
  wait once with `sleep 60`. This limit is on purpose.
- If this phone already has an account from an earlier run, you are signed in without the sign-up form: that is right.
- Use invented names only. Stay in the app: if a link opens a browser, note it and go back.
- No payment: if a screen asks to pay, take a screenshot, report what it shows, and go back.
- Main path, as your persona: salon code, sign in, create the account, choose branch, service, day and
  time, confirm, find the booking. Then your goal, then the other tabs.
- Also check: prices in Kuwaiti dinar with 3 decimals, dates and times that agree between screens, the
  language button, and no old name (Qassa) anywhere.
