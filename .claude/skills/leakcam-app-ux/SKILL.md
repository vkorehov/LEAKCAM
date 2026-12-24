---
name: leakcam-app-ux
description: UX and visual design rules for the LEAKCAM phone app (android/, MainActivity, LeakAlert, AlertActivity) - waits under 15 s with a spinner, a stable action area that never jumps, list rows with only the name and icons, rare actions in one three-dots menu, confirmations, the leak alert's emergency look and sound, battery-friendly polling, and the screenshot check after every UI change. Use before changing any screen, layout, string, button, icon, notification or flow of the app, and when reviewing how the app looks or feels.
---

# LEAKCAM app UX and design

Rules from the user (2026-11-04 .. 2026-11-07). The app is for a person at home, often stressed (a leak) or in a
hurry: calm, stable, few words, nothing that jumps or waits.

## 1. Time: nothing over 15 s, always a spinner

- Every user-facing step (find, wake, pair, save, switch, change Wi-Fi, delete) ends well under 15 s, target 10 s:
  "user will close app if waiting more". A step that cannot (a board's hourly check-in) is never waited on while a
  person watches: send the request and finish (DESIGN.md 5.3.13: a Wi-Fi change goes to the server, applied at the
  next check-in, a push if it fails).
- Every wait shows a spinner and one short line saying what happens now.
- Tests time each user-facing step and FAIL it above 15 s.
- **Exception: setup of a board on battery** (user, 2026-11-08): the sleeping setup firmware makes the first connects
  time out (GATT 133), 17-26 s measured (test116); spinner and step line still shown. On USB power 15 s holds.

## 2. Layout: stable, aligned, no jumps

- **Design principle, every screen the same building blocks (user 2026-11-07):** content (list, fields) -> the
  **action row** (one-line buttons, rare actions in the ⋮ at its end) -> right under it the **status block**
  (`res/layout/status_block.xml` + `StatusBlock.kt`, `<include>` it): a spinner line saying what happens now
  (`busy("Looking for LEAKCAMs nearby…")`, `busy("Sending…")`, `busy(null)` when nothing runs), then the message
  (`text`; `error(true)` = red). "Looking" is status: it goes in the status block, never above the buttons.
  **Setup screen (user 2026-11-08):** the found boards directly under the button, the whole status block at the very
  bottom. **Done -> LEAKCAMs** at once, the board picked, "Done." in its status (user 2026-11-08). **Notifications
  off: the LEAKCAMs status always says so** (red, a "Turn on notifications" link) until allowed. **One setup at a time, the nearest board** (user 2026-11-08): one row, the strongest new
  board (6 dB to swap, `SWAP_DB`; the cable's wins); the "Looking..." spinner off once found, the scan on quietly for
  live icons. **Status texts compact and essential** (user 2026-11-08): one or two short sentences (what happened, what
  to do), no background explanations; keep the phrases tests match ("refused the password", "cannot see", "now
  joining", "pair with", "cannot tell whether", "Done.", "Saved without checking.", "should use (2.4 GHz;").
- **The action area stays where it is.** Everything that changes size goes BELOW the action row: the message, a list
  that fills while looking (the setup screen's found boards sit under the status block), the pending list.
- **Fixed sizes for changing content:** a button keeps one line (`maxLines=1`, `ellipsize=end`); an element that comes
  and goes keeps its space (`INVISIBLE`, not `GONE`) so its neighbours do not change width.
- **Short labels:** the action only ("Change Wi-Fi", "Wake to change Wi-Fi"), not the board's serial again: it is
  the board picked in the list above.
- **Rows show the board and its icons only:** radio + "serial · SSID", then the icons right after the text (a 6 dp
  gap), not pushed to the far right; rows vertically centred.
- **Rare actions in ONE three-dots menu** next to the action button, for the picked board (Delete; later rename,
  reset). Never a button or a menu inside each row: "button breaks layout of each entry".
- **Destructive actions confirm** (Delete: a dialog with Delete / Cancel).

## 2b. The status screen's actions (user, 2026-11-07, DESIGN.md 5.3.14)

- One of the person's boards picked: **[Take photo] [Take video] [⋮]** - photo and video are the most common
  actions; **Change Wi-Fi** and **Delete** are rare: in the ⋮ menu. New boards: ☰ > Setup.
- Photo/video never make the person wait: the request goes out (BLE when in range, else the server for the next
  check-in), the line under the row says when it will happen, a notification comes when it is ready; a video is 15 s;
  it plays in the app.

## 2c. The screens (user, 2026-11-07, DESIGN.md 5.3.4)

- **LEAKCAMs** (status): only this phone's boards from the server, no BLE/USB search. The status text ALWAYS says
  the next check-in ("· next check-in about 21:50", phone's time zone, `DateUtils`); under the status block the
  **pending list** (server's `pending`: one photo, one video, one Wi-Fi change at most; a button whose ask waits is
  off). Empty list -> straight to the setup screen.
- **LEAKCAM setup, new devices only: boards already set up from this phone are SKIPPED** (BLE and cable; user
  2026-11-07, test135); a failed setup takes back the phone's user entry the PIN fetch made (the board
  stays new for the retry, test113); rows = serial only, Wi-Fi fields blank. It keeps looking (one continuous BLE scan + the cable every 2 s, no Find button); a cable board is
  added and picked when it answers; texts offer both ways (plug in or bring near); after Done it looks for the next.
- **Change Wi-Fi:** its own screen, only the network, sent via the server, NO search; the board's SSID filled in
  (not secret), the password as dots (••••••••).
- **☰ menu** next to the title switches screens (LEAKCAMs, Setup); with no boards only Setup. A plug opens Setup.
- **ALWAYS the next check-in time in status** (user 2026-11-07, said twice): the status block = the action's note +
  the presence line ending in "next check-in about HH:MM"; every note about check-in work names the time too.

## 2d. Redraw only on change (user 2026-11-08, "do not repeat this")

- A view is redrawn only when what it shows changes (icon, bars, battery, text), and a live value at most once a
  second (the bars flip 3 <-> 4 several times a second). Never per BLE advertisement / scan result / timer tick
  without a change: a screen that never goes idle wastes battery and made UI Automator wait 10 s per lookup (a board
  found 0.2 s after the scan showed up for the tests after 17 s; test106 2026-11-08, `rowDrawn` in MainActivity).
- BleOp sets `Configurator.waitForIdleTimeout = 300`; a test step that is far slower than the app's own log says
  (ms_found 17 s vs `found` 0.2 s after `scan on`) is a driver/redraw problem: compare the app's log timestamps with
  the driver's before blaming the board or the radio.

## 2e. The focus screen (user 2026-11-12, DESIGN.md 5.3.17: "good UX for user to adjust focus asap")

- **Through the server, no cable** (section 7): opened from the status screen's Tune focus or the board's ⋮.
- **Tell the direction, never make the person guess**: a picture of the lens itself (M12 fisheye, 3/4 view) with a
  green arrow the way to turn and a red one the other way (ic_lens_cw / ic_lens_ccw; ic_lens_hold when sharp),
  always "looking into the lens", the first way random; the guide (FocusGuide: the board's whole-frame score once a
  second, the video live at 15 fps) swaps the direction when it gets worse,
  says "past the sharpest point, turn back, small steps" after the peak, "Sharpest, hold" when back at it.
- **Felt, not only seen** (eyes are on the lens): a haptic tick at each new best, a long buzz at each reversal.
- **A dirty lens looks like a blurred one**: the focus screen always offers, small and grey, to wipe the lens with
  alcohol on a soft cloth when the picture is hazy at every position.
- **Never switch the camera by itself**: the camera shown is the one the person picked (an automatic switch to a
  lens being turned was tried 2026-11-13 and removed: with hands at the board it jumped between the cameras).
- **No notifications while tuning or watching live**: nothing about the cameras while the focus / live screen is asked
  for, open, or closed for less than 10 min (server holds them back, the app too); water at the probe still rings.
- **Fixed layout**: camera 1 / 2 switch, preview (fixed height), the lens picture, two fixed lines of text (minLines = maxLines
  = 2), the bar (now + best marker), "Turn slower" kept INVISIBLE, Done enabled only when sharp; camera 1 Done goes
  on to camera 2. Target: one camera under a minute. Guide logic only in FocusGuide (unit tests: FocusGuideTest);
  the screen only shows it.

## 2f. The cameras' names (user 2026-11-13)

- **Never "camera 1" / "camera 2" in the product**: the **top camera** and the **bottom camera**, by where they look
  (camera 0 = J4 = bottom, camera 1 = J5 = top; DESIGN.md 2). In every screen, button, notification and help text;
  the app's `Cams.name()` ("Top camera", a sentence's start or a button) and `Cams.inText()` ("the top camera").
- **One of several = radio buttons, everywhere the same**: the cameras on the focus / live screen are chosen with
  radio buttons like the boards in the device list (user 2026-11-13: "same approach as device selection. same UX"),
  never with two push buttons that look like actions.
- The numbers stay where no person reads them: the protocol (`cam` 0 / 1), file names (p1_J4), logs, test names.

## 2g. A button's command: gone at once, delivered for sure (user 2026-11-27, cat-feeder; holds for LEAKCAM too)

- Pressing a button on an alarm card or a notification (Retry, Feed now, Feed again, Dismiss, All clear) hides the card
  and cancels the notification **as soon as the server accepted the command** (its 200), never only at the next
  poll. User: "i pressed retry and nothing happened instantly", "pressing retry should hide popup", "pressing dismiss
  also", "notification not disappearing".
- The server closes the alarm with the command, so every phone and the device agree; a failure after it is a new alarm.
- The command itself is state at the server, told to the board at every contact until the board acknowledges it
  (the feeding's report names the order): "command should be delivered to board in reliable way afterwards", "board
  should ack all commands and eventually consistent state should be achieved". The pending list shows it until then.
- Test it end to end with a person-speed check: the card must be gone within a few seconds of the tap, before the
  board has acted (cat-feeder tools/test-runner/e2e.py).

## 3. Status as icons, not text

- Wi-Fi icon = present at the server; Bluetooth = in range; signal as 1-4 bars (the dB value only on a long press);
  battery filled to its charge, green with a lightning bolt on USB power; the plug/USB icon for the cable link. Red text = one of mine
  with no presence. No status sentences in the rows (memory leakcam-setup-channel-and-app-icons).

## 4. The leak alert (the most important use case)

- Full screen over the lock screen (AlertActivity, like an alarm clock), the bundled emergency attention signal
  (res/raw/leak_alert.wav, 853 + 960 Hz, WEA cadence) on the alarm stream, repeating until "I see it", vibration,
  through silent mode and priority Do Not Disturb.
- It names the board by its network: "Leak — LEAKCAM on <SSID>" (where it is), then what found it (water on the
  probe / the camera saw a change), the time, the serial and the Wi-Fi signal bars.
- The channel's sound URI by resource NAME (`android.resource://<pkg>/raw/leak_alert`); a new sound = a new channel ID.
- Every leak comes with its record: 4 pictures and a 15 s video, taken by the board on its own; the alert (and the
  board's row) opens them to play.
- Where the leak is (user, 2026-11-23: "we will show to user that rect in red, so we can find leak easier
  visually"): the server's `rect` per camera (DESIGN.md 5.3.32) is drawn as a red rectangle on the camera's picture,
  in the alert and on every check picture shown; the picture opens with the room around it, one tap zooms into it.
  No rectangle when the server sends none.
- "I see it" stops the alarm and opens the app on that board's leak panel (top of the status screen): which board,
  when, what found it, its 4 pictures and the video to play (a spinner until they are uploaded).
- Pictures and videos go into the phone's gallery (LEAKCAM album), no own viewer: the leak panel shows ONE preview
  (spinner until the first file is there) with a "+N more" badge; a tap opens the phone's gallery (newest first:
  the record on top). The gallery downloads only while the panel is open (no background polling).
- On the bench a test alert rings at most 0.5 s (skill android-bench-phone section 5).

## 5. Battery and dialogs

- Polling stays battery-friendly (presence 10 s, scans 30 s, unseen 45 s); faster only in the debug build's bench
  switch (`leakcam_fast_timing`).
- Fewest system dialogs (memory leakcam-fewest-dialogs): the app enters the BLE PIN itself; permissions only when
  needed (the alert's after the first setup), each explained in one line first.
- **A denied permission always comes with a way back** (user 2026-11-08): the status text says what it is for and
  ends in an "Open settings" link to the app's page in Android's settings (after "don't allow" Android may never ask
  again); back from there the app goes on by itself. Never a message alone, never a request repeated in a loop.

## 6. Check every UI change on the phone

After any layout/string/icon change: build, install (phone.ready()), open the screen and look at a screenshot
before reporting:

```
adb exec-out screencap -p > shot.png     # then crop/resize with PIL and Read it
```

Check: nothing cut off ("..."), nothing touching, the action row in the same place for every message, icons
aligned with the text. Then rerun the tests that drive that screen (test111 delete, test119 buttons, test129 icons).

Build on this aarch64 host: `./gradlew assembleDebug -Pandroid.aapt2FromMavenOverride=$HOME/.local/opt/aapt2-x86/aapt2`
(android/README.md; without it AAPT2's daemon fails to start).

## 7. Focus screen: "LEAKCAM Focus Adjustment", live video, instant camera toggle (user 2026-11-13)

- No cable: "focus tuning is done on already setup phone". The board flags a camera (`unfocused` / `untuned`), the
  server keeps it, the status screen offers **Tune focus** for that board (and ⋮ always). DESIGN.md 5.3.17.
- Start under a minute (the server's 60 s check-in while flagged or asked): a spinner and the moment it starts, never
  a silent wait.
- "live stream video", "check video quality in realtime": the shown camera's native H.265, relayed by the server as
  it comes (no HLS: it trails 2-4 s), decoded in hardware onto a SurfaceView. The title: "LEAKCAM Focus Adjustment".
- "toggle between two cameras", "quickly switch camera and see instantly video changing": the two buttons switch at
  the next frame (both cameras stream on the board, one encoder, an IDR at the switch): never a restart, a spinner or
  a blank frame. The shown camera's button full, the other faded; the score bar and guide follow it.
- Test: the start time (Tune focus -> the first picture), the switch time, the video's frame rate on the phone
  (tests/test146; without the board: tools/test-runner/mock_board_video.py style mock + adb reverse).

## 8. Every screen recovers by itself (user 2026-11-13, DESIGN.md 5.3.20)

"It should be examined so we are eventually consistent, and self recovering on all screens."

- A screen shows **state read again and again** from the server / board, never the memory of an event. After any
  failure (request lost, server restarted, board busy, network away, the other side ended a session) it returns to the
  true state **by itself**: retry on a timer, re-read, say what it waits for. **No dead end** that needs the person to
  leave and reopen the screen.
- Every wait names what is waited for and until when. Every failure text says what happens next ("Trying again…")
  and it happens. Streams and long requests have a stall limit and restart past it.
- A tap that did not reach the server is never shown as done: re-read and show what is so.
- No notification may cover or contradict the screen that shows the same thing.
- **Recovering is not the same as starting things**: a screen retries what the person asked for while they watch it.
  It never closes by itself, and after it was left it never starts a costly action again by itself (a camera session:
  LEDs, the board held): it comes back paused with a Resume button (user 2026-11-14: "dont self close focus screen,
  allow user to press button Apply").
- **Kotlin trap, twice now**: inside a View's `apply {}` the names `id`, `left`, `top`, `tag`... are the view's own
  properties, not the Activity's fields: name fields `board`, `wasLeft`.
- **Review every new or changed screen for this**, and test it: cut the server or the board mid-way, expect the screen
  back without a hand. Reference: FocusActivity's ask-and-read loop (RETRY_MS 3 s, STALL_MS 8 s).
