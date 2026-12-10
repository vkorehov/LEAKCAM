# LEAKCAM product use cases, one per test (2026-10-31)

Each card: the product function, the proven figures (budgets), the recipe that worked (files / calls / settings),
the obstacles with their fixes, the product rules, what is still open. Paths: `firmware/...` = kept, shared with
the tests; `attic/firmware/...` = the first product code (reference only); `bl616_powertest` =
tests/firmware/bl616_powertest. Full detail: tests/testNNN-*/README.md + HISTORY.md.

## A. Power, boot, BL616 base

### 001 power and charging - run from the cell, detect USB, charge
- 3V3_SLEEP 3.298 V; charge 0.89 A into the cell (ISET R7 1 k, ILIM R5 1.5 k, TMR R21 47 k), CV 4.20 V, ends by
  termination; recharge only below ~4.10 V; top-ups ~0.44 A with D1 dark (/CHG lights only the first cycle).
- USB presence = BQ24072 PGOOD on ACOMP0 (IO03 analog, ADC3 vs vio_sel 33 = 1.65 V, 50 mV hyst; result 1 = no USB).
- Obstacles: BQ24072T has no TS bias (47 k VUSB-TS rework, bug-001; rev 2 BQ24072RGTR); cracked JB1 cell joint gave
  fake "low current"/resets; an ammeter in VBUS makes D1 blink (ILIM without VIN-DPM); NTC is B3435.
- Rules: PGOOD via ACOMP0, not GPIO; D1 is not "full" (full = input back at BL616-only level with K230 off); no
  K230 NAND flashing on a ~2.9 V cell.

### 002 BL616 flash and console - firmware update and USB console
- `make flash` over PR1, no BOOT/EN: 204 KB/s (ROM 2 Mbaud), 18-26 s total. Heap free ~206 KB, no leak.
- Recipe: defconfig FREERTOS, SHELL, CHERRYUSB CDC, BSP_CONSOLE_USB_CDC; CMake swaps the SDK usb_console.c for
  `firmware/bl616_common/usb_console2.c` (ttyACM0 BL616 shell, ttyACM1 K230 console). ISP: `isp` (wdg_guard.c: watchdog
  off, usbd_deinitialize, 500 ms, HBN_Set_User_Boot_Config(1), bl_sys_reset_por) -> ROM 349b:6160 -> BLFlashCommand
  -> bl616_isp.py --boot (ISP write 0x50 HBN_RSV2=0, reset 0x21; re-handshake 0x55 after ~2 s idle).
- Obstacles: `reboot uart` looped in the ROM (watchdog survived, RSV2 kept); ISP grabbed the K230 port (interface 0
  only); USB-C needs 5.1 k CC; BLFlashCommand-arm is armhf (x86 tool in the container).
- Rules: every firmware has `isp` + watchdog; clear HBN_RSV2 after a flash; never use RSV2/RSV3 for app state;
  no commas in SHELL_CMD_EXPORT_ALIAS help text.

### 003 K230 rails and USB boot - BL616 powers the K230
- 3V3 up 1.69-1.70 ms after K230_PWR; rails on with K230 in reset 86 mA (5 V); ROM enumerates 29f1:0230.
- Recipe (bl616_powertest main.c): `pins_init()` RSTN output asserted first (IO00 high = reset via Q4), then
  K230_PWR low; K230-side pads parked analog; SDIO D0-D3/CMD inputs = 3V3 sense (10 k pull-ups);
  `rails_on_timed()` waits for >= 4 of 5 high (100 ms timeout); `rails_off_timed()` stops UART + Wi-Fi bridge,
  reset, PWR low, waits, settles 300 ms.
- Obstacle: Mac gives no VBUS with rails on (CH340X D+ back-feed through D3, bug-002; U2 1-2-3 bridge on rev 1).
- Rules: reset before PWR; never drive link/SDIO pads with K230 3V3 down (tests.h compile-time guard); stop SDIO
  and UART before rails drop; 300 ms settle before the next power-on.

### 004 K230 hello from SRAM - USB-ROM bring-up path (not a product path)
- 789 B loads in 4.2 s; ROM leaves UART0/GPIO clocks gated (CMU 0x91100024), LSR THRE never seen: pace by time.

### 005 K230 NAND flashing - factory/service flashing
- Recipe `firmware/k230_board/flash_nand.sh`: pad-voltage check; erase 0..0xF800000; write kdimg; container with
  --privileged --network host -v /dev/bus/usb -v /run/udev:ro; grep `^(Write|Erase) .* failed` (exit code lies).
  BL616 `pt_boot1 high` + reset = USB recovery.
- Obstacles: stale blocks broke UFFS (erase first); false "flashed" after power loss; no hot-plug without udev.
- Rules: OTA/flash writers erase their whole range; never trust the tool's exit code; BL616 owns BOOT1 (IO27).

### 006 K230 NAND boot (SPL) - cold boot ROM -> SPL -> DDR -> OpenSBI
- 5/5; reset release -> OpenSBI 0.24 s; 0.061 A rails off, 0.220 A msh idle.
- Recipe: U-Boot k230d_leakcam_defconfig (LPDDR4_3200_ALLODT, BAUDRATE 2000000), dts all banks 3.3 V, NAND OSPI quad
  50 MHz rx-sample-delay 6 ns; genimage **plain fn_u-boot-spl.bin at 0 and 512K**, TOC at 0xe0000 boots RT-Smart
  slot A/B directly, U-Boot fallback; layout ota_meta 1M, U-Boot 2M, env 4M, rtt_a 5M, rtt_b 25M, /bin 48M (8 MiB),
  /sdcard 72M (32 MiB); UBOOT_USE_PREBUILT off (EVB SPL sets banks to 1.8 V).
- Obstacles: exit code 13 = byte-swapped SPL; BOOT1 floated 0.5 V; HWODT flipped a kernel bit.
- Rules: plain SPL; SPL/U-Boot from source; DDR all-ODT; NAND 50 MHz everywhere; BOOT1 low.

### 007 RT-Smart boot - kernel, UFFS, agent auto-start
- 5/5 to msh with /bin + /sdcard mounted; OpenSBI -> msh 0.21 s; heap 7.0 MB steady.
- install.sh patches (idempotent, asserted): mnt.c UFFS mounts nand0 /bin, nand1 /sdcard; spinand_isbusy replaced
  (rtsmart/patches/spinand_isbusy.c: 20 ms real-time limit, two consecutive ready reads); ID retry x3; UFFS OOB 64 B
  (ECC_MODE_3); AI2D log off; gen_config board=leakcam; defconfig RT_USING_RTC_PMU, RTT_AUTO_EXEC_CMD agent,
  FAST_BOOT off.
- Obstacles: hang after OpenSBI = PMU INT4 at 0.3 V (R45 bridged, bug-003); empty /sdcard (SDK never mounts NAND);
  random "bad blocks" = busy-wait bug read as ECC corrected (found with 1000 repeat reads).
- Rules: keep the patches; PMU RTC resets every power-up, the agent sets it from WAKE each boot.

### 008 minimal image - smallest/fastest product image
- Options 145 -> 127; rtthread.bin 3.7 MB; kdimg 45.4 MB; app init 0.484-0.494 s at that time. Programs -O3 -flto
  -march=rv64imafdcv fastest (cpubench -9 %, reduce x3.4) - for the product build, not test compiles.
- Off: VG_LITE, UART2/3/4, I2C_BITOPS, AF_UNIX, lwIP IGMP/loopback, netstat, WLAN autoconnect/cfg/scan-sort,
  OVERFLOW_CHECK, MPP FFMPEG, DSI virt. Must stay: RT_DEBUG, RT_USING_PROC + DFS_PROCFS, RT_USING_USAGE (link).
- Obstacles: kernel -O2 faulted in gnne_device_init (fixed by the KPU ioremap patch) then in the LWP signal
  trampoline (open: kernel stays -O1); a full SDK build wipes images/sdcard/app.
- Rules: product image = floor + the union of product tests' Needs; no test tools (memtest, venctest, bench
  commands, ifconfig/ping/WLAN msh) in the product; open: map file, /bin + /sdcard pruning, BL616 steps.

### 019 USB flash speed - production programming
- Whole K230 image 24.6 s (erase 8 s); BL616 flasher 4 s; ~45 s per board. Rule: host sends BL616 commands with
  acknowledge (commands right after a flash were lost); less image = faster flash and boot.

### 021 BL616 internal timing - wake to decision, sensors, key store
- RTC wake -> main 17.3 ms (core reset -> main 8.0); K230_PWR -> 3V3 1.7 ms; AHT20 trigger -> data 36.5 ms; leak ADC
  2.6 ms (31.2 ms with calibration, 2.6 when restored); easyflash mount 4.3-4.8 ms, set 0.9-1.6 ms, get 0.6-1.3 ms.
- Recipe: `leak_mv()` ADC clk_div 32, 16-bit, vref 3.2 V, ch0 IO20, continuous, poll count every 10 us, keep the
  6th result; calibration (coe, os1, os2, tsen_offset, adc_cali_complete) restored from `.hbn_noinit`, stored only
  after a real calibration; AHT20 (`tests/firmware/bl616_powertest/aht20.c`) 0xAC 0x33 0x00, first read at 35 ms then 1 ms polls;
  wake reason via HBN_Get_INT_State + clear; easyflash on littlefs.
- Obstacle: **HBN RAM corrupted 4-12 % right after AON register writes while RET/SLP set** (proven with hstress,
  ~2 h of wrong leads): clear RET+SLP first thing in main(), set RET last before HBN.
- Rules: the HBN RAM rule; keep ADC calibration across HBN; budget ~17 ms wake -> main.

### 022 boot time - K230 cold boot paid every wake
- Reset -> app init 0.402 s (2026-10-30, NAND 50 MHz; README still 0.320 s from 80 MHz); mounts are most of it.
- Recipe: kernel self-timing rdtime + INIT_EXPORT hooks (`boot_times`, test-only); console UART1 2 Mbaud from SPL
  (ns16550 100 MHz + DLF fraction, OpenSBI UART_CLK 100 MHz); ISP files trimmed to `ov5647-1280x960*`.
- Rules: UFFS mount ~65 us per used page - minimise bytes on /bin and /sdcard; one ISP set; consider mounting
  /sdcard only when needed. Open: boot target, energy at today's boot.

### 023 battery ADC - VBAT for cut-off and reports
- 64-read mean sd ~6-7 mV; meter = ADC x 0.9868 (full scale 5329 mV).
- Recipe (attic agent `battery_read_mv()`): /dev/adc, ioctl(fd,0,1), 64 x (lseek 1 + 4-byte read), mV = sum x 5329 /
  (4095 x 64); ADC_1 ball A6 via R59 200 k / R61 100 k switched by Q1; RT_USING_ADC.
- Rules: average 64; on USB C15 is the charger rail, never report it as cell voltage; a short latches the pack PCM
  until USB.

### 031 sleep current - the sleep between wakes
- **35 uA** on the cell (HBN level 0, both comparators, RC32K on) = 0.84 mAh/day; RTC only 29 uA (comparator ~3 uA
  each); level 1 -3 uA but loses HBN RAM; board hardware ~26 uA (U5 11, divider 5.5, BQ 4.3, probe 1.65).
- Recipe (bl616_powertest `cmd_sleep` + `pt_hbn_enter`): rails off; `rtc_on_xtal()` (Y3 power on + select, wait
  until the counter moves > 100 ticks / 10 ms, up to 3 s, else RC32K); arm ACOMP1/ACOMP0 opposite edges;
  `HBN_Hw_Pu_Pd_Cfg(DISABLE)`; `HBN_Set_HRAM_Ret()` last; HBN level 0 via `pm_hbn_mode_enter` or the TCM noinline
  `pt_hbn_enter` (RC32M, flash power-down, LDO11, HBN_MODE).
- Obstacles: no RTC wake on Y3 = HBN pulls on GPIO16-19 stop Y3 (pm_hbn_mode_enter keeps them) + Y3 selected before
  running freezes the counter; own HBN entry inlined into flash code hung awake at 52 mA; sleep current through USB
  is the charger's ICC (meaningless).
- Rules: level 0; pulls off + Y3 wait every sleep; entry code TCM noinline. Rev 2: nano-amp 3V3_SLEEP (-16 uA).

### 038 battery brown-out - firmware cut-off and lockout (bug-004)
- Chain proven with a raised threshold: K230 `bat_watch` CUT after 3 readings -> heartbeat stops -> rails off ->
  lockout HBN (only the USB wake) -> USB plug wakes, no EN. BL616 watchdog 8 s (`pt_hang` recovers in 12.9 s).
- Recipe: lockout = disable ACOMP1 IRQs, clear, enable ACOMP0 NEGEDGE, **arm first then check PGOOD** (USB in = no
  lockout), 50 ms, pulls off, RET, `pm_hbn_mode_enter(PM_HBN_LEVEL_0, 0)`; wdg_guard: 32K clock, div 31, 8000 ms,
  feeder at max priority every 1 s.
- Obstacle: slept in lockout while plugged (VBUS between check and arm) - arm then check.
- Rules: cut 3.10 V under load (3 x 64-sample readings), unlock with USB and >= 3.50 V. Open: real 3.10 V cut on the
  second board (lab supply).

### 105 max current - worst-case load
- Cumulative at 5 V: idle 220, + KPU 242, + encoder 285, + NAND 275, + Wi-Fi upload 390 (peak 411), + memtest 400,
  + LEDs 563 -> 600 mA (meter-capped; board ~1.13 A, ~5.2 W); 10 min full load: 0 resets, die 68.6 C, board 55 C.
- Obstacles: memtest first took all MMZ (KPU/encoder failed) - memtest last; /sdcard full stalled the encoder; no
  Wi-Fi interface until `bl616_rescan`; NAND ID misread (fixed by ID retry); "not use fast load, out of memory" when
  ELF > 8 MB.
- Rules: budget ~1.13 A peak; plan memory so KPU + encoder + capture fit; BL616 bridge first, then K230 SDIO probe.
  Open: run 3 on the cell (run_cell.py), cameras.

## B. Links and storage

### 010 UART link - control frames K230 <-> BL616
- 2 Mbaud; 112 READY frames all CRC-valid; link_mux 2.4 KB code + 3.5 KB RAM.
- Recipe: K230 UART1 IO40/41 <-> BL616 UART0 IO21/22, `LINK_BAUD` 2000000 (firmware/k230_board/k230_link.h); frame
  `$<seq>,<CMD>[,args]*XX\n`, CRC-8 poly 0x07; LINK_MAX_LINE 64, ACK timeout 300 ms, 5 tries, one command in
  flight, duplicates re-answered, READY resets seq; UART pins attached only after rails up, parked before off.
- Obstacles: 2 Mbaud "losses" were other UART1 writers in the bench stream (fix: link_mux_pause holds console in a
  1 KB ring, drops link frames); one night of deaf radio after pt_off (radio stayed associated; reboot cured).
- Rules: one rate set at boot on both chips; ACK/resend; nothing else writes raw bytes into UART1 during frames;
  on K230 off also stop the radio and its autoconnect (wifi_link_sta_leave).

### 011 NAND fill - /sdcard clip storage
- Read 11.7 / write 1.9 MB/s (shell cp, 50 MHz); user 64 KB reads 12.7 MB/s; full disk: write error, partial file,
  others intact, ~128 KB kept in reserve; 5 MB clip write 2.82 J.
- Rules: handle the full-disk write error; write clips in big chunks; keep busy-wait / poll / pipe patches.

### 014 SDIO wiring - Wi-Fi bridge lines
- All 12 drive patterns exact; BL616 IO13 CLK, IO12 CMD, IO14/15/10/11 D0-D3; MMC0 disabled in dts, bound on demand
  by `bl616_rescan` (/dev/bl616 BL616_IOCTL_RESCAN, 3 s timeout). Rule: drive SDIO pads only with K230 3V3 up.

### 015 SDIO speed - Wi-Fi data path bandwidth
- 50 MHz 4-bit HS (BL616 SDIO 2.0 top): bus 21.2 MB/s, end to end 9.1 MB/s (echo device), 324 MB soak clean;
  +10-13 mA busy.
- Recipe: BL616 SDU (`GLB_PER_Clock_UnGate(USB20_SDU)`, pads SDU alternate pull-up SMT DRV_0, `bflb_sdio2_init`,
  4 ports, `-D SDIO2_MAX_PORT_NUM=4`, re-arm on SOFT_RESET); `sdio_pins_low_drive()` DRV_0 (~35 ohm source
  termination) re-applied after every SDK mux; K230 sdio.c patches: FUNCE missing -> max_blk 512 + 200 ms enable
  timeout; arm the host card interrupt on first IRQ attach.
- Obstacles: K230 watchdog starved by `rt_thread_yield()` waits (mdelay + 3 s give-up); echo device mirrored credit
  headers (bench drops echoes).
- Rules: no kernel wait spins or yields; keep both sdio.c patches and 4 ports.

### 016 DDR bandwidth / 025 DDR stress - memory
- 3200 all-ODT: write 6.08 / read 4.84 / copy 2.77 GB/s; 8 h soak 570 GB 0 errors; 5 cold starts and KPU + encoder
  load 0 errors; HW-ODT flipped a kernel bit. 128 MB: RT-Smart 58 MB (kernel heap 8 MB), MMZ 70 MB.
- Rules: all-ODT only; big buffers to MMZ/user; never rt_free_align(NULL); long loops sleep for the watchdog; the
  agent fails cleanly when memory is exhausted.

### 017 NAND raw speed - boot device clock
- 50 MHz RXSD 5: raw read 15.7 MB/s, program 4.6-5.0, erase 2.46 ms / 128 KiB; 20/20 cold boots, 0 ID retries.
- Obstacles: 100 MHz no window; 80 MHz misread the first READ ID 2/32 cold boots (passed 18- and 20-boot checks by
  chance); Canaan computed the delay in whole ns (patch to ps); bus errors are silent (on-die ECC).
- Rules: NAND 50 MHz delay 5 kernel + SPL; keep ID retry; prove any clock change with >= 32 cold boots + checksums.

### 018 UART link speed - session handshake time
- 2 Mbaud: 180740 B/s (90 %), 16 B round trip 131 us; FIFO peak 24/32 with Wi-Fi bound; 4 Mbaud bulk ok but lost
  short console writes (039); 6 Mbaud corrupt.
- Recipe: K230 drv_uart.c "link baud" patch (baud from k230_link.h via install.sh), fractional divisor 3 + 2/16;
  BL616 RX by **interrupt into a ring**; error counters (`link_stat`).
- Obstacles: RT_DEVICE_CTRL_CONFIG returns EBUSY when bufsz differs; run-time rate switching caused minutes of
  timeouts; a polled idle-priority echo did ~5 KB/s.
- Rules: interrupt-driven RX on the BL616 (32 B FIFO fills in ~160 us at 2 Mbaud); one rate, never switched.

### 024 heartbeat - session liveness
- Half-period 500 ms (4x margin to the 2 s stop); first edge 0.98 s after reset release.
- Recipe: agent /dev/gpio GPIO2 output, heartbeat_thread 500 ms, at the end run=0 + low; BL616 IO01 input
  float SMT (R32 100 k), product checks edges every 5 ms, stop 2000 ms.
- Rules: watch only after READY; stop the heartbeat only after files are written.

### 028 NAND power loss - integrity on a cut
- 540 random cuts: 0 lost or corrupt fsynced files, clean mounts; app init after a cut 0.33-0.63 s.
- Recipe (`leakcam_bench.c plt_write`): file with header {magic, seq, size, crc32}, 64 KB chunks, fsync, then a
  commit record to one of two slots, fsync; trust only committed records.

### 033 BL616 pins - every power state, no back-feed
- 0 pins off the table in 5 states; K230 3V3 0 V with rails off.
- Recipe: `board_pins.h` (IO00 RSTN, IO01 ALIVE, IO03 PGOOD, IO10-15 SDIO, IO16/17 Y3, IO20 LEAK, IO21/22 UART0,
  IO27 BOOT1, IO28/29 I2C0, IO30 K230_PWR); init order RSTN asserted, PWR low, BOOT1 low, ALIVE input, park K230
  pins (UART deinit, ANALOG FLOAT DRV_0).
- Obstacle: product BOOT1 never driven (0.5 V float). Rules: BOOT1 low from start-up; unused pins at reset default.

### 036 K230 hang recovery - BL616 always ends a session
- Hang -> off 1.8-2.3 s later; no boot -> off at the timeout; normal -> off 2 s after the last edge; one hang ~141 uAh.
- Recipe (attic main.c `run_session()`, design): BOOT_TIMEOUT_MS 10000, HEARTBEAT_STOP_MS 2000, SESSION_MAX_MS
  15 min, SESSION_MAX_RESTARTS 2 (READY inside a session = restart), BOOT_RETRIES 3 then 300 s / 3600 s back-off;
  test firmware `pt_session` ignores edges in the first 400 ms.
- Rules: every exit cuts the rails; bound by time and restarts. Open: the real READY/link path, back-off timing.

### 039 K230 console over the link - one wire for console + link
- 4 x 1000 commands answered, 0 drops; command -> answer 55 ms.
- Recipe: K230 `link_mux.c` (INIT_COMPONENT_EXPORT) registers `kcon` (console, 2 KB ring) and `link` (/dev/link,
  1 KB ring, poll), uart1 INT_RX into `k230_linesplit.h` (CRC-valid frames -> link, rest -> console);
  RT_CONSOLE_DEVICE_NAME uart1, RT_USING_LINK_MUX; SPL/OpenSBI UART1 100 MHz + DLF, dts uart1:2000000n8; BL616
  usb_console2.c 2-port CDC, UART RX ISR into a 4 KB ring, bridge task prio 5 on a task notify.
- Obstacles: SPL integer divider tops at 3.125 Mbaud; a polled bridge at prio 1 starved IDLE (Wi-Fi connect hung);
  4 Mbaud lost ~0.5 % of short writes.
- Rules: same splitter both ends; rings are bounded (unread host loses text).

## C. Radio, wake sources, sensors

### 009 LED chains - lighting for the grab
- White +0.34 A, IR +0.38 A, both +0.73 A at 5 V; white 66.7 mA, IR 133 mA at 100 %; 20 s both lit = 5.3 mAh.
- Recipe (attic `led_rtsmart.c led_set()`): /dev/pwm, ch1 white GPIO61, ch0 IR GPIO60, period 40000 ns, ioctls
  SET_CFG / ENABLE / DISABLE; two passes: disable the channels that stay off first, then enable the others.
- Obstacle: PWM0..2 share a counter and an output is high while compare = 0 (reset value) - the "off" chain lit.
- Rules: always configure both channels; LEDs only for the grab; runners switch LEDs off in a finally.

### 026 temperature - thermal margin
- Die 44.7 idle, 52.7 C memtest; ~9.5 C over the board; chip_temp scatter +-0.6 C. Rule: parse the explicit value,
  average a few. Open: KPU/encoder/camera load, enclosure, die limit.

### 032 RTC wake - periodic wake and BL616 clock
- 600 s wakes reproducible to 0.02 s; Y3 +17 ppm +-35 (target +-20, unproven). Recipe = 031's sleep sequence; boot
  reads + clears the wake IRQs before board_init.
- Rules: rails off before HBN; pulls off, Y3 wait, RET last; slices-left count in HBN RAM; never time wakes via USB
  console return. Open: 1 h crystal count, 100 x 60 s, 24 h drift.

### 034 leak probe wake - the product's first job
- Dry 1648-1652 mV; short 247-256 mV; water 243-756 mV; pressed wet towel 949-952 mV (missed at 0.85 V) -> threshold
  **1.10 V vio_sel 22** (in source, re-check pending); dried salt film 1171-1202 mV.
- Recipe (attic `leak_wake.c leak_init()` = bl616_powertest `leak_acomp_init()`): IO20 ANALOG FLOAT DRV_0; ACOMP1
  pos ADC0, neg VIO x1, vio_sel 22, bias MODE1, hysteresis 30 mV both; wet = result 0; arm the opposite edge before
  HBN; ADC after 50 / 250 ms settle; calibration kept in HBN RAM; `pt_leak log` samples into RAM.
- Obstacles: vio_sel 33 x 0.5 was 1.65 V (scaling does nothing) - a dry probe read wet; ADC read before C109 settled;
  tips polarise under DC (node rises minutes); a salt film bridged the probe PCB's narrow trace gap at the joints and
  held it wet for hours (probe v1: >= 4-5 mm gaps, coated joints, gold tips); latched ACOMP1 survived a flash reset.
- Rules: 1.10 V; arm opposite edge while wet; a probe wet for hours after salt = "clean the probe", not a repeating
  alarm; K230 PROBE_WET_MV 1100; clear HBN IRQs at boot and before sleep. Open: 1.10 V re-check, 8 h dry, sweep.

### 035 USB plug wake - USB mode (charging, BLE setup)
- Both edges wake HBN; 19 transitions clean.
- Recipe (attic `usb_power.c` = bl616_powertest `usb_acomp_init()`): ACOMP0 ADC3 vio_sel 33, 50 mV; `usb_arm_hbn_wake()`
  clear, enable NEGEDGE, then read presence (present = no sleep, USB mode); after a session wait <= 300 ms for PGOOD.
- Obstacle: plug edge passed while the rails back-fed VUSB (bug-002); edge lost between check and arm.
- Rules: arm first, then look; never HBN with USB present.

### 037 K230 RTC - clip timestamps
- RTC starts 2025-01-01 every power-up; Y1 +27 ppm vs the 27 MHz timer (absolute unknown); musl TZ +8 default
  patched to UTC (install.sh).
- Rules: UTC everywhere; RTC invalid until WAKE time arrives; WAKE 0 = never stamp a clip. Open: handover, roll-overs,
  10 cold starts, absolute ppm.

### 040 BLE Wi-Fi credentials - provisioning on USB power
- 46/46; BLE start -> advertising 0.28-0.29 s; BLE +3.4 mA; 182 KB flash, 14.2 KB static RAM + 18.8 KB heap.
- Recipe (`firmware/bl616_setup/ble_pairing.c`): rfparam_init once after bflb_mtd_init + easyflash_init (once!); task:
  btble_controller_init -> hci_driver_init -> bt_enable(on_bt_ready); name LEAKCAM-XXXX; GATT PERM_WRITE_ENCRYPT:
  SSID 1-32, PSK 8-63/none, COMMIT 1 byte (0x01 check+store, 0x02 store), STATUS notify 3 bytes
  (wifi_check_calc.h codes); **USB gate in on_connected** (disconnect before security); clear values at connect,
  bt_conn_set_security(L2), warm Wi-Fi; check in its own task ("wchk"), store only on pass + still connected;
  easyflash blobs wifi_ssid / wifi_psk / wifi_ap; no bonds; defconfig BLUETOOTH, ble1m0s1bredr0, BT_STACK_CLI n.
  sdk_patch.py: ECC on, no LTK prints, no key rows, `Exec %s` binary patch, WRAM TLSF >= 8 KB, NetHub buffers.
  **Empty `btblecontroller_software_pds_reset()`**; lwIP heap 6 KB.
- Obstacles: LE SC failed (profile forced DISABLE_BT_ECC); paired on battery (host skipped pairing_confirm after
  our Security Request); BLE start killed USB (PDS reset, proven A/B); TLSF over BLE exchange memory hung `mem`;
  ram_wifi overflow 11.7 KB; passphrase + PTK/GTK on the console; zero-length writes refused; a connect after a
  failed join hung (supplicant still scanning - wifi_link_sta_leave).
- Rules: BLE only in USB mode, gated at connect; LE SC Just Works, no bonds; empty PDS hook; secrets check per image;
  never block the BLE host. Open: power-cut persistence, battery image without BLE.

### 041 humidity alarm - DROPPED (user, 2026-11-06)
- No humidity rule, wake or alarm: on the board the AHT20 reads the board's heat (42.6 C in a 21 C room, test136) and
  skin vapour moves it; useless as a leak judge. The AHT20 is reported only (check-in metrics, WAKE data). Rev 2 moves
  the sensor off the board (bugs/v2.txt 12); even then humidity is no leak verdict: the probe and the camera judge.

### 042 RF against the phone - antenna adequacy
- Wi-Fi receive board - phone -3..+1 dB (10 runs); BLE -32..-43 dBm at a few cm; one unexplained BL616 watchdog
  reset at BLE start with Wi-Fi up (recorder armed since, 9 clean runs). Rules: no metal near the antenna; BLE start
  with Wi-Fi up is a suspect hang point. Open: orientations, distance, per-channel TX.

### 100 Wi-Fi throughput - session networking through the BL616
- BL616 alone: radio up 634 ms, scan 2.93 s, join -> address 3.8-4.1 s, joined idle 80 mA (no power save);
  BL616-only check (`pt_poll`) 1.71 s awake (radio 642, association 240, DHCP 747, HTTP 49) = 0.036 mAh.
  Bridge: card bound 42 ms, remembered-AP join 0.24-0.47 s, K230 address 0.33-0.59 s after rescan; TCP up 27.5 /
  down 22.1, UDP up 35.4 Mbit/s.
- Recipe (`firmware/bl616_full/wifi_link.c`): tcpip_init; rx filter (EAPOL local, rest to the K230); `nethub_bootstrap()`
  before Wi-Fi; SDIO DRV_0; vchan RX registered; Wi-Fi task + `wl_ev` event task, fhost_init, mgmr start on
  INIT_DONE; join from stored credentials: always leave_and_wait first, use_dhcp 0, pmf 1, REMEMBERED (freq1 +
  UPPER bssid + quick_connect) -> QUICK -> FULL; wifi_ap blob written only when changed; `wifi_link_sta_leave()`
  (autoconnect off, disconnect every 1 s until state <= 2, max 10 s, ignore own DISCONNECTs 5 s); event callbacks
  only queue; vchan send retries 2 s; radio claim/release (a check wins); `wifi_link_stop()` +
  mr_sdio_drv_lowpower_prepare before rails off. SDK: NetHub dnld frames 26, credits 23. K230: SDHCI card IRQ armed,
  DHCP_DOES_ARP_CHECK 0, bl616_msg.c TX waits for a ring slot (16 slots).
- Obstacles: BL616 hung on the first K230 scan (send from the event callback with the scheduler suspended);
  "scan sync fail" (connect blocked inside ctrl_rx); connect hung (polled bridge starved IDLE); short scan lists
  (5-message pool, 100 ms); address after 5 s (card IRQ never armed + ARP probe); 17 Mbit/s cap (drops + credits);
  a second bridge run per boot gets no address (open: runner reboots the BL616).
- Rules: never block in callbacks; leave-and-wait before connect; remembered-AP first; BL616 no IP in a session;
  NetHub before Wi-Fi; set the country code. Open: RTMP under load, DTIM power save, bridge teardown.

### 106 Wi-Fi setup from the phone - installation end to end
- Open -> Done 6.3-7.7 s (was 28.5 s); 10 setups, heap flat; on battery no board listed, bond cannot connect.
- Recipe: Wi-Fi warmed at the BLE connect; `wifi_check.c` probes the SSID with 40 TU dwell (SDK 220 TU took 2.9 s),
  falls back to the default dwell; strongest BSSID, connect with freq1 + bssid + quick_connect; use_dhcp 1,
  dhcp_timeout_event_only; `got_address()` also polls the IP (second check missed GOT_IP); no ARP check; leave =
  dhcp_disconnect + sta_leave; wrong password from `wifi_mgmr_sta_info_status_code_get()` (33, 8, 27, 29, 30);
  internet probe generate_204 with 10 s select. App: first board leads at once, createBond itself, removeBond before
  send, CONNECTION_PRIORITY_HIGH, RECEIVER_EXPORTED.
- Rules: warm at connect; fast probe then connect to the scanned BSSID; release the lease after the check; never
  credentials on a command line or log. Open: **step 2 (battery wake with stored credentials + K230 session)**,
  5 GHz-only / no-data networks, a second phone.

## D. K230 applications and sessions

### 012 microphone - clip audio
- 16 kHz mono, 54 dB gain: floor -42 dBFS, speech/claps to -7; +12 mA (10 s clip 0.52 J over idle); first ~2 s is
  codec power-up.
- Recipe (attic `leakcam_stream.c -m`): vb_set_config (64 pools) + vb_init + an **AI pool** (AUDIO_QUEUE+2 blocks,
  NOCACHE); `kd_mpi_ai_set_pub_attr` (I2S inner codec, 16 kHz, 16-bit, mono left, 50 frames x 640) -> enable ->
  enable_chn, then gains via /dev/acodec_device (PGA 30, ALC 24; enable resets gains); frames through
  `kd_mpi_sys_mmap_cached` + flush; Opus 24 kbit/s complexity 3, MUSIC, no DTX.
- Obstacles: get_frame hang (no AI pool); shell + NAND dead after a run (RT-Thread poll() never re-armed - poll.c +
  pipe.c patches); clicks from a non-cached map of stale data.
- Rules: AI pool always; gains after enable; cached map + flush; enable ~2 s before video; keep poll/pipe patches.

### 013 KPU change net - change vs lighting
- int8 kmodel 211 KB fully on the KPU: 0.5 ms per inference, one distance 2.9 ms, 4.4 ms per check; vs TensorFlow
  corr 0.955; threshold 0.43 (CHANGE_THRESHOLD).
- Recipe (attic `change.cc`): nncase interpreter, `load_model(std::istream)` over a membuf; tensors
  host_runtime_tensor pool_shared; luma 320x240 copy + `hrt::sync(write_back)` + run; distance = max over 300 cells
  of (1 - cosine), -1 on failure / non-finite; model: `compile_embed.py` (k230, [1,240,320,1] uint8 NHWC, int8 PTQ
  Kld, 20 samples) under qemu; kernel `CONFIG_RT_USING_REGULATOR=y`.
- Obstacles: first inference hung (no regulators, KPU never powered, runtime polls forever); zeros/NaN when loaded
  from a memory span (KPU can't reach heap pages - load from a stream); int16 left 40 convs on the CPU (6.3 s).
- Rules: regulators on; stream load; int8 only, check dump_ir for float convs; non-finite = change; thresholds from
  KPU distances; load lazily.

### 020 camera CSI/I2C, 030 camera capture - not run (cameras pending)
- Config ready: CSI0 on i2c0 (IO48/49, J4), CSI2 on i2c4 (IO7/8, J5), MCLK invalid (module oscillator), pin 18 = the
  module LED line (hold low), OV5647 enabled, ISP trimmed to 1280x960. attic `vicap_cap.c`: offline mode (online
  takes one sensor), 3 raw buffers, `buffer_pool_id = VB_INVALID_POOLID` (pool 0 is real), NV12 3 buffers, drop 12
  settle frames. Full resolution 2592x1944 decided (pools ~60-75 MB). Write with tests 020/030.

### 027 video encoder - two-camera H.265
- H.265 Main CBR 500 kbit/s GOP 150 at 15 fps 1280x960: 15.0 fps / 510 kbit/s per channel, latency 10 ms avg;
  top 1 ch ~76 fps, 2 ch 82 fps; +15 mA for two channels; first second 363 KB (IDR).
- Recipe (`tests/test027-video-encoder/venctest/venctest.c`): vb_set_config(16) + init; NV12 frame pool; per-channel
  stream pool (4 x W*H/2) attached before create_chn; attr K_PT_H265 MAIN CBR gop 150 15/15 500; feed send_frame
  with phys Y/UV; drain query_status + get_stream(500) + release; teardown stop, detach, destroy, pool, vb_exit.
- Obstacles: send_frame(-1) fails at once on a full queue (bound 3 in flight, 2 ms back-off); a full /sdcard stalled
  the drain and the encoder; latency must use pts.
- Rules: never spin on send_frame; check space and every write; one MPP owner; IDR at stream start.

### 029 camera bus idle - boot without cameras
- Buses idle high, i2cdetect returns without hanging, CAM_IO1 low. Rule: an absent sensor never hangs boot or scan.

### 101 boot and session time / 102 session current - one wake
- Power-on -> READY 0.87 s; rails off 27.68 s with no camera/server (24.5 s of agent work unsplit - the energy
  lever); 228 mA while working; one wake 1.71 mAh; 4 reports/day 6.9 mAh.
- Recipe: BL616 `pt_session`; agent auto-started, 15 READY tries 1 s apart, WAKE sets clock + sensor env,
  `run_hook()` runs the wake program with a 600 s kill, relays wifi / sleep=, SLEEP then heartbeat off.
- Rules: the session ends when the heartbeat stops; boot to READY paid every wake; split and cut the 24.5 s.

### 103 leak pipeline, 104 energy audit, 107 nn update, 108 server schedule, 109 secure server - not run
- 103: attic `leakcam_wake.c` flow (env -> capture -> imgdiff -> lazy change net -> sleep 6 h / server check ->
  clip / history) host-tested only. 104: inputs exist (sleep 0.86 mAh/day, session 1.71 mAh, poll 0.036 mAh).
  107: attic nnstore two slots + CRC; gap: no fallback when a saved kmodel fails to load. 108: scheduler, lease
  reuse, server address not written (from pt_poll). 109: TLS may not fit the BL616 (Wi-Fi RAM 99.6 %), everything
  plain HTTP/RTMP today. Write each with its test.

### 110 loss at every step, 111 more than one LEAKCAM - product use cases 1 and 2 (2026-11-01)
- 110: loss injected by test-firmware wraps (pt_fault: notifications, the link at each step, DNS/HTTP; the phone's
  Bluetooth off via adb). Recipe that passed 37/37: COMMIT + attempt id, STATUS = the last commit's state kept across
  connections, store a passed check with the phone gone, notify only on change (clear at each commit); the app reads
  STATUS every second, reconnects and reads after a lost link or Bluetooth off (20 s), retries a connect 3x.
- 111: device ID = the BL616 factory MAC (`bflb_efuse_get_chipid`, bytes 0-5 as the router shows them) on USB (serial
  number), BLE (manufacturer data 0xFFFF, the 31-byte payload full) and server check-ins; presence = wifi_check_run()
  with the server as target (GET /v1/poll?id=, expect 200, the answer's "poll" sets the interval), one run at a time
  with the BLE check (a mutex in wifi_check.c, which also claims the radio), never during a BLE connection, first
  check-in 5 s after start. Server: server/ (Go) on the Pi, systemd unit leakcam-server.
- Obstacles: the presence check-in's Wi-Fi logs flood the console: a test reads a command's own answer and retries,
  never the `help` listing; the app's list above the steps moved the fields the driver uses (keep the setup layout
  fixed, add below it); USB by-id paths carry the serial: use /dev/leakcam-bl616 / -k230 (udev, interface number).
