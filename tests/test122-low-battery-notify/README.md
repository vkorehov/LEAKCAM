# test122: battery low - the user is told to charge, nothing stops

Status: **planned** (2026-11-01; reworked 2026-12-09: the board never stops itself for its battery, user: "remove
this mechanism", "let it just run, absence of presence will send notification to user"). Design: DESIGN.md 5.3.1.

The battery divider is only on the K230 side (R59/R61 through Q1): the K230 measures in every session and the BL616
keeps the last reading in HBN RAM (battery.c) and reports it on every channel: the check-in (`bat=`), the BLE
advertisement, the cable status. The board runs on until the cell's protection cuts it (bug-004); the user learns of
a low cell from the level and a notice, and of a flat one from the missing check-ins.

## Setup

- Full firmware and the K230 product image; the presence server (server/) and the app; the phone on adb.
- A bench supply in place of the cell (as test038), USB-C 1 out.

## Needs (build features and dependencies)

K230: ADC_1 VBAT, `;b=<mV>` on every frame (DESIGN.md 5.3.9). BL616: battery.c, `bat=` in the check-in, the reading
in the BLE advertisement. Server: a low-battery notice per device (not built). App: the level icon (built) and the
notice (not built).

(What this test uses; the union over all tests is the feature set the minimal image keeps.)

## Steps

1. The supply turned down to the notice level: the next check-in brings the notice to the locked phone; the app's
   icon red at <= 15 %.
2. Further down: the board keeps working (sessions, check-ins) with no stop of its own, until it browns out; the
   server then shows it offline and the phone gets the offline notice.
3. Recovery: USB plugged -> charging; the notice clears at the next check-in.
4. Without Wi-Fi: the level is still read over BLE (the advertisement) and the cable.

## Pass

The notice comes before the board goes quiet; nothing in the firmware stops it; the offline notice follows a flat
cell; the notice clears on charging.

## Result

Not run.
