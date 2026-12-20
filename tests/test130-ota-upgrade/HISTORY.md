# test130-ota-upgrade: history

Earlier runs, superseded findings and obstacles, newest first. Current state: README.md.

## Superseded (2026-11-17, DESIGN.md 5.3.30): board-side design superseded

DESIGN.md 5.3.30 (2026-11-17): no model is downloaded to the board (the change nets run on the server). Steps 9-11
(never run) removed from README.md; they read:

    9. **The model, per device:** a model for this device ID on the server (and a different default): the check-in
       answer names this device's model (version, SHA-256, size); `GET /v1/devices/{id}/model` gives that file, another
       device ID gets the default; the board writes `<name>.new`, checks it, renames it in, keeps `.old`.
    10. **The model and the image apart:** a model update leaves both slots and `ota_meta` untouched; an image update
        leaves the model file untouched.
    11. **A bad model:** one that fails to load or its known-output check: the board falls back to `.old` and reports it;
        the server's next offer is not retried in a loop (one try per offered version).

## Runs

### By hand 2026-12-20 (bench, server on the PC, the board on USB power without a data cable): K230 steps 7, 8, 12, 13 pass

| Image | Console (read at the server, `GET /v1/devices/<id>/klog`) | Result |
|---|---|---|
| ...202612201959 (5907512 B) | `ota: 5907512 B into slot B in 1882 ms (3065 kB/s), read back and record 1 in 671 ms: slot B boots next`; `ota_records: A none, B valid 1: slot B boots` | the check-in at 20:06:10 UTC: `kver` ...201959 |
| ...202612202046 (5913450 B) | `ota: 5913450 B into slot A in 2260 ms (2554 kB/s), read back and record 2 in 673 ms: slot A boots next` | `kver` ...202046 by 20:54 UTC; the next leak check: `ota: the image is current (c561c182..., asked in 14 ms)` |

Not run: a broken image and a power cut in the write, over the air (step 7's second half).

### Regression run 2026-11-07 09:26 (by hand, the server on the Pi): steps 1-2 pass

After the HTTP read changed (wifi_check.c reads every answer's headers for X-Time, DESIGN.md 5.3.12): the full firmware
0.6+g2961d6c-dirty offered 0.6+g912963b at 07:25:58 UTC, the new version's check-in at 07:26:26 (28 s offer ->
running, as 27-29 s on 2026-11-06), no offer after it. The image moved back to images.off.

### By hand 2026-11-06 (bench, server on the Pi): BL616 steps 1-4, 6, 13 pass

| Step | Offer | Result |
|---|---|---|
| 1-2 | 0.6+g80b8d44 -> bc32e53 | copy 600584 B 6988 ms, sum 86 ms, running at the check-in 27 s after the offer |
| 6 | 1600000 B image (padded) | `does not fit: image 1600000 B + copy 600592 B (running image 1098256 B) in slot 0's 2097152 B`, once |
| 4 | one .xz byte flipped, the offer's sum the good one | read-back sum 60f21bf5... = the corrupted file's: the running firmware stays |
| 3 | the server stopped 3 s into the download | `download failed ... after 486692 of 600592 B`: stays; next check-in: copy 7905 ms, upgraded in 27 s, `sw 2` |
| 13 | 3f9077b | `sw 2`, boots +2 (after 84a2007's ota.c fix; `sw 1` before) |
| 5 | console `reboot` 2.6 s into the unpack | not run by the shell while the unpack held the chip: unpack + write + check 11.3 s, upgraded |

## Obstacles

- 2026-12-20: the K230 writer's first run from a program failed: `[E/ota] ota: NOR boot mode not implemented yet`,
  `To initialize device:ota failed`, our ioctl refused -> Canaan's SDK has its own device named `ota`
  (kernel components/ota/ota.c), registered first; our driver's registration under the same name failed without a
  word and `/dev/ota` was Canaan's (msh `ota_records` and `ota_file` call the driver's functions, not the device, so
  they worked) -> ours is `/dev/otaslot`, and a failed registration is printed (ota_nand.c).
- 2026-12-20: the K230's printed version stayed the old one in the first console capture after a flash -> the
  BL616's second USB port still held text from before the flash; the check-in's `kver` showed the new build. Read
  the version from `kver` (the K230's STATUS), not from a console capture's first lines.
- 2026-12-20: the full firmware was offered at every check-in (7 times, 19:23-19:29 UTC) and never taken, the board
  on battery with no cable -> found by comparing with the cat feeder's server: the boards' mbedTLS receive buffer is
  4096 B (mTLS since 2026-11-10) and Go sends the image in records of up to 16 KB; the last proven upgrade
  (2026-11-06) was before mTLS -> server/main.go `SmallWrites` (records of 2048 B at most, the feeder's fix) for
  `GET /v1/images/bl616_full` -> with it the next offer was taken: 0.6+g0885cf8-dirty-202612201335 ->
  ...201921, reported 19:32:29 UTC (boots 877 -> 879, 2 switches), no cable.
- 2026-12-20: how the .xz is made was written nowhere -> read from the old image's header (CRC32 check, LZMA2
  properties 0x06) and bl616_setup/ota.c (`xz_dec_init(XZ_DYNALLOC, 1 << 15)`): `xz -k --check=crc32
  --lzma2=dict=32KiB bl616_full.bin`, then both files into the server's `images` folder under temporary names and
  renamed (a half-copied file would be offered with a wrong checksum).

- 2026-11-06, the fourth offer upgraded (27 s offer to running) but the check-in said `sw 1` for two switches: the
  setup firmware's switch back after the unpack (ota.c) called slot_switch() without metrics_switch(). Fixed in
  84a2007, `sw 2` since.
- 2026-11-06, the console logger (a scratch script) kept reading the old fd after the BL616 re-enumerated (the fd
  goes silent, no error): it missed the setup firmware's lines; reopened on a new USB device number since.

- 2026-11-06, the third offer (0.6+g4a2f6a5 -> 0.6+ge3b298c): the sum wrong again (c6ba3c44...), the copy read back
  through the ROM (BLFlashCommand --read --flash) byte-exact (d4c39f21..., the .xz's): the sum, not the download.
  flash_sha.c drove the SEC engine directly while Wi-Fi ran; the supplicant shares the engine under the SDK's
  bflb_sec_mutex (mbedtls port hw_acc/sha256_alt.c), which a direct use never takes. Now through mbedtls (80b8d44).

- 2026-11-06, the second offer (0.6+g635915b -> 0.6+g9185ae5): no crash, the copy downloaded in ~7 s, but its
  SHA-256 by read-back was wrong and different each time (61d430dc..., then 4cac9a6c...; the .xz's is 912a273d...):
  flash_sha.c kept its 512 B buffer and the SHA context in cached RAM, the SEC engine reads memory past the cache; the
  SDK's sec_eng_sha example keeps both in ATTR_NOCACHE_NOINIT_RAM_SECTION, the input 32-aligned. Fixed in 4a2f6a5. The
  check worked as meant: the running firmware stayed each time.

- 2026-11-06, the first offer (full 0.6+ga4a09a9 -> 0.6+gc2101c1): the full firmware crashed in the download's
  check, ~14 s after every boot, at every check-in after it (crash record `exception in task 'pres'`, mcause
  0x38000003, crash_decode.py: bflb_lhal_assert_func <- bflb_device_get_by_name <- flash_sha256 <- ota_fetch):
  flash_sha.c asked for the device "sha", the SDK names the SHA engine "sec_sha" (BFLB_NAME_SEC_SHA). Never ran before
  this test. The image taken off the server to stop the loop; fixed in 635915b (both firmwares: the setup firmware's
  unpack checks with the same function).
