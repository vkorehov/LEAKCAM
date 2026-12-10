---
name: bl616-wifi-firmware
description: Write or change Wi-Fi code on the LEAKCAM BL616 (bouffalo_sdk Wi-Fi 6 fhost + NetHub SDIO bridge to the K230) and the K230 side (bl616_nethub driver, RT-Thread WLAN) - the incremental test path, the bring-up order, the hard rules learned on rev 1 (never block in the Wi-Fi event callback, watchdog + isp, credentials file, breadcrumbs across a reset) and the design obstacles met. Use before touching firmware/bl616_full/wifi_link.c, wifi_check.c, pt_wifi.c, the K230 bl616_nethub driver, or when a Wi-Fi/bridge test hangs, resets or returns nothing.
---

# BL616 Wi-Fi firmware (LEAKCAM rev 1)

Reference run: tests/test100 (2026-10-23), steps 1-3 pass. Code: `firmware/bl616_full/wifi_link.c` (the product's bridge and
BL616-only path), `tests/firmware/bl616_powertest/pt_wifi.c` (test commands on top of it),
`firmware/k230_board/rtsmart/drivers/bl616_nethub/` (K230 driver), `firmware/bl616_common/wifi_ctrl_proto.h` (control channel).

## 0. Two projects, one setup firmware (user rule, 2026-11-26)

The cat feeder's setup firmware (`~/cat-feeder/firmware/bl616_setup`, `bl616_common`) is a copy of LEAKCAM's
(`~/k230d-hw/LEAKCAM/firmware/bl616_setup`, `bl616_common`). **Every fix, rename or change to setup-firmware code is
made in both projects in the same piece of work, and both are built** ("setup firmware always fix in two projects").
That includes `wifi_check*`, BLE pairing, provisioning, the PDS sleep, the check-in and switch, and the matching
constants in each phone app. Where the counterpart lives elsewhere, change it there (the feeder's setup `ota.c` =
LEAKCAM's `bl616_full/ota_fetch.c`). Names since 2026-11-26: `WIFI_CHK_*` / `wifi_chk_*` (was `WCHK_*`), `flash_chunk()`
(was `sink()`).

## 1. Build it up one function at a time (user rule)

Each step passes on the board before the next is written; the test firmware runs the product's own code
(`wifi_link.c` is linked into bl616_powertest), so what passes is what ships (memory leakcam-firmware-rewrite-after-tests).

1. BL616 radio alone: `pt_wifi scan | join | status | net | leave` (antenna, RF, DHCP, DNS + HTTP 204).
2. NetHub bridge: `pt_on`, `pt_wifi bridge`, `pt_run`; K230 `bl616_rescan`, wait for `wlan0`, `wifi scan`.
3. K230 `wifi join`, `ifconfig`, `ping` gateway + 8.8.8.8.
4. Throughput (needs a server the board can reach), then the real load (RTMP).

Every step: timings per phase, current per state (user reads the USB-C 1 meter: hold each state ~20 s), README
row, SPEEDS.txt / ENERGY.txt lines (skill leakcam-test-metrics).

## 2. Bring-up order (BL616)

- `easyflash_init()` then `rfparam_init(0, NULL, 0)` once per boot (RF calibration via the partition table).
- `wifi_link.c` owns lwIP + the Wi-Fi task: `wifi_link_local_begin(ev)` (BL616 alone, its own DHCP) or
  `wifi_link_start()` (bridge; only with the K230's 3V3 up: the SDIO pull-ups sit on it). Claim the radio first
  (`wifi_link_claim`); one owner at a time. Never start a second Wi-Fi task or event filter elsewhere.
- The manager accepts requests after CODE_WIFI_ON_MGMR_DONE (~0.63 s after start).
- Before the rails drop: `wifi_link_stop()` (pads let go first; bl616_powertest does it in rails_off_timed()).
- Build: the product's FreeRTOSConfig values (32 priorities, 100 KB heap, timer stack 1024, thread-local storage
  for lwIP), `-include $(BL_SDK_BASE)/examples/wifi/defconfig`, the product's NetHub/MR lines, the three Wi-Fi
  compile definitions (CONFIG_RWNX_LWIP, BL_RA_EN=1, WPA_SUPPLICANT_CLEANUP_INTERVAL=1800).

## 3. Hard rules

- **Never block in the Wi-Fi manager's event callback** (`async_register_event_filter(EV_WIFI, ...)`). It runs
  with the scheduler suspended: event-group bits and a 0-timeout queue send work, anything that waits never
  returns and starves even the top-priority watchdog feeder. Only flags + queue the code; a task (`wl_ev`, queue 8)
  does the work and every `nethub_vchan_user_send()`. Scan results: walk `wifi_mgmr_scan_ap_all()` from that task.
- **Every BL616 firmware has the watchdog (wdg_guard.c) and `isp`**; flash only through `isp` (watchdog off, USB
  detach 0.5 s, then the ROM). `reboot uart` with the watchdog on looped the ROM until a 3V3 cut.
- **Credentials only from `~/.leakcam_wifi`** (`ssid=`, `psk=`, mode 600): scripts source it, captures are filtered
  (`sed "s/$psk/<psk>/g"`), raw captures deleted, READMEs name the file. Never in git.
- **Never call `wifi_mgmr_sta_connect()` into a busy station: it never returns.** After a failed join (a
  network that is not there, a changed router password) the supplicant keeps scanning / authenticating
  (`wifi_mgmr_sta_state_get_ext()` 3..8, WPA states) through autoconnect off and a single disconnect. Leave with
  `wifi_link_sta_leave()` (disconnect every 1 s until state <= 2, max 10 s; false = do not connect) - both the
  bridge's join and the credential check use it. Measured (test040, 2026-10-28): new network 2.2-2.5 s after a
  missing one, 5.1 s after auth retries; one disconnect + 10 s wait was 15 s, a fixed 3 s wait hung.
  Our own leave's DISCONNECT event can come seconds late: ignore DISCONNECTs inside `own_disc_until`, or it counts
  as a link loss and starts a second join.
- **Never block the NetHub virtual-channel task** (`ctrl_rx`): queue the K230's messages to the worker (`wl_ev`,
  struct wl_item); a stuck manager call there stopped the channel's credits and every later K230 request failed.
- **Uploads: retry, never single-shot** (`vchan_send`, up to 2 s): the upload pool is 5 messages, each send waits
  only 100 ms; one scan at a time (`scan_pending`).
- **No task may starve IDLE** (memory): deleted tasks (the manager's CONNECT tasks per join) are freed only in IDLE;
  a yield-only loop at priority >= 1 wedged the manager after a few joins, at idle priority it lost UART bytes: loops
  that wait for data block on an interrupt. Check `mem` (`deleted` must return to 0) and `pt_status` `rx dropped`.
- **USB-C 1 in before `pt_on`** when the K230 must USB-boot (bug-002 D5 path: the ROM's D+ back-feeds VUSB).
- K230 side: nothing probes MMC0 at boot; the agent's rescan (`/dev/bl616` ioctl, or `bl616_rescan` in test
  builds) binds the card; `wlan0` exists only after the BL616's netdev DEVICE_START (carries the MAC): wait for
  "eth device init ok name:wlan0" before `wifi scan`.

- `ps` on the BL616 (states B/R/S/D; D = deleted not yet freed), `mem` (heap, live blocks, deleted), the SDK's own
  `wifi_state`, `wifi_scan`, `wifi_stats`; on the K230 `list_mutex`, `ps`, `free`.

- **WRAM heap and BLE.** The BLE controller takes 32 KB of the 160 KB Wi-Fi RAM; the BL616 lwIP heap is 6 KB so the
  26 NetHub buffers fit. The leftover (576 B) must not become a TLSF heap: TLSF's 3.2 KB control block overran into
  the BLE exchange memory and `mem` hung (sdk_patch.py registers it only from 8 KB; tests/test040, 2026-10-28).
  Suspected, NOT proven: the controller's PDS reset (`btblecontroller_software_pds_reset`) drops the USB console at
  BLE start; ble_pairing.c empties it pending a clean A/B.

## 4. Debugging a hang or reset

- The boot line says "reset by the watchdog" -> a hang (not an exception: the SDK's exception handler prints and
  reboots, the boot then says cold start / reset).
- Breadcrumbs: `wl_trace(code)` (weak in wifi_link.c, strong in pt_wifi.c: last 32 marks with ms in `.hbn_noinit`,
  kept across the reset); `pt_trace` after the reboot shows the last step reached. Add marks where needed; codes are
  listed at wl_trace() in wifi_link.c.
- Console captures: filter `link rx:` lines (the agent's link frames flood the BL616 console) and keep the K230 and
  BL616 consoles in files, not pipes (tail cut the evidence once).
- The Wi-Fi 6 manager is a binary library: disassemble in the build container (`docker run ... objdump -d`,
  the T-Head toolchain is x86-64 only) to see what an API calls.

## 5. Design obstacles met (problem -> cause -> fix)

- Test firmware link failed (`vTaskSetThreadLocalStoragePointerAndDelCallback`) -> lwIP's FreeRTOS port needs TLS
  -> the product's FreeRTOS settings; image 158 KB -> 1.1 MB.
- `net_al_ext.h` type errors -> needs `net_al.h` first.
- BL616 off USB for good after a flash attempt -> watchdog running into the ROM (and an enumeration race) -> `isp`
  with watchdog stop + USB detach; recovery: hold BOOT + 3V3 cut, or race `reboot uart` within 8 s.
- K230 `wifi scan` empty -> card not bound (no probe at boot) -> `bl616_rescan`; then too early (wlan0 not yet
  registered) -> wait for the netdev start.
- BL616 hung on the first scan result -> blocking send in the event callback -> `wl_ev` task (rule above); join
  events took the same path (set_state -> send_status).
- K230 join 14 s -> RT-Thread's WLAN manager scans for the SSID (`scan_with_info`) first and the driver does not
  answer it: 10 s timeout (RT_WLAN_SCAN_WAIT_MS) -> to fix in the K230 driver (open).
- K230 scan list shows only one AP of 6-8 sent -> open (K230 driver / RT-Thread report path).
- Throughput server: this Linux VM is behind the Mac's NAT, unreachable from the board's network -> use the Mac or a
  reachable server (open).
- SDK default country code CN (channels 1-13): the product sets its own.
- K230 scan list short and the join's 10 s wait -> the BL616 dropped scan items and the DONE when the 5-message upload
  pool was full for 100 ms -> retrying sends, one scan at a time.
- After join / leave / join the K230's scans failed "scan sync fail" -> `wifi_mgmr_sta_connect()` blocked in the
  virtual-channel task, no credits back -> messages to the worker. The connect blocked at all because the manager's
  CONNECT tasks were never freed (IDLE starved by the console bridge at priority 1) -> bridge at idle priority;
  `mem` shows it (deleted > 0).
- Link-up RSSI 0 dBm (read at the connect event) -> status sent again 1 s later.
- K230 address 5 s after the card bound, exact 1.000 s steps -> the SDIO card interrupt was never armed on the host
  (RT-Thread `sdio_attach_irq()` sets only the card's CCCR; K230 SDHCI arms only signal-enable): every BL616 message
  waited for the driver's 1 s safety poll -> install.sh arms it at the first attach. Any exact 1 s gap on the link:
  run `bl616_stat` first (card irqs must grow, late polls stay 0).

## 6. Figures (rev 1, 2026-10-23, AP at -29 dBm)

BL616 alone: radio up 0.63 s, scan 2.93 s, join + DHCP 3.8-4.1 s, DNS + TCP + HTTP 204 70-158 ms. K230 over the
bridge (2026-10-25): card bound -> address 0.33-0.59 s with the BL616 already joined (remembered AP 0.24-0.47 s);
msh `wifi join` 3.43 s (2.94 s RT-Thread's scan). TCP over the bridge (home router, -47 dBm): up 17.1 Mbit/s,
down ~26. BL616-only server check (pt_poll): 1.71 s awake, ~0.036 mAh. Sleep 35 uA (test031). Current (USB-C 1 VBUS, rails off): app 62 mA, radio up 64,
scanning 85-88, joined idle 80 (no power save), K230 + bridge idle 211-221 mA.
