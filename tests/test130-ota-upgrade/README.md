# test130: OTA upgrade of the BL616 full firmware and the K230 image

Status: **BL616 part: steps 1-4, 6, 8 (BL616), 13 (BL616) pass** (2026-11-06, by hand on the bench with the server on
the Pi, BL616 pair 0.6+g84a2007): the offer at a check-in, the copy (600 KB) in 7-8 s, its SHA-256 read back in 86 ms,
the setup firmware's unpack + write + check of slot 0 in 11.3 s, the new version's check-in 27-29 s after the offer
(`sw 2`, boots +2, no crash). Refused as meant: an image that does not fit (one line per version), a corrupted copy
(the read-back sum is the corrupted file's), a download cut by the server stopped (486692 of 600592 B: the old
firmware runs on, the next check-in downloads again and upgrades). Four bugs fixed on the way (HISTORY.md). Open:
step 5 (a reset in the 11 s unpack: an EN tap by hand; `reboot` on the console is not run while the unpack holds the
chip); steps 9-11 (the model) retired by DESIGN.md 5.3.30.
**K230 part: steps 7 (the good path), 8, 12, 13 (K230) pass over Wi-Fi with no cable** (2026-12-20, bench server on
the PC): the image published as `k230_rtt.bin`, asked for at the end of a leak check, 5.9 MB written to the inactive
slot in 1.9-2.3 s (2.6-3.1 MB/s), read back and its record written in 0.67 s, the next power-up boots it and the
check-in's `kver` is the new version; done twice (slot B, then slot A, record versions 1 and 2); an image already
running is not written again (`the image is current`). Open for the K230: step 7's broken image and a power cut in
the write, over the air.
**The video image's slot** (2026-12-21, no cable): the normal image wrote `k230_video.bin` into its slot after a leak
check, 2124997 B in 1070 ms (1.9 MB/s), read back and checked in 243 ms; the next check found it current in 242 ms.
**The SPL over the air** (2026-12-21, build 202612210710, no cable): 256231 B taken in 251 ms, written and read back
in 106 ms; the next check found it current in 31 ms; the K230 boots with it and it takes the video wish. Kernels
before that build erase the SPL's first block and write nothing (HISTORY.md "Obstacles"): `k230_spl.bin` is never
served to them. `slot_cases.py` (the real driver on a NAND in memory, 18 cases; 6 fail on the old code) runs before
any change of the slot writer goes to a board. The ROM boots from the second SPL copy when the first is erased
(seen once).

Both upgradeable over the air; the BL616 setup firmware is not, it changes only by wire (`make flash`). Started by the server, automatically: the check-in answer
names the newest version and a board on an older one installs it with no prompt (user, 2026-11-05); every image
checksum-verified before the switch (DESIGN.md 5.3.7).

## How the BL616 part works (DESIGN.md 5.3.7, user 2026-11-06)

The old full image is never erased before the whole new one is on the board: a Wi-Fi loss mid-download must not leave
the board without its full firmware (no leak detection).

1. The server (LEAKCAM_IMAGES: `bl616_full.bin` + the SDK build's `bl616_full.xz`) answers a full firmware's check-in
   of another version with `full`, `full_sha`, `full_size`, `xz_sha`, `xz_size`.
2. The full firmware, still running, checks that image + copy fit slot 0 beside its own image, downloads the `.xz` from
   `GET /v1/images/bl616_full` into the free end of slot 0 and checks its SHA-256 by read-back. A failure changes
   nothing: the next check-in tries again.
3. It switches to the setup firmware with reason `ota`. The setup firmware checks the copy again, sets `full_broken`,
   unpacks it over the old image (xz, no network), checks the result's SHA-256, clears the keys and switches back.
4. A power cut during the unpack: the setup firmware starts the unpack again from the intact copy; `full_broken` keeps
   every other way to slot 0 closed meanwhile.

## Steps

1. Server: a newer `bl616_full.bin`/`.xz` in LEAKCAM_IMAGES; the board's next check-in gets the offer (server log
   `full <old> -> <new> offered`), no prompt anywhere.
2. BL616: the copy downloaded and checked while the full firmware runs (`ota: copy <B> in <ms> ms, SHA-256 ok`), the
   switch to setup, the unpack (`ota: slot 0 written and checked`), the board back on the full firmware with the new
   version (`slot`), checked in with it (the server's next answer has no offer).
3. BL616: Wi-Fi lost mid-download (the AP off, or the server stopped): the old full firmware keeps running, no switch;
   the next check-in downloads again.
4. BL616: a corrupted image on the server (`.xz` changed, the SHA in the answer not): the read-back check fails, the
   old firmware runs on.
5. BL616: power cut during the unpack (BL616 reset by hand mid-way): the setup firmware unpacks again from the copy and
   ends on the new full firmware; the setup firmware untouched.
6. BL616: an image that does not fit (image + copy over slot 0's 2 MB): refused, one log line, nothing written.
7. K230: the new image into the inactive slot (rtt_a/rtt_b), `ota_meta` switched, the next boot runs it; a broken image
   (checksum mismatch, power cut during the write) -> the SPL boots the old slot. Bench, no network: a kdimg whose
   /sdcard holds a second slot image; msh `ota_records` (A none, B none: A boots), `ota_file /sdcard/<image>` (slot B
   written, read back, record 1), reboot: the SPL log names slot B and `ota_records` says B boots; a slot B image
   corrupted on purpose (one byte flipped in its file before ota_file is refused; one flipped in NAND after the
   record) -> the SPL's SHA-256 fails and slot A boots.
8. Both versions reported to the server after the upgrade.
9.-11. **Retired by DESIGN.md 5.3.30 (2026-11-17):** the model download and its checks (per device, apart from the
   image, a bad model) have no purpose: the change nets run on the server, no model goes to the board (HISTORY.md).
12. **The program in the slot (ROMFS):** after an image update the program that runs is the new slot's (the K230
    log's `version <ver>` line, and `kver=<ver>` in the next check-in, DESIGN.md 5.3.10), with no file on
    `/sdcard/app`.
13. **Versions in the metrics:** after the BL616 upgrade the check-in's `full=` is the new version and `boots` up by
    the switches (to setup for the unpack and back: `sw=2`); after a K230 update a session's STATUS gives the new
    `kver`; a rolled-back K230 image (step 7's corrupted slot) shows the old `kver`.

## Needs (build features and dependencies)

Server: the image store and the offer (built). BL616: ota_fetch.c (full), ota.c with the xz decoder (setup),
flash_sha.c, the streaming download in wifi_check.c (built). K230: the OTA writer (inactive slot + `ota_meta`) and
the image request at the end of a leak check (k230_app, built).

## Metrics (2026-11-06 BL616 runs; skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, reset release -> app init | the new full firmware's first check-in 6-8 s after its start | test022 | |
| This part's boot share | n/a: the OTA runs after the check-in, not at boot | - | |
| Test run time | offer -> running 27-29 s per upgrade | - | |
| Download | 600 KB in 6988-7905 ms (~80 KB/s) | - | over the board's Wi-Fi, server on the Pi |
| Copy check | SHA-256 read back 86 ms (600 KB) | - | mbedtls on the SEC engine |
| Unpack | setup firmware: xz unpack + write + check of slot 0 11.3 s | - | |
| Voltage under load (min) | n/a: on USB power | cell protection ~2.4 V (bug-004) | |
| Current idle / during | n/a: on USB power, not metered | floor (test031) | |
| Power, energy per operation | n/a: not metered | - | |
| Per day | n/a: once per release | ENERGY.txt line | |
| Temperature die / board (start / peak / end) | BL616 die 37-39 C (check-ins around the upgrades) | K230 limit (datasheet) | |
| Memory BL616 / K230 (start / min / end), leak | BL616 free 193456 before, 194000 after the upgrade, minfree 187976-188084: no leak | no leak | |
| Image (sizes) | full 1098256 B, its .xz 600584-601028 B | minimal image (rule) | |
| Speed / rate against the top | 27 s offer to running, of it ~7.5 s download, 11.3 s unpack | SPEEDS.txt | |
| Compile flags | BL616 product -Os -g (SDK Kconfig default), no LTO | smallest code (rule) | |
| Features over the minimal image | ota_fetch.c (full), ota.c with xz (setup), flash_sha.c | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |
