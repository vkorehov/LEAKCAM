# LEAKCAM design and decisions

LEAKCAM is a battery-powered leak camera. It sleeps almost all the time and wakes on a leak probe,
on a timer, or on high humidity. On each wake it photographs the room with two back-to-back
fisheye cameras, decides whether anything changed and whether it is water, keeps a compressed
history on flash, and reports over Wi-Fi.

This file records what was decided and why. Details live in the documents it links to:

| Topic | Document |
|---|---|
| Build and flash, from an empty machine | [firmware/BUILD.md](firmware/BUILD.md) |
| Power management, BL616 firmware, findings | [firmware/README.md](firmware/README.md) |
| K230 board port (boot, NAND, pins, kernel) | [firmware/k230_board/README.md](firmware/k230_board/README.md) |
| Capture, history, streaming (video with audio) on RT-Smart | [attic/firmware/k230_capture/rtsmart/README.md](attic/firmware/k230_capture/rtsmart/README.md) |
| Wi-Fi (BL616 NetHub + K230 SDIO driver) | [attic/firmware/bl616/WIFI.md](attic/firmware/bl616/WIFI.md) |
| Change net | [attic/firmware/k230_nn/README.md](attic/firmware/k230_nn/README.md) |
| LED strips | [LED_STRIPS.txt](LED_STRIPS.txt) |
| PCB stack and gerbers | [LAYERS.txt](LAYERS.txt), [FAB_NOTES.txt](FAB_NOTES.txt) |
| Off-board parts (battery, NTC, cameras, cables) | [EXTERNAL_PARTS.md](EXTERNAL_PARTS.md) |
| Clocks and speeds of every interface (configured, measured, top) | [SPEEDS.txt](SPEEDS.txt) |
| Battery energy budget (sleep, wakes, sessions, battery life) | [ENERGY.txt](ENERGY.txt) |

Status (2026-09-24): first hardware revision, still in design. No board has been made; nothing
below has run on hardware. Firmware claims marked "built" were checked by building and linking.

## 1. Ground rules

These apply to every part of the project.

- **One version.** One firmware image per chip, one boot path, one NAND layout, one pin map. No
  build variants, no configuration switches between alternatives, no board-revision checks in
  firmware. When there is a choice, pick one and delete the other.
- **Lightest runtime, fastest boot.** Only what LEAKCAM uses is built in; SDK features it does
  not use are removed.
- **Fix the source, not the output.** Problems in the design are fixed in the schematic or PCB.
  Fab files (gerbers, drill, pick-and-place, BOM) are regenerated from it, never edited by hand.
- **The schematic is the part list.** Every purchasable part carries its LCSC number in the
  Description field; all BOM and cart files are generated from the sheets. Swaps are only to a
  part with the identical footprint. Fee-free JLC parts (Basic, Promotional Extended) are
  preferred.
- **Rev 1 is the first board.** Hardware findings are changes to make before the first fab.
- **Memory is measured and leaks fail.** Every test records the BL616 (`mem`: free, lowest free, live allocations,
  tasks not yet freed) and the K230 (`free`); every operation the product repeats (session, join, scan, wake, power
  cut) has a leak test over >= 8 cycles (`tools/power-bringup/mem_leak.py`, tests/README.md). No task may keep the
  BL616's IDLE task from running: it frees the memory of deleted tasks (tests/test100, 2026-10-24).

## 2. System architecture

```
 3V3_SLEEP (always on)                        switched by the BL616 (K230_PWR)
 +--------------------------------+          +------------------------------------------------+
 | BL616 (U11, Ai-M62-CBS)        |  UART    | K230D SiP (U3): 2x C908 RISC-V, KPU, 128 MiB   |
 |  - power manager: owns K230    |<-------->|  UART1 IO40/41                                 |
 |    power and reset             |  SDIO    |  MMC0 (4-bit)                                  |
 |  - leak probes (ACOMP wake)    |<-------->|  W25N02KV 256 MiB SPI NAND (OSPI, 3.3 V)       |
 |  - AHT20 humidity every 10 min |  GPIO2   |  2x OV5647 120 deg motorised focus (CSI0, CSI2)|
 |  - wall clock (HBN RTC, Y3)    |<---------|  2x TPS61161 LED drivers (PWM0 IR, PWM1 white) |
 |  - Wi-Fi radio (NetHub bridge) |  hb      |  MEMS mic (codec left input)                   |
 |  - BLE (setup firmware only)   |          |  USB0 on USB-C 1 (flashing), console via BL616 |
 +--------------------------------+          +------------------------------------------------+
            ^ BQ24072 charger, 1000 mAh LiPo, USB-C power
```

### Why two chips

- **The K230D is the camera computer, the BL616 is the always-on part.** The K230D does the
  imaging, encoding and neural networks but cannot sleep cheaply. The BL616 hibernates at a few
  µA and runs the Wi-Fi and BLE radio.
- **The BL616 decides when the K230 runs.** It wakes on its RTC, on a leak probe (analog
  comparator) or on USB plug-in, powers the K230 up, and cuts it off when the session ends.
- **Two BL616 firmwares, one at a time** (5.3.1): the full firmware (`firmware/bl616_full`: power
  manager, Wi-Fi bridge, K230 sessions, **no BLE**) and the setup firmware (`firmware/bl616_setup`: BLE
  provisioning while asleep in PDS, no K230). Whenever BLE is needed the board switches to the setup
  firmware (user, 2026-11-02).
- **Radios only on demand.** Wi-Fi starts only when the K230 sends `WIFI` (or for a check-in); BLE
  only in the setup firmware. A battery session that never asks for Wi-Fi never powers the RF.

## 3. Hardware decisions

| Area | Decision | Why |
|---|---|---|
| View | Two OV5647 Pi-v1.3-format boards, back to back (CAM1 J5 top, CAM2 J4 bottom), folded over the board. **Since 2026-11-19 (5.3.31): motorised-focus (VCM) 120° lenses**; before: 222° M12 fisheyes | Was: spherical coverage a hard requirement. Now (user 2026-11-19): sharp focus at every distance first; two 120° cones see about half the sphere, so the unit is aimed. Sensors are judged by pixels on the leak. |
| Camera orientation | **One way round per camera** (the motorised-focus boards, user 2026-12-16): the can is off-centre on its board, placed by mechanical/camera/place_af120.py: the can straight out of a flat cut over each crater's peak (form_params crater.camera_flat_y_mm, point-symmetric; a trapezoid by crater.facet_turn), centred on it and turned parallel to its edges, board 3.28 mm under the skin (mechanical/camera/README.md "Placement"). Before (222° / B0370 boards): both orientations | Rev 1 J4/J5 are top contact since the bug-005 rework (2026-11-11), rev 2 reverses the pinout (bugs/v2.txt 10): the standard cable no longer needs a camera turned; on the crater peak (before the flat) 0.57 mm of plastic for both ways against 0.96 for one |
| Camera names | In the product (app, notifications, help): the **top camera** and the **bottom camera**, never camera 1 / camera 2 (user 2026-11-13) | Camera 0 = J4 = bottom, camera 1 = J5 = top; the numbers stay in the protocol (`cam` 0 / 1), file names and logs. App: `Cams.kt`; skill leakcam-app-ux 2f |
| Camera placement | Camera boards (and LED strips) stay at y ≤ 43 mm | 12 mm from the antenna element, about λ/10 at 2.45 GHz |
| Camera clock | No MCLK from the K230; the modules' own 25 MHz oscillator | As on the Raspberry Pi; K230 MCLK pins stay free |
| Camera pin 18 | IO62/IO63, driven low at boot | It is the red status LED on Pi-style boards; it must not light the lenses |
| Storage | W25N02KV 256 MiB SPI NAND, 3.3 V, on OSPI IO14-IO19 | In stock; the SPL/U-Boot built from source know it. Canaan's older k230_sdk only knows the 1.8 V W25N01GW/W25N02JW. |
| IO voltage | Every K230 IO bank on 3V3; only the fixed IO0/IO1 bank is 1.8 V | Matches the BL616's 3.3 V IO. Consequence: Canaan's prebuilt EVB boot loaders (1.8 V banks) must never be used. |
| Boot straps | BOOT0 = 1 (R64 to 1V8), BOOT1 = 0 (R31 to GND): SPI NAND | NAND boot. BOOT1 = 1 selects MMC0, which is the BL616 and never boots, so the ROM falls into USB flashing mode. |
| Forcing USB flash mode | BL616 IO27 → RBT1 10k → BOOT1; test points B1_P/B1_N as manual fallback | The BL616 can put the K230 into USB flash mode without opening the unit (BOOT1 = 1.65 V, reads high on the 1.8 V pin) |
| USB | USB-C 1 = K230 USB0 (flashing, device mode), the enclosure's only USB opening; USB-C 2 = CH340X on UART0 (rev 1, not used since 2026-10-22: **buried in the enclosure, no cutout** - mechanical/enclosure/build_base.py `USB_OPEN`, 2026-10-23) | **The K230 console runs over the BL616 link** ([firmware/CONSOLE.md](firmware/CONSOLE.md)) (UART1, 4 Mbaud): the kernel's link_mux sends console text and link frames on one wire, the BL616 splits them and shows the console on its second USB port (PR1, `/dev/ttyACM1`; `/dev/ttyACM0` = BL616 shell): one USB device for both consoles. The CH340X re-enumerated with every K230 power cycle (it runs from the switched 3V3); its D+ pull-up back-fed VUSB through D3 and kept USB-C sources from starting during a session (bug-002, confirmed 2026-10-25): rev 1 has U2 pins 1-2-3 bridged, **rev 2 drops the CH340X and USB-C 2 entirely** (bugs/v2.txt 3). SPL and OpenSBI print on UART1 too (4 Mbaud: U-Boot ns16550 patched for the clock 1/1 and the fractional divisor, tests/test039); only the BootROM stays on UART0. Boot to app init 0.484 -> 0.30 s from the faster console. |
| Power chain | BQ24072 charger (ISET 0.89 A, ILIM 1.0 A, TMR 6.3 h); TPS62823 0V8 → TPS63802 3V3 and 1V8 → TPS62823 1V1; U7 PG → RSTN | Meets the K230 power-up order (core first, IO after, RSTN 12.5 ms after the last rail). Soft charge chosen on purpose. |
| Power-off | RD1/RD2 1.5 k discharge 1V8/3V3; firmware waits ≥ 300 ms before re-powering; all BL616 pins toward the K230 go analog before K230_PWR drops | The TPS63802 has no output discharge (RD1/RD2 bring the rails below 10 % in < 0.1 s); pull-ups on the switched 3V3 would back-feed the dead rail |
| BL616 pins | PGOOD on IO03 (ACOMP0), K230_PWR on IO30, leak line on GPIO20 (ACOMP1) | Hibernate wakes only on GPIO16-19, the RTC and the two comparators; USB plug-in and leak both need a comparator |
| Humidity | AHT20 on the always-on rail with an RC filter (R52 + C4/C9); polled every 10 min (no interrupt pin); **85 %RH (the server's per device, 5.3.16) or more at any reading = a humidity alarm**; the room's temperature and humidity taken only after the board slept cool for 3 h (5.3.15, user 2026-11-10) | No interrupt pin, so polling; the filter keeps Wi-Fi burst ripple off the sensor. On the board it reads the board's heat while the K230 or the charger runs (42.6 C in a 21 C room on USB, test048): a warm board only lowers the reading, so the alarm cannot trip falsely, and the room values wait for a cool board |
| Clock | Both chips have 32.768 kHz crystals. The BL616 HBN RTC keeps the wall clock; the K230's PMU RTC restarts at every power-up | The K230 RTC supply (AVDD1P8_RTC) is on the switched 1V8 rail. Time is handed over at every boot (section 5.4). |
| Illumination | 4 strips of 36 × 6 mm, each 2 white + 2 IR; white chain and IR chain on separate TPS61161 drivers; domed 3535 LEDs (2.0-2.1 mm) through 3.4 mm holes in the printed cover; strips tilted 30-45° from the camera axis | Light to 2 m; white and IR switch and dim independently; the domes stand out of the cover; the tilt avoids specular glare. [LED_STRIPS.txt](LED_STRIPS.txt) |
| LED current | Maximum: R66 3.0R (white 66.7 mA), R68 1.5R (IR 133 mA), no bench tuning; PWM backs off | A typical unit sits at the driver's switch limit on a nominal battery. TPS61161 (38 V OVP), because the TPS61160's 26 V OVP trips inside the white string's range. |
| Microphone | MSM381ACB026 analog MEMS on the codec left input (MICPL/MICNL), bias from MIC_BIAS through FB4, 1 µF DC blocks; acoustic port 0.50 mm unplated hole | Codec's pseudo-differential input, same topology as Canaan's EVB headset mic |
| Antenna | MIFA on the PCB, feed from module pin 2, simulated (50 Ω, match -25 dB); CT1 shunt pad not fitted; keep-out on all six layers | Re-simulated in CST after layout |
| PCB | JLC06161H-3313, 6 layers, 1.6 mm. L2 and L6 ground, L3/L4 power pours, L5 main signal layer. Regulator ICs bottom, inductors and input caps top behind them | Tight ground reference under both outer layers. The routed state is the plan. [LAYERS.txt](LAYERS.txt) |
| Programming the BL616 | PR1 pads: D+, D-, GND, AI_BOOT, AI_EN; console on USB CDC | UART0 on GPIO21/22 is the K230 link and must stay quiet while the K230 is off |

## 4. K230 boot and system software

### 4.1 Operating system: RT-Smart only

- **RT-Smart, not Linux.** RT-Smart is RT-Thread with MMU-protected user processes and POSIX
  system calls. It boots in a fraction of Linux's time, and its compressed kernel is about
  1.2 MB against tens of MB for Linux and a rootfs. Canaan's camera stack (MPP: VICAP, ISP,
  VENC, audio) and the KPU runtime run on it.
- **SDK:** `kendryte/k230_rtos_sdk` (CanMV manifest). It is installed and patched by
  `firmware/k230_board/install.sh`. There is no Linux build of anything.
- **Build host:** an arm64 host, in a native arm64 Docker image. The SDK's x86-64 toolchains
  run through qemu binfmt.

### 4.2 Boot chain: direct boot, one layout

```
Boot ROM -> SPL (SRAM: DDR training, pad mux and voltages) -> TOC at 0xE0000
         -> slot A or B: OpenSBI + RT-Smart on the big core -> mounts /bin, /sdcard
U-Boot: only when the TOC is missing or neither slot loads
```

- **SPL and U-Boot are built from source** with the LEAKCAM device tree.
  `check_pad_voltage.py` confirms all 64 pads are at their bank voltage. Canaan's prebuilt EVB
  SPL gets 50 of 64 wrong, and a wrong bank voltage can damage the chip.
- **The SPL starts RT-Smart itself** from the TOC, skipping U-Boot, because that is the fastest
  path.
- **The TOC** is 16 entries of 64 bytes: name, offset, size, load flag, boot flag.
  `rtt_a`/`rtt_b` have load = 1 and boot = 0x3 (boot, core 1). The load address comes from the
  image header.
- **A/B slots** (`ota_meta` records, CRC-checked, newest valid version wins; empty means slot A).
  The SPL falls back to the other slot if one does not load. U-Boot is kept only as the last
  fallback.

**NAND layout (256 MiB):**

| Offset | Size | Contents |
|---|---|---|
| 0 / 512K | | SPL (two copies) |
| 896K | 128K | TOC |
| 1M | 256K | ota_meta, in its own erase blocks so rewriting it cannot erase the TOC |
| 2M | 2M | U-Boot (fallback) |
| 4M | 512K | U-Boot environment |
| 5M | 20M | rtt_a |
| 25M | 20M | rtt_b |
| 48M | 8M | UFFS `/bin` (ISP tuning files, 3.3 MB); small because UFFS scans every block at mount |
| 56M | 16M | unused |
| 72M | 32M | UFFS `/sdcard` (programs, image history); small because UFFS scans every block at mount |
| 104M | 152M | unused, bad-block reserve |

**UFFS spare area.** UFFS uses the chip's 64 user OOB bytes. The W25N02KV has 128 spare bytes,
but 64-127 hold its on-die ECC. `mkuffs` and UFFS both cap the spare at 64 for 2 KiB pages, so
the kernel NAND glue is patched to report 64.

### 4.3 Board port

- **One pin table.** `pins.py` generates both the RT-Smart pin mux and the U-Boot pin `.dtsi`.
  Pins that are not connected are inputs with pull-down; none float.

  | Pins | Function |
  |---|---|
  | IO2 | heartbeat to the BL616 |
  | IO7/8 | I2C4, CAM1 |
  | IO14-19 | OSPI NAND |
  | IO38/39 | console |
  | IO40/41 | UART1, BL616 link |
  | IO48/49 | I2C0, CAM2 |
  | IO60/61 | PWM0 IR, PWM1 white |
  | IO62/63 | camera LEDs, held low |
  | IO64-71 | PMU pads, GPIO |

- **Drive strength, set from the 2026-09-24 layout audit instead of series resistors.**
  - OSPI NAND pins (IO14-19): `ds 7` of 15, not Canaan's 15. The traces are short (12-20 mm), there
    is no room for resistors at the balls, and SPI_CLK keeps R42 22R.
  - BL616 SDIO pads: DRV_0 instead of the SDK's DRV_1 (`bl616/wifi_link.c`). Per the BL616
    datasheet, DRV_0 is about 35 ohm on GPIO0-20, close to the ~49 ohm traces, so it
    source-terminates them. DRV_1 is about 11 ohm and rings.
  - K230 SDIO (MMC0 PHY pads): left at Canaan's values (PAD_SP/SN 9/8, TXSLEW 3/1 in `drv_sdhci.c`).
    The code scale is undocumented, and these are the only values known to work at 50 MHz.
    AI_SD_CLK gets a 22-33 ohm series resistor at the K230 instead, if the layout adds one.
- **U-Boot target.** It reuses Canaan's BPI-Zero board code (the same K230D SiP); only the
  device tree and defconfig are LEAKCAM's.
- **Kernel trimmed.**
  - Removed: touch, WS2812, one-wire, Realtek Wi-Fi, USB device, FAT, crypto, FFT, hardware
    timers, soft I2C, unused I2C/SPI buses, regulators, fast-boot preload, CanMV network
    manager.
  - Kept: SDIO0, lwIP, SAL, the WLAN framework and NTP (Wi-Fi). ADC and TS stay because the
    SDK's power-management and audio code link against them.
- **Clock: the PMU hardware RTC** (`RT_USING_RTC_PMU`), set from the BL616 at every boot.
- **Cameras.** CSI0 = CAM2 on `i2c0`, CSI2 = CAM1 on `i2c4`. The OV5647 runs 1280x960 binned
  (full field of view, 45 fps). Both sensors run in VICAP offline mode, because online mode
  takes one sensor only.

## 5. Firmware behaviour

### 5.1 A wake, end to end

> The first product (attic/firmware: `leakcam_agent`, `leakcam_wake`, `SLEEP`/`TIME`/`WIFI` frames, NTP). The rewrite
> keeps its ideas (history compare, sensors count as much as the cameras, Wi-Fi only for news) but its flow is 5.3.8
> (one K230 program: relay + leak job), 5.3.11 (K230 on with USB power) and 5.3.12 (battery: HBN between events, the
> server's intervals, time from X-Time).

1. The BL616 wakes on the RTC (every 10 min for humidity, or the K230's requested interval), a
   leak comparator, or USB plug-in. It powers the K230 and releases reset. Wi-Fi stays off.
2. RT-Smart boots from NAND and starts `leakcam_agent`. The agent sends `READY` on UART1; the
   BL616 answers `WAKE,<reason>,<unix s>,<rh_x10>,<t_x10>,<probe_mv>,<bat_mv>`: the wake reason,
   its clock, the AHT20 sample, the probe node voltage (GPADC on the comparator's pad) and the
   battery as the K230 measured it last session. The agent answers `ACK,<seq>,<bat_mv>` with its
   own reading: the VBAT/3 divider (R59/R61) goes to K230 ADC_1 only and is switched by the
   K230's 3V3, so the BL616 has no battery input of its own and keeps the last value. The agent
   sets the clock and passes the sensor values and the battery to `leakcam_wake`.
3. The agent runs `leakcam_wake <reason>`, the main algorithm (below).
4. The agent sends `TIME` when NTP set the clock and `SLEEP,<seconds>` with the interval
   `leakcam_wake` chose, then stops its heartbeat. 2 s after the last edge the BL616 stops Wi-Fi
   if it ran, cuts the K230's power and hibernates.

**The K230 decides how long a session lasts.** The BL616 wakes it and keeps it powered for as long
as the heartbeat on GPIO2 runs; there is no shutdown command. The agent stops the heartbeat when
its work is done and written; it kills a hook still running after 10 min. The BL616 adds a
backstop for what the heartbeat cannot see (tests/test036, 2026-10-22): a K230 that restarts has
its heartbeat back within ~1 s, and a hung agent whose heartbeat thread still runs never stops it.
So a session that is still running after 15 min (`SESSION_MAX_MS`), or whose agent came up a third
time (`SESSION_MAX_RESTARTS`), is cut and retried / backed off as a failure. A K230 that never sends
`READY` within 10 s (`BOOT_TIMEOUT_MS`; the agent is up 0.9-1.4 s after power-on) is retried and
backed off as a failed boot.

**`leakcam_wake` (`attic/firmware/k230_capture/leakcam_wake.c`):**

```
capture both cameras (our exposure, the room's light or the LEDs), compare the native 2592x1936 luma in place
  |
compare each camera with what its history shows (cam<N>.hist; none yet = new):
imgdiff, then the change net where imgdiff saw a change (below the camera's threshold = light)
  |-- same or light on every camera, and no sensor alarm ----> sleep 6 h
  |   (once a day a light pair near its threshold is reported as a sample)
  | new, or a sensor alarm (probe wake, humidity alarm, probe node < 1100 mV)
no server configured (/sdcard/leakcam/server) --------------> sleep 1 h
  |
"wifi" to the agent -> WIFI to the BL616 -> MMC0 probe
  |-- refused (no credentials, radio) or no card ------------> sleep 1 h
  | wifi=ok
POST /v1/check?reason=&probe_mv=&bat_mv=&rh=&t=&nn=&thr=&cam<i>=, both reduced frames (+ views)
  |-- server not reached ------------------------------------> sleep 1 h
  |-- {"leak":true}: leakcam_stream -p streams "video":<s> seconds of H.265 + audio live (RTMP)
  |                  from both cameras; nothing stored -------> sleep 10 min
  |-- {"leak":false}: the new frames go to the history ------> sleep 6 h
  |   ("video":<s>: the same stream first, when someone asked for a clip)
  (either answer may offer a change net: GET /v1/nn/<CRC>, stored for the next wake)
```

- **Compared with the history, not with the last wake.** The history is what was last seen and
  judged: a change is new until the server has seen it and said "no leak". Then it becomes part
  of the history, and the next wake compares with it.
- **A reported leak is not stored.** Every following wake (10 min later) sees the change again,
  reports again and sends new video, until the scene is back to normal or the server says "no
  leak".
- **Anything not reported is retried in an hour.** Nothing is stored then either, so the retry
  sees the same change.
- **The sensors count as much as the cameras.** A leak the cameras cannot see (under a cabinet,
  behind the lens' field) still reaches the server when the probes or the humidity say so. The
  server decides from the images and the sensor values together.
- **Wi-Fi only for news.** An unchanged scene with quiet sensors costs a capture and a compare,
  with the radios off.
- **The camera is released before the video.** `leakcam_wake` closes VICAP after the capture;
  `leakcam_stream` opens it again for the push. Both run the same MPP pipeline once.

**Server protocol (HTTP/1.1, one request per connection).** The mock is
`attic/firmware/k230_capture/mock_server.py`; it answers "leak" when the probes say wet (the reason
is `leak`, or the probe node is below 1100 mV), or always / never with `--leak`.

| Request | Body | Reply |
|---|---|---|
| `POST /v1/check?reason=<reasons>&probe_mv=<mV>&bat_mv=<mV>&rh=<%RH>&t=<C>&nn=<CRC>&thr=<cam0>,<cam1>&cam<i>=<state>,<distance>[&sample=1]` (reasons joined by `+`, sent as `%2B`; state first, same, changed or light) | binary PGMs, 320x240, back to back: per camera its frame, then its history view where imgdiff saw a change | `{"leak":true}` or `{"leak":false}`, plus `"nn":"<CRC>","thr":[<cam0>,<cam1>]` when the server has another change net or thresholds, and `"video":<seconds>` when the server wants a clip, for a leak or on request: its length is the server's (the board caps it at 300 s) |
| `GET /v1/nn/<CRC>` | | the kmodel ([firmware/NN.txt](firmware/NN.txt) 3.4) |
| `POST /v1/poll?id=<device>` (the BL616, see below) | the board's metrics (5.3.10) | `{"stream":0}`, or `{"stream":<seconds>}` when a viewer asked for live video and audio |
| RTMP `rtmp://<host>:1935/leakcam/cam<N>` (publish, to MediaMTX) | 5 s live: the camera's H.265 from an IDR (Enhanced RTMP) plus the microphone (Opus 16 kHz mono, E-RTMP v2); both cameras at once | the RTMP server's `NetStream.Publish.Start` |

**Live view on request, checked by the BL616 alone (decided 2026-10-25).** Since Wi-Fi is fast (tests/test100: the
remembered AP joins in 0.24-0.47 s, DHCP ~0.6 s, a request 70-158 ms), the BL616 asks the server on its own whether
anyone wants to watch, without waking the K230:

```
RTC wake (poll interval) -> radio up -> join the stored network at the remembered AP -> DHCP (the BL616's lwIP)
  -> POST /v1/poll
     |-- {"stream":0} or no answer -> radio off, hibernate (K230 never powered)
     |-- {"stream":<s>} -> power the K230, WAKE reason "stream": leakcam_stream streams <s> seconds of both cameras
                           with audio (RTMP), then the session ends as usual
```

- **What it costs:** one short radio burst per interval; the energy per check and the resulting interval for the
  battery budget come from tests/test100 (`pt_poll`, the same cycle in the test firmware). The latency a viewer
  sees is up to one interval plus the K230 boot (~2 s) and its join.
- **Split exception:** the BL616's own lwIP serves only this request (as the BLE credential check, wifi_check.c);
  when the K230 runs, it owns the IP address as before (same MAC, so the same lease).
- **The interval is the server's:** each answer may carry `"poll":<seconds>`; the BL616 keeps it in HBN RAM.
- **Measured (test100 `pt_poll`, test firmware, 2026-10-25):** awake **1.71 s** per check from the wake reset:
  radio up 642 ms, association at the remembered AP 240 ms, DHCP 747 ms, DNS + TCP + HTTP 49 ms. About **0.036 mAh
  per check** (times x the measured currents): every 15 min ~3.4 mAh/day, with the 35 uA sleep and the cells'
  self-discharge ~10 months on 2000 mAh before K230 sessions. Radio up + DHCP are 81 % of it.
- **Production design (to build; the test firmware proved the cycle):**
  - *Schedule by time, not by slice count:* HBN RAM keeps the RTC tick each job is due at - humidity sample (10 min),
    K230 report (the K230's SLEEP), server check (the server's interval); every wake does what is due and sleeps
    until the earliest. Replaces today's `hum_wakes_left` slice counter. The AHT20 is read first at every wake,
    before any rail or radio warms the board (5.3.15).
  - *Least radio time:* join at the remembered AP; reuse the DHCP lease while it is valid (address, mask, gateway,
    DNS and the lease time kept in HBN RAM; `wifi_mgmr_sta_ip_set()` after a `use_dhcp = 0` connect; a failed check
    drops it); no DHCP ARP check on the BL616 either (`lwipopts_user.h`); the server's IP cached; no disconnect
    before HBN (the radio dies with it). Target ~0.6-0.8 s awake, about half the energy.
  - *Where the server is:* the agent reads `/sdcard/leakcam/server` and sends `SERVER,<host>,<port>` each session;
    the BL616 stores it in easyflash when it changed. No server or no credentials: no checks.
  - *A stream request:* `{"stream":<s>}` starts a K230 session with the wake reason `stream`; `leakcam_wake` takes it
    like an alarm (capture, report), and the server's answer carries `"video":<s>` as for any clip request.
  - *Failures* back off (longer interval, lease and cached IP dropped); the check never blocks a leak or humidity
    wake, which run as before.
  - *Every wake case is tested on the board:* RTC humidity only, humidity alarm, report due, check (no request /
    request), leak wet and dry edges, USB plug, and their overlaps (a leak during a check, a check due with a
    report, a check while USB is in), plus no AP, no server, no credentials.

### 5.2 BL616 power manager ([firmware/README.md](firmware/README.md))

- **Hibernate (HBN) between wakes.** Session flags, the wall clock, the last battery reading and the
  ADC calibration (aon_state), and the event log (evlog) live in HBN RAM, with a magic word and a CRC.
  The linker places them in `.hbn_noinit` (firmware/bl616_common/bl616_leakcam.ld.in: NOLOAD, the top 1 KB,
  clear of the SDK's fixed HBN RAM blocks at +000/+300/+400). `HBN_RSV0` is not usable because
  `pm_hbn_mode_enter()` overwrites it.
- **Sleep current, measured once (tests/test031, 2026-10-25, meter in the cell lead; not to be repeated):** the
  product's sleep (HBN level 0, leak + USB comparators armed) **35-36 uA**. The comparators cost ~3 uA each (RTC
  alone 29 uA); RC32K off and a lower HBN LDO (0.90 V) change nothing; **HBN level 1** saves 3 uA but **loses HBN
  RAM**, so the product stays on level 0. The rest (~26 uA) is the board: U5 TPS63802 11 uA + its feedback divider
  5.5 uA, BQ24072T 4.3 uA, the probe divider 1.65 uA. No pin pull costs anything in HBN (the core domain is off:
  every non-AON pad is high-Z; every external pull sits at its own rail). Decision: keep the USB-plug comparator
  (3 uA, ~2 mAh/month) so pairing starts at once. Rev 2: a nano-amp regulator for 3V3_SLEEP (bugs/v2.txt).
- **HBN RAM rule (tests/test021, 2026-10-22).** While HBN_SRAM has retention (RET) or sleep (SLP) mode
  set, an HBN RAM access right after any AON register write is corrupted (4-12 % of them, both reads
  and writes; none with the mode off). The mode survives every wake and reset. So `aon_init()` turns
  both bits off before the first access, and `aon_prepare_sleep()` sets RET as the very last step in
  `hbn_sleep()`, after every HBN RAM write (nothing may touch HBN RAM after it).
- **ADC calibration kept across HBN.** `bflb_adc_init()` calibrates once per reset (28.6 ms) and every
  wake is a reset; the cold boot's result is stored in aon_state and handed back through bflb_adc.c's
  globals: the first probe reading after a wake 31.2 -> 2.6 ms (tests/test021).
- **Wake sources:**
  - leak line on ACOMP1, trip at 1.10 V (vio_sel 22, test034 2026-10-31: between a pressed wet towel and a dried salt film; the scaling factor has no effect, tests/test034);
  - USB plug-in via PGOOD on ACOMP0;
  - the RTC.
- **The BL616 does not judge.** It keeps no memory of what was reported: a probe reading wet or
  humidity at or above 85 %RH at any wake starts a K230 session, every time, and the values
  ride in `WAKE`. The K230 decides leak or no leak and how long to sleep. The only state the
  BL616 keeps is the failed-boot count (for the retry back-off) and the USB-exit flag.
- **USB mode.** On USB power the full firmware stays awake (60 s check-ins, 5.3.1) with the K230 on the whole
  time (5.3.11); it has no BLE.
  Provisioning over BLE is the setup firmware's (5.3, 5.3.1). The phone side is the Android app in
  [android/](android/README.md): SSID and password on one screen. Before it stores them the BL616
  checks them itself: it joins, gets an address, reaches a well-known internet URL and then the
  LEAKCAM API (the presence server answers a check-in: the end goal, 5.3.1), and the app shows
  which step failed. Unplugging returns it to the battery schedule.
- **No recovery of its own.** A stopped heartbeat means the session is over, whatever the
  reason: the BL616 cuts the power (300 ms discharge wait included) and schedules the next wake.
- **Console on USB CDC.** It requires the SDK shell, FreeRTOS and CherryUSB CDC-ACM. If any of
  these is missing, Kconfig drops the option silently and the console lands on the K230 link
  pins. Check `CONFIG_BSP_CONSOLE_USB_CDC` in the generated config.

### 5.3 BLE: Wi-Fi credentials only, in the setup firmware only

- **The full firmware has no BLE at all (user, 2026-11-02):** no BLE stack, controller or advertising windows. Each
  time BLE is needed (no network stored, presence lost, a phone asks for setup) the board switches to the setup
  firmware (5.3.1). The full firmware gets simpler: its Wi-Fi is only the NetHub bridge and the check-in, no BLE
  coexistence, no credential check during a K230 session, and the BLE controller's 32 KB exchange RAM goes back to
  Wi-Fi.

- **One GATT service:** SSID, passphrase, commit and (since 2026-12-15) the server's address (write only, 5.3.34),
  and STATUS (read and notify: the check's progress and result).
- **Authenticated link: LE Secure Connections passkey entry (user, 2026-11-01).** Each board holds its
  own 6-digit PIN, pre-stored when its firmware is flashed (`make flash` runs provision_pin.py); only
  the flashing host and the presence server know how it is derived, and the app asks the server for it
  right before pairing and enters it itself. Just Works is refused, so a phone without the app cannot
  pair. The setup firmware advertises from its start, every 2 s asleep in between, every 100 ms while awake on USB
  power or after a phone's wake (5.3.1, test106 2026-11-02). The SDK's
  profile for our controller library needs `sdk_patch.py` for Secure Connections at all;
  `CONFIG_BT_FIXED_PASSKEY=y` for the PIN.
  Threats, findings and open items: [SECURITY.txt](SECURITY.txt).
- **A phone that does not pair is dropped (user, 2026-11-04):** any phone in range can open a link to a connectable
  board, so one that has not paired with the PIN 10 s after it connected is disconnected, and one whose pairing fails
  at once; a neighbour cannot hold the board's one connection (ble_pairing.c auth_task_fn; tests/test040 step 2).
- **Stored in easyflash** (`wifi_ssid`, `wifi_psk`), and nothing else.
- **No pairings kept (user, 2026-10-29).** No bond keys in flash (`CONFIG_BT_SETTINGS` off): every
  setup pairs anew; after a reset or sleep the board has forgotten the phone. Nothing to
  steal or wipe; the credentials are written once per installation. The app removes the phone's old
  bond itself before every send and pairs anew (2026-10-30); only a phone that refuses the removal
  gets the request to Forget the board by hand (`err_unpair`).
- **No other BLE features:** no shell, OAD or device status. Everything else goes over Wi-Fi. The one addition
  (use case 2, user 2026-11-01): the advertisement carries the device ID (manufacturer data, company 0xFFFF: the
  BL616's factory MAC, device_id.c), so the app tells a LEAKCAM it set up before from a new one; the same ID is the USB
  serial number and goes with every server check-in (tests/test111).
- **No K230 during BLE.** The setup firmware never starts the K230, so a BLE check never competes with a session
  (the full firmware's former "BLE first" rule and the session restart on new credentials, tests/test040 step 8, are
  gone with its BLE). Credentials checked and stored -> the switch to the full firmware, which joins them.
- **Switching networks never waits on the old one.** After a failed join (a network that is gone, a
  changed router password) the Wi-Fi supplicant keeps retrying, and a connect sent into those
  retries never returns. Every join and every check first leaves until the supplicant is idle
  (`wifi_link_sta_leave()`: disconnect each second, at most 10 s). The new network is joined 2.2-2.5 s
  after the store following a missing network, 5.1 s following a changed password (test040).
- **BLE start keeps USB alive.** The SDK's BLE controller resets the PDS block when it starts (weak
  hook `btblecontroller_software_pds_reset`); the BL616's USB PHY is controlled from PDS. A/B on
  the test firmware (tests/test040, 2026-10-29): with the SDK's reset the USB device dropped at
  `pt_ble on` and never came back (EN needed); with `ble_pairing.c`'s empty hook BLE started dozens
  of times in runs 12 and 13 with USB kept. The empty hook stays; BLE sleep in PDS works without it (test120).
- **Wi-Fi RAM.** The BLE controller library keeps 32 KB of the 160 KB Wi-Fi RAM as exchange memory and lpfw 30 KB:
  both only in the setup firmware, which has no NetHub. The full firmware's 26 NetHub buffers no longer share it
  with BLE (its 6 KB own lwIP heap, `lwipopts_user.h`, tests/test040, can grow).

### 5.3.1 Two firmwares: setup (no presence, BLE in low power) and full (user, 2026-11-01)

The BL616 runs one of two firmwares, each an image in its own flash slot. **All setup activity runs in the setup
firmware, the normal product run in the full firmware** (user, 2026-11-02): BLE and the USB cable setup are the setup
firmware's; check-ins, K230 sessions, leak alarms and uploads the full firmware's. The setup firmware is there so the
app can always reach a board that is not online.

| | Setup firmware (firmware/bl616_setup) | Full firmware (firmware/bl616_full) |
|---|---|---|
| Runs while | setup: no network stored, the last check-in failed, or the app asked for setup | the normal run: presence works (on battery or USB power) |
| BLE | advertising every 2 s while the chip sleeps in PDS (100 ms while awake); a phone sets the Wi-Fi | **none** (user, 2026-11-02): every BLE need switches to the setup firmware |
| Wi-Fi | only the credential check after a phone sends a network (BLE or cable) | check-ins, the K230's bridge (NetHub), the remote network change (5.3.2: over the server, needs presence) |
| K230 | on the whole time while USB power is in (the cable relay + the leak job, 5.3.11), never on battery | on with USB power (5.3.11); on battery for each leak check (5.3.12) |

**Switching (slot switch: mark the other slot active and reset, ~1 s):**
- Full -> setup, **each time BLE is needed** (user, 2026-11-02):
  - the first failed check-in, or no network stored (tests/test117);
  - a phone asks for setup through the server (the app's "set up again" on a board online, test119): the check-in
    answer says so and the full firmware switches.
- Setup -> full:
  - USB-C 1 plugged in (PGOOD wakes the chip from PDS, tests/test121) **and the stored network passes the check up
    to the API** (user, 2026-11-02): the setup firmware runs the network check on the stored network first, and only
    a pass switches to the full firmware (on USB power: 60 s check-ins, K230 sessions). No network stored, or the check
    fails at any step: it stays in the setup firmware (setup is needed), awake while on USB power, offers BLE and the
    cable setup, and reports the failed step (BLE STATUS, the cable, the console).
  - New credentials saved over BLE or the cable: they are stored only after the same check passed up to the API.

  **The network check's end goal is the API reachable** (user, 2026-11-02): join -> address (DHCP) -> internet (the
  well-known URL, generate_204) -> **API** (a check-in answered by the presence server, server/). The internet step
  stays so a failure names the right cause: no internet (the network's fault) or API not reachable (the server's, or
  a network that blocks it). wifi_check.c already runs with a target (presence.c's check-in uses the server); the
  credential check gets the API as its last step and STATUS a new failure "API not reachable". Code, BLE STATUS and
  app: to do (tests/test040 and test106 re-prove it).
  - Every 6 h, for a retry (tests/test125): the full firmware tries its normal check-in. Reached: presence is back
    and it stays. Not reached: back to the setup firmware at once. The setup firmware has no check-in of its own.
- Partition-table writes: two per 6 h retry, 8 a day, ~3000 a year, far inside the flash's endurance.

**Setup over the USB cable is the setup firmware's too** (user, 2026-11-02; tests/test113). On rev 1, USB-C 1 is the
K230's USB0, so the setup firmware powers the K230 (the one product program, 5.3.8: its relay) whenever USB power is
in (5.3.11): phone (OTG) -> K230 USB0 (CDC ACM) -> link UART -> the setup firmware's provisioning (the same
operations and STATUS as over BLE, the same PIN). No NetHub: the K230 goes off with the cable's pull or the switch to
the full firmware after the credentials are saved (the full firmware then powers it again on USB). The setup firmware gains k230_power.c and the link UART framing
(k230_link.h); its RAM has room (no NetHub). Rev 2 option (bugs/v2.txt): the BL616's own USB on USB-C 1, no K230.
A configured board set up again over the cable: the app sends `PIN` + `SETUP` to the full firmware over the cable
(5.3.4: `ID` ends in `full`), it switches to the setup firmware, and the app goes on there.

**Check-in intervals (full firmware, 5.3.12):** the server gives the check-in interval (`"checkin"`, default 60 min)
and the leak check interval (`"leakcheck"`, default 24 h) in each check-in's answer, per device adjustable at runtime
(~0.036 mAh per check-in). The server judges a board offline after three of its intervals missed. Plugging or
unplugging USB checks in at once. What rides on the check-in waits for it, up to one interval: a phone's wake through
the server (test119) and a remote Wi-Fi change (5.3.2). A leak (a camera changed, a wet probe) and the battery-low
notice (test122) check in at once.

**Setup firmware: only what setup mode needs** (firmware/bl616_setup/README.md):
- BLE provisioning: the same ble_pairing.c and wifi_check.c as the full firmware. Its Wi-Fi is the BL616's own station
  (wifi_setup.c, the wifi_link.h interface without the bridge).
- Low power: the SDK's low-power firmware (lpfw, `CONFIG_LPAPP`, from examples/pmu/wl_ble_lp), PDS between
  advertisements, the RC32K with the SDK's auto calibration (no Y3 needed).
- A phone connecting keeps the chip awake (pairing, check, save); when the phone leaves it sleeps again.
- The USB cable setup: the K230 powered with the relay image only while a phone is plugged in (k230_power.c, the
  link UART; tests/test113, to come).
- The watchdog, the crash recorder, the USB console (`isp` for flashing).

**Why two images, not one:** the low-power firmware takes 30 KB of the Wi-Fi RAM (lpfw_share), which does not fit next
to NetHub (bl616_powertest + `CONFIG_LPAPP`: ram_wifi over by 30144 bytes).

**Slots:** the SDK's partition table as it is: boot2's FW entry with slot 0 (full, 2 MB at 0x10000) and slot 1
(setup, 1.41 MB at 0x210000); both images ~1.3 MB. The SDK's mfg partition overlaps slot 1; nothing writes it. The
switch (firmware/bl616_common/slot.c, `slot switch`) flips the FW entry's active index into the other partition-table copy
with a higher age and resets. Flashing writes both copies (firmware/bl616_common/host.mk; `SLOT1_BIN=` adds the setup image):
after a switch the newer copy otherwise still names the other slot. Shared by both images: the settings in easyflash
(credentials, PIN, clock source), the crash record at one fixed address, the watchdog and `isp`.

**One product version for both images** (user, 2026-11-02): firmware/VERSION; each build stamps it with the git
commit (and the build time on a tree with uncommitted changes) as "leakcam-build <image> <version>", printed at boot
and by `slot`. The full firmware's `make flash` writes the pair (the setup image into slot 1) and refuses two images
of different versions or commits. The crash record keeps the image and version that wrote it: the other image may be
the one that reads it after a switch, and decoded with the wrong ELF the addresses name wrong but plausible code
(tests/test126); every flashed ELF is kept by its build (~/.cache/leakcam-elf), and crash_decode.py picks it. OTA writes the
inactive image and checks it before switching (no A/B fallback); the ROM's USB ISP stays the recovery. The switch
alone, both ways: tests/test126.

**Rules for the setup firmware's sleep** (tests/test120; skill bl616-ble-low-power):
- **Never enter the low-power sleep path while BLE is up but idle** (no advertising, no connection). The SDK asks the
  BLE controller for its next deadline before any veto. With none, the BLE core went to sleep for good, and after any
  software reset (reboot, ISP, watchdog, POR or system reset) its init hung forever. Only the EN pin cleared it, which
  a board in a pipe cannot get. The idle hook checks `ble_pairing_sleep_ok()` first.
- The BLE controller's PDS reset stays off (it drops USB); BLE sleep works without it.
- The low-power board init gates the USB and watchdog clocks: the firmware enables them, and again after each wake.
- USB is detached once for the whole sleep, not around each advertising wake. The watchdog's feeding holds while
  asleep; each wake restarts its counter, so an app hung while awake is still reset.
- Measured on rev 1 at 2 s advertising: 99.4 % of the time in PDS, ~12 ms awake per advertisement; the phone finds the
  sleeping board 10/10, median 1.1 s, max 3.7 s. The battery current is measured on the next assembled board (the
  vendor's 428 uA until then). At 2 s the phone's 5 s connect limit runs out now and then: a setup on battery takes
  16-23 s at times, without a dialog (test106, 2026-11-02; user: 2 s kept).

**The battery's lowest voltage: the cell's protection board, ~2.4 V** (user decision; bug-004, accepted):
- The 503450 cell (34 x 50 x 5 mm, 1000 mAh) has a built-in protection board (EXTERNAL_PARTS.md; typically a DW01-type
  IC with an 8205 dual FET). It cuts discharge at ~2.4 V and lets charging back in.
- The BQ24072 has no battery undervoltage cutoff (datasheet SLUS810K: its UVLO is on IN, the USB input; on battery
  OUT is connected to VBAT, with only a short-circuit trip).
- When the cell is cut, 3V3_SLEEP collapses; the BL616's brown-out (enabled by the SDK's startup: 2.40 V, reset) keeps
  the chip from running erratically on the way down. The next USB plug recharges it (precharge below ~3 V).
- **The BL616 works down to 2.0 V on the battery plug:** its 3.3 V comes from the buck-boost U5 (TPS63802), which
  held 3V3_SLEEP at 3.34 V while the board checked in over Wi-Fi at 2.3, 2.2, 2.1 and 2.0 V; at 1.9 V it was silent
  (measured 2026-12-13 on the cat-feeder's V1 board, the same BL616 + U5 TPS63802 circuit, a bench supply on short leads in place of the cell, no USB power (cat-feeder bugs/bug-001, tests/test021); not repeated on a LEAKCAM board; whether it reset at 1.9 V or only could not send, and the way back up,
  were not measured). So the cell's protection (~2.4 V) cuts while the BL616 still runs, and the BL616's brown-out
  only acts in the collapse after that cut.
- So the BL616 needs no battery reading (no divider, not in rev 2 either), and the setup firmware has no cutoff of its
  own. A board that waits out its whole charge goes to ~2.4 V, which costs the cell some cycle life.
- To confirm on the next assembled board: test038 step 7 (where the drain really stops) and test124 (the BL616's
  brown-out alone).

**Battery low: reported, nothing stops** (user 2026-12-09: "remove this mechanism", "let it just run, absence of
presence will send notification to user"; tests/test122):
- The board never stops, locks out or shuts itself down for its battery, and no such rule may be added. It runs until
  the cell's protection cuts it (above); the user learns of a flat cell from the reported level and from the missing
  check-ins (the server's offline state).
- The battery divider is only on the K230 side (R59/R61 through Q1, on the K230's rail): nothing while the board
  sleeps. Every session reads VBAT (ADC_1) and reports it (WAKE's ACK, `;b=` on every frame, 5.3.9); the BL616 keeps
  the last reading in HBN RAM and sends it with every check-in, the BLE advertisement and the cable status.
- The app shows the level (BatteryIcon, red at 15 % and below). A low-battery notice to the phone is test122's plan.
- Earlier plan (2026-11-01, never built): a 3.10 V cut of the K230 and a USB-only lockout; its bench run is in
  tests/test038/HISTORY.md.

**Built (2026-11-02):** the full firmware has no BLE: no network stored, a failed check-in or "ble":1 switch it to the
setup firmware, with the reason in easyflash (`setup_why`: "lost", "unused", "ota", "wake" = the app's SETUP line over
the cable). The setup firmware reads and deletes it at its start and goes back every 6 h while a network is stored
(firmware/bl616_setup/switch_to_full.c); never while a phone is connected over BLE or has given its PIN on the cable
(the old network is still stored: the switch would end the phone's setup in a reset). Coming from the full firmware with USB power in is not a plug: no
hand-over check then. To prove on the board: tests/test117, test119, test125.

**The BLE core wedge is detected and recorded (user, 2026-11-09):** the BL616's BLE core can be left asleep so that
it never advertises again - only the EN pin or a power loss clears it (skill bl616-ble-low-power 5; 2026-11-08 a whole
day of "not found" on the cell, cause still open). The setup firmware watches for both forms and writes them into the
retained event log (evlog, 5.2) so they are read after the next plug: **parked** - asleep, advertising per the host,
but no BLE wake for 30 s (every advertisement wakes the chip; each sleep window's end logs how many came);
**init spin** - the BLE start not done within 5 s. With each it dumps the core's registers (DEEPSLCNTL, 0x28000100
whose bit 31 sticks, PDS_CTL/4/5) into the evlog, also at boot and at each sleep's start and end; `blecore` shows them
live. Every test refuses a wedged board and fails a run that leaves one (tools/test-runner phone.wedge()); tests/test139
plugs and unplugs at every timing the relay box can make: no wedge so far. To add once the trigger is known: the
recovery (none by software today).

**Tests:** test120 (BLE in low power alone), test121 (USB plug wake), test125 (the 6 h retry and the whole
full -> setup -> full cycle), test122 (battery low notice), test124 (BL616 brown-out), test038 (the discharge to the cell's protection); in
setup mode: test116 (BLE only), test113 (USB only, in the full firmware), test117 (presence lost -> setup),
test106/test111 (the app's setup and list).

### 5.3.2 Changing the Wi-Fi network remotely, with fallback (user, 2026-11-01; tests/test123)

The user can move a working board to another network from the app, without going to it (a second network nearby).
The change goes through the presence server and the board's own check-in, so it needs presence (operational mode):

- **The app** sends the new SSID and passphrase for the device to the server; the server holds it as a pending change
  with the app's attempt id.
- **The board** gets it in the answer to its next check-in (the check-in interval, or at once when the phone wakes it
  through the server, test119), and runs the same credential check as over BLE (wifi_check.c: join, address, then a
  check-in at the server over the new network) with a **15 s budget**.
  - Works: the new network is stored, the old one kept as `wifi_*_prev`; the result (attempt id, saved) goes with
    that check-in.
  - Fails or 15 s pass: back to the previous network (stored, still the current one), a check-in there with the
    result (attempt id, the failure: wrong password, network not seen, no address, no internet, API not reachable);
    nothing stored.
  - Lost in between (power, reset): the stored network is still the old one, so the board comes back on it; the app
    reads the result by attempt id, or "not done" (the same reconciled state as BLE's STATUS, test110).
- **The app** shows the outcome by attempt id: moved, or kept on the old network with the reason.
- During a K230 session the change waits for the session's end (the bridge's association is the session's).
- **Open (security, SECURITY.txt):** the passphrase must not cross the board's plain-HTTP check-in or rest at the
  server in clear: encrypt it with a per-device key derived like the pairing PIN (the server and the flashing host
  hold the secret), and the server drops it once delivered. And a remote change needs the app authorized for that
  device (today the device ID alone would do), or anyone knowing an ID could move a board onto their own network.

### 5.3.3 Crash records go to the server over Wi-Fi (user, 2026-11-02; tests/test128)

A crash record (crash_rec.c: kind, task, registers, backtrace, the build that wrote it) is kept in HBN RAM until the
server has it. It is sent **over Wi-Fi only, as soon as Wi-Fi reaches the LEAKCAM API**, by whichever firmware gets
there first: the full firmware with its next check-in (at boot it checks in at once when a record is kept, not after
a 24 h battery interval), the setup firmware with its network check's API step (a BLE setup, the USB hand-over).
Not over BLE or USB: the console still prints it at boot and with `crash`, as today.
- **State, not events:** the record carries its build and count; the server stores it per device, keyed by the
  whole record text (the count starts at 1 again after every send, so (build, count) is no key), so a resend is
  harmless. The board clears the record only after the server's answer; a lost answer only sends it again next time.
- **A new crash before the old one was sent** overwrites it (one record, the count tells how many were lost).
- **Server:** POST /v1/devices/{id}/crash (a url-encoded form: build, count, kind, task, registers, up to 16 backtrace
  words; the server rebuilds the text `crash` prints); GET
  /v1/devices/{id}/crashes for the bench and later the app; the host decodes with the kept ELF of that build
  (crash_decode.py, ~/.cache/leakcam-elf). The record holds no secrets (no credentials, no PIN).
- **Cost:** one extra HTTP request per crash, nothing when there is none.
- **The K230 too** (user, 2026-11-05; skill leakcam-product-firmware section 0): the K230 product programs get the
  same recorder (kind, thread, registers, backtrace, build) in memory that survives its reset, sent to the same
  endpoint the next time the K230 runs a session with Wi-Fi up. To build; until then a K230 fault shows only on its
  console.
- **Fail fast:** a fatal error on either chip ends the program or resets the chip at once, with one log line naming
  it and the record written; no silent retries (product application standard). A K230 failure ends in power off: its
  heartbeat stops and the BL616 cuts the rails 2 s later and logs it (user, 2026-11-05: battery).
- **Every failed allocation is fatal (DECIDED, user, 2026-11-19: "always fail fast on any failed allocation",
  "allocation should exit, we cannot do much and staying will be worse", "fatal errors leave crash recorder
  record"):** on the K230 every allocation of the program goes through link wraps (firmware/k230_app/common/alloc.c):
  malloc / calloc / realloc / memalign / aligned_alloc / posix_memalign, MPP's kd_mpi_sys_mmap(_cached),
  kd_mpi_sys_mmz_alloc(_cached), kd_mpi_vb_create_pool; ours, Canaan's libraries' and libc's
  own. A failure prints `leakcam: FATAL: out of memory: <call>(<size>) from <caller>` and the program ends; the BL616
  keeps that line in its crash record (k230_session.c crash_rec_k230; 72 characters, the FATAL texts are kept
  under that), sent to the server with the next check-in.
  No caller ever sees NULL: a shortage used to come out elsewhere (the JPEG encoder out of pages, then a camera with
  "no frame", tests/test147; checks without pictures, tests/test160). Not an allocation: kd_mpi_vb_get_block from a
  pool already made is the ISP's per-frame flow control (all blocks busy: the frame skipped); wrapped, it ended every
  check (test161, 2026-11-19).
- **No camera reopen inside one program run (DECIDED, user, 2026-11-19: "lets just exit program", "record as
  decided"):** a failed grab (no frame in time, a focus session's camera failing) ends the program with a FATAL line
  (job.c), never closes and opens the cameras again: each reopen lost ~4.3 KB of the kernel heap inside RT-Smart's
  objects for Canaan's locks (futexes and mutexes, freed only when the program exits) and broke it up; after 7-12
  reopens no JPEG memory, no threads (tests/test160). The program's end frees them all.
- **A leak check under way is asked again once** after the K230 ended with a FATAL (bl616_full/leak_check.c): at
  once, on a fresh K230 (a fresh kernel heap); a second failure fails the check (its time cap). Tested by the K230
  test tokens `grabfail` and `nomem` (job.c), tests/test161.

### 5.3.4 The setup channel and the app's link icons (user, 2026-11-04)

- **Screens (user, 2026-11-07):**
  - **LEAKCAMs** (the status screen): this phone's boards as the server sees them, no Bluetooth or cable search;
    actions Take photo / Take video, the rare ones (Change Wi-Fi, Delete) in the three dots; the status text always
    says the next check-in, in the phone's time zone; under it the board's pending list (5.3.13).
  - **LEAKCAM setup, for new devices only:** keeps looking over BLE and on the USB cable at once (no Find button):
    a board on the cable is added and picked as soon as it answers (USB first), boards over BLE as they advertise,
    the list adjusted on the fly; the texts offer both ways (plug it in, or bring it near); after Done it goes on for
    the next board. **A board already set up from this phone is never listed** (user 2026-11-07); the rows show the
    serial only and the Wi-Fi fields start blank. The PIN's fetch makes the phone a user of the board; a setup that
    fails takes that back (DELETE, as Delete does), so the board stays new and in Setup for the retry after a wrong
    password (test113, 2026-11-08) - not when the link was lost after the commit (the board may finish by itself).
  - **Change Wi-Fi:** only the network for one of mine, sent through the server for its next check-in (5.3.13);
    no search. It shows the network the board is on (not secret) and the password as dots; the same network sent
    without its password is refused (the app cannot send the stored one back).
  - The usual three-lines menu next to the title switches the screens (LEAKCAMs, Setup); with no board yet only
    Setup. An empty LEAKCAMs list opens the setup at once, so does a LEAKCAM plugged in.
- **Design principle: the action row and the status block (user, 2026-11-07).** Every screen is built the same
  way: content (list, fields), then the **action row** (one-line buttons, the rare actions in the three dots at its
  end), then right under it the **status block** (res/layout/status_block.xml, StatusBlock.kt): a spinner line
  saying what happens now (looking, sending; gone when nothing runs), then the message (what to do, what happened;
  red background for a problem). What changes size (the message, a list that fills while looking, the pending list)
  sits below the action row, so the buttons never move. **The setup screen** (user, 2026-11-08: "device listed still
  under the status, why not below the button"): the found boards right under the button, the status block at the very
  bottom. **Done -> the LEAKCAMs screen** at once, the board picked, "Done. ..." in its status (user,
  2026-11-08). **Notifications off: always said on the LEAKCAMs screen** in red with a "Turn on notifications" link to
  the app's notification settings until they are allowed (user, 2026-11-08: without them a leak reaches no one).
  **One setup at a time, the nearest board** (user, 2026-11-08: "once
  LEAKCAM is found, stop spinner", "take strongest signal"): the list shows one board, the strongest signal among the
  new ones (a board 6 dB stronger replaces it before a send; the cable's board always wins); "Looking..." stops once
  it is found (the scan goes on quietly for its live icons) and comes back if it goes. **Status texts are compact and essential** (user, 2026-11-08: "so huge status text"): one or two short
  sentences, what happened and what to do; no explanations a person does not need right now.
- **A denied permission comes with a way back (user, 2026-11-08):** the status text says what the permission is for and
  ends in an "Open settings" link to the app's page in Android's settings (after "don't allow" Android may not ask
  again); back from the settings the app goes on by itself. Bluetooth (Nearby devices) and the leak alert's
  notifications both; a denied notification request is not repeated.
- **Redraw only on change (user, 2026-11-08):** a view is redrawn only when what it shows changes, a live value
  (signal bars, battery) at most once a second; never per BLE advertisement or timer tick. A screen that never goes
  idle wastes battery and stalled the UI tests 17 s per lookup (test106).
- **Every user-facing step well under 15 s, with a spinner (user, 2026-11-07):** a person closes the app after 15 s of
  waiting. Find, wake, pair, save, the switch to the setup firmware, change Wi-Fi and delete each end well under 15 s
  (target 10 s) and show a spinning icon and a line saying what happens while they run; a test measuring one above
  15 s fails. The board's own periods (check-in, leak check) are not user-facing and keep their values (tests shorten
  them). **Exception: the setup of a board on battery** (user, 2026-11-08): the setup firmware sleeps between its 2 s
  adverts and the phone's first connects may time out (GATT 133, 5 s each), so it may take longer (17-26 s measured,
  test116); the spinner and the step line stay. The app tries 5 connects to a board on battery before it shows a
  failure, 3 on USB power (three timed out in a row, tests/test117 --battery 2026-11-20). On USB power the 15 s rule holds.
- **A set-up board's Wi-Fi changes only through the server (user, 2026-11-07):** no wake and no Bluetooth change for
  the person ("too complex for user"); the server's wake route and the board's switch on request are gone (test119
  retired). For Bluetooth the person deletes the board in the app: with no user left its next check-in switches it to
  the setup firmware, which advertises, and the setup screen lists it as a new device (5.3.5).
- **The most reliable channel that is there:** a USB link between the app and the board (the phone's USB-C to the
  board's USB-C 1 by cable, the phone the USB host; user 2026-11-04: the phone app, not a computer) -> the setup goes
  over USB; else over BLE; over Wi-Fi (5.3.2, through the server) only for a board
  that is already set up and moves to another network.
- **The app shows the link and the board's power** next to each board:
  - a USB icon (as the BLE icon) only while the app holds a USB link to the board - not for USB power alone;
  - a plug icon when the board has USB power but no USB link with the app;
  - a battery icon otherwise.
- **Signal strength as bars** (BLE and Wi-Fi), never the dB value on the screen; the dB value on a long press (the
  phone's "hover").
- Open, before the USB setup is built: the protocol over the USB link (a CDC port of its own, not the shell: no
  credentials on the console), the phone side (Android USB host, OTG; the permission dialog to keep to one,
  the fewest system dialogs).
- **A set-up board's Wi-Fi changed over the cable** (2026-11-07): the full firmware answers the cable too (5.3.11)
  but has no provisioning. Its `ID` answer ends in `full` (the setup firmware's in `setup`); the app then sends
  `PIN`, `SETUP` and waits through the switch (the K230's USB device goes and comes back with the setup firmware's
  relay), asks `ID` again and, on `setup`, sends the setup firmware's `PIN`, `SSID`, `PSK`, `SERVER` (5.3.34), `COMMIT` as for a new
  board. One press of Send for the user; the switch is the app's, not a screen.
- The board's USB power reaches the app in the BLE advertisement: the flags byte's bit 1 (bit 0: a network stored),
  read when advertising starts (an unplug restarts it; a plug-in switches to the full firmware).
- Tests: one case per rule (the channel picked with a USB link, without it, for a set-up board; each icon; bars and
  the long-press value).

### 5.3.5 A board nobody uses: setup mode and a daily leak check (user, 2026-11-04)

- **The server is the one source of truth; clients are views (user, 2026-11-04):** the app is only one way in, a web
  interface may follow. Users, their boards and every state live on the server; a client reads and changes them only
  through the server's API and keeps nothing of its own. The registered user is the client device (today the phone by
  its Android ID); a web client registers through the same API.
- **The server holds the list, the app none (user, 2026-11-04):** the app keeps no list of its own; it always asks the
  server for its boards (`GET /v1/devices`: since 2026-12-04 every board on the server, the same on every allowed
  phone - one server and name per home, user) and shows them with their presence. A setup registers the phone (below); nothing about the boards is stored on the phone.
- **Deleting a board puts it into the setup firmware (user, 2026-11-07)**, waiting for BLE (below): its next check-in
  is answered `410 Gone`. A board out of Wi-Fi never hears it; it is in the setup
  firmware already (presence lost, test117), and after the delete the setup screen lists it.
- **Deleting a board removes it for everyone (user 2026-12-04; until then this phone only):** the delete goes to the
  server (`DELETE /v1/devices/<id>`); every app shows the server's list again, without the board. It does not come back by itself; only a new setup brings it back.
- **Deleted (no user left):** when the board is deleted (or no phone has it any more), the server answers the board's
  check-in `410 Gone`. The full firmware then switches to the setup firmware (reason
  "unused"): ready to be set up again, and checks for leaks only rarely, every 24 h. The delete alone sends the board
  back to setup (since 2026-12-04 for any number of users; tests/test111).
- The parts, in build order:
  1. App: no stored list (devices.xml goes): the list is the server's `GET /v1/devices` (until 2026-12-04 `GET
     /v1/phones/<phone id>/devices`); a delete is `DELETE /v1/devices/<id>`, then the list read again (no server: nothing changes, the app says
     why). The phone id is the phone's Android ID (`Settings.Secure.ANDROID_ID`: one per phone and signing key, the
     same after a reinstall). The app's "rediscover" (a deleted board put back by itself) goes.
  2. Server: the registered phones (the users) of each board. A phone is registered when the server issues it the
     board's pairing PIN (`GET /v1/devices/<id>/pin?phone=<phone id>`: every setup asks for it),
     removed by its delete; none left -> `410 Gone` to the check-in. `GET /v1/devices/<id>` tells the number of phones
     ("phones"). No time zone is kept (user 2026-11-20; it was from 2026-11-16 to 2026-11-20).
  3. Full firmware: `410` -> switch_to_setup("unused").
  4. tests/test111 step 7: delete -> the board in the setup firmware within one check-in interval.
  5. Later (needs the K230 in the setup firmware): the 24 h leak check, and what a leak found then does with no one to
     tell.

### 5.3.6 A leak without presence: one record kept until it can be sent (user, 2026-11-04)

- **Leak detection runs in the full firmware whatever the presence:** the periodic leak check goes on while the
  server is out of reach (and in the "unused" setup mode, 5.3.5, every 24 h).
- **A leak found without presence is stored in flash, one record** (the newest; one data point is enough):
  - the trigger type (probe comparator, humidity, picture change, ...);
  - the humidity and the temperature (AHT20);
  - the probe voltage;
  - a picture reference id: the picture stays on the K230's storage, uploaded from there later.
- **Presence back -> the record goes out** with the first check-in (then the picture from the K230 by its id) and is
  deleted from flash only once the server confirmed it.
- **Presence does not flap:** it is lost only after several missed check-ins in a row (today three), not on one
  failed request; a short outage never starts the setup firmware or the offline path.
- Open, before it is built: the record's flash key and format (easyflash, fixed size), the K230's picture store and
  its id, the server field for the record.

### 5.3.7 Firmware upgrades over the air, from the server (user, 2026-11-05; tests/test130)

- **What:** the K230 image and the BL616 full firmware. The BL616 setup firmware is not upgradeable over the air: it
  changes only by wire (`make flash`).
- **Who starts it: the server, automatically.** The check-in answer names the newest version. A board on an older
  one downloads and installs it by itself: no prompt, no app, no user action.
- **Checksum verified:** the server gives each image's checksum. The board checks the written image against it before
  switching. A mismatch, a broken download or a power cut mid-write keeps the old firmware running, and the next
  check-in retries.
- **After the switch:** the board reports its new versions at its next check-in.
- **The BL616 full firmware: staged compressed, unpacked by the setup firmware** (user, 2026-11-06). The 4 MB flash has
  no room for a second full image (slot 0 2 MB = full 1.06 MB, slot 1 1.44 MB = setup 1.26 MB), and the old image must
  never be erased before the whole new one is on the board (a Wi-Fi loss mid-download would leave no full firmware: no
  leak detection). So: the full firmware, while it runs on, downloads the SDK build's `.xz` (0.58 MB, LZMA2 dict 32 KiB)
  into the free end of its own slot 0 and checks its SHA-256 by read-back; a failure changes nothing (the next check-in
  retries). Then it switches to the setup firmware with reason `ota`; the setup firmware checks the copy again, unpacks
  it over the old image (no network), checks the result's SHA-256 and switches back. A power cut restarts the unpack
  from the intact copy (`full_broken` blocks every other way back to slot 0 meanwhile). Image + copy = 1.6 MB of 2 MB:
  the full image can grow by ~260 kB (24 %) before an offer stops fitting; the board refuses one that does not fit and
  touches nothing. Server: `bl616_full.bin` (its version from its build tag) + `bl616_full.xz` in LEAKCAM_IMAGES.
- **The K230 image: A/B slots, the product program inside them** (user, 2026-11-06). The SPL already does the A/B
  part: `ota_meta` (256 KiB at 1 MiB) holds one 512-byte record per slot (A in the first half, B in the second:
  magic `OTAV`, version, CRC-32 of the record with its CRC field 0); the higher version boots, A on a tie; it checks
  the slot image's SHA-256 (its K230 firmware header, `none_sec.signature`) and boots the other slot when it fails.
  A slot (`opensbi_rtt_system.bin`, 1.5 MB of 20 MB) held only OpenSBI and the kernel, the program lived on `/sdcard`
  (UFFS, one copy): so **the product program moves into the kernel image's ROMFS** (CONFIG_RT_USING_DFS_ROMFS), and one
  slot = kernel + program, updated and rolled back together. `/sdcard` keeps data only (image history, ISP files,
  the model). The writer: the new image into the inactive slot, its SHA-256 checked by read-back, then that slot's
  `ota_meta` record with version = the active one's + 1, written last: a power cut before it leaves the old slot
  booting; a bad image is the SPL's fallback.
- **The pre-trained model: its own update, per device, the device ID in the API** (user, 2026-11-06; the file swap
  below proposed). The model (kmodel, several MB) changes
  on another schedule than the firmware and **can be optimised for each device** (its scene, its camera), so it is
  not in the image: the server keeps a model per device ID with a common default, and each board's check-in answer
  names its model's version, SHA-256 and size; the board fetches it with its ID in the path,
  `GET /v1/devices/{id}/model` (the server answers that device's model, else the default). On `/sdcard` as a file:
  written as `<name>.new`, its SHA-256 checked, then renamed over the current one with the previous kept as
  `<name>.old`; a model that does not load or fails its known-output check (skill k230-kpu) falls back to `.old` and
  is reported. Independent of the A/B slots: an image update keeps the model, a model update keeps the image.
- **The SPL never read `ota_meta` on NAND** (found 2026-11-06): Canaan's `k230_read_meta_block()` reads it from SD
  only and answers -1 on NAND, so both records were "invalid" and slot A always booted. install.sh patches the SPL to
  read the record's 512 bytes from NAND (its own erase block; a bad one = no record).
- **The K230 image's update, as built (2026-12-20; user: "do it as a priority, i dont want to hold cable"):**
  - **Who asks:** the K230 itself, at the end of every leak check, before the check's last `DONE` (the BL616 ends
    the Wi-Fi bridge with it): `GET /v1/images/k230_rtt` with `If-None-Match: "<the running image's SHA-256>"`
    (k230_app/main/ota.c). 304: current, ~50 ms. 200: the image streamed into the other slot. State, not an event: a
    missed update is found by the next check, and every board keeps itself current with no order from anybody.
  - **The writer** `/dev/otaslot` (drivers/ota_nand; not `/dev/ota`: Canaan's own components/ota has that name):
    the inactive slot by the SPL's rule, bad blocks skipped as the SPL skips them. `OTA_IOC_COMMIT` itself checks
    the slot before the record: the image's length against its K230 header and the payload read back with the
    SHA-256 the SPL will check; a slot that fails gets no record, so no caller can switch to an image the SPL
    refuses. `OTA_IOC_RUNNING`: the running image (the slot the records named when the kernel started) and the one
    the next power-up boots; while they differ no write is taken (the other slot is the running one).
  - **The switch:** only a power-up boots the new slot. On battery the session ends anyway. On USB power the K230
    asks with the link frame `RESTART,image` after its `DONE`; the BL616 (usb_full.c) cuts the rails and starts it
    again at once, with no failure record; not during a capture (the K230 asks again after its next check: the
    pending slot is state).
  - **The program** is in the slot's ROMFS (`/app/leakcam`), so kernel and program change and roll back together.
  - **Server:** `k230_rtt.bin` in LEAKCAM_IMAGES is the SDK build's `images/opensbi/opensbi_rtt_system.bin` (5.9 MB);
    its ETag is the SHA-256 in its K230 header.
  - **Open:** a new image whose program fails before its check ends cannot update itself again (the SPL only falls
    back on a bad checksum): it needs the cable. A slot the SPL refused is not told apart from the running one.
- The model's own update (`GET /v1/devices/{id}/model`) was retired with 5.3.30: no model goes to the board.

### 5.3.8 One K230 product program, the same on every power-up (user, 2026-11-05, revised 2026-11-06; tests/test113)

**Since 5.3.30 (decided 2026-11-17): the leak job takes and uploads the pictures and waits for the server's answer; it compares nothing.**

- **One image, one behaviour.** The K230 boots the same product image every time; its product program starts at boot
  (`RTT_AUTO_EXEC_CMD`) and **knows nothing of the BL616's firmwares or why it was powered** (user, 2026-11-06). It says
  READY and takes the WAKE's data (the wall clock, the AHT20 sample, the probe voltage, the last battery: 5.4,
  k230_link.h); the reasons in WAKE are logged, nothing more.
- **Two things run at once, every time:** the **USB relay**, a service that always runs (USB-C 1 CDC ACM <-> the link:
  every line both ways), and the **leak detection** (the job, not built yet), in parallel.
- **The BL616 gives everything its meaning:** the cable's lines (the setup firmware's provisioning, usb_setup.c; the
  full firmware's ID / PIN / SETUP, usb_full.c: the app reaches the board over the cable in either firmware and can
  ask the full firmware for the setup firmware) and the power (5.3.11: on USB the K230 stays on; on battery the BL616
  cuts it once the job is done).
- **The product kernel carries the USB device** (CherryUSB, CDC ACM on USB0); the phone lists it 1.41 s after the K230
  starts (tests/test044).
- **The switch between the firmwares** is a BL616 reboot: the session ends first (counted, 5.3.10), the other
  firmware powers the K230 again (one K230 boot, ~0.9 s).

### 5.3.9 The battery level on every channel to the phone (user, 2026-11-06; tests/test046, test131)

- **Measured by the K230** (the only battery input: VBAT/3 through R59/R61 on ADC_1, switched by the K230's 3V3;
  tests/test023: a mean of 64 conversions, calibrated full scale 5329 mV, within +-10 mV of a meter). The product
  program reads it at its start and **attaches it to every frame it sends** as `;b=<mV>` (k230_link.h), ACKs too.
- **A periodic `STATUS,<uptime s>,<version>,<die x10>,<heap free>,<heap min free>,<pages free B>`** every 60 s, at
  the relay's start and when the BL616 asks (`STATUS`, the unplug): the battery read again and carried as the
  attribute, so a long or quiet session stays current; the BL616 logs it (`k230: STATUS ...`) and keeps it for the
  check-in (5.3.10). No mode field: the K230 runs the same program every time (5.3.8).
- **Kept by the BL616** (bl616_common/battery.c) in HBN RAM (`.hbn_noinit.battery`; the sections are sorted by name
  so both firmwares put it at the same address): survives sleep, resets and the switch between the firmwares; lost
  only with the battery. `battery` on the console prints it.
- **On USB power the ADC reads the charger's output rail (~4.4 V), not the cell** (test023): such a reading is not
  kept; the last one on battery stays, and the board reports "charging" (USB power, PGOOD) instead. The BL616 has no
  CHG input from the BQ24072: charging = on USB power (the charger charges until the cell is full).
- **Reported on every channel** (the last reading on battery in mV, -1 none; USB power 0/1):
  - Wi-Fi: every check-in, `bat=<mV>&chg=<0|1>` in its form (5.3.10); the server keeps it with the check-in, `GET /v1/devices/{id}`
    answers `battery_mv` and `charging`.
  - BLE: the advertisement's manufacturer data, byte 10: the battery in 20 mV steps (0xFF none); USB power is the
    flags byte's bit 1 (as before).
  - USB cable: `ID <id> <stored> <battery mV> <usb power> <firmware>`.
- **The app** (BatteryIcon.kt) shows one battery icon per board, filled to the charge, **green with a lightning
  bolt while charging** (on USB power; the bolt since 2026-12-24), red at 15 % and below, grey otherwise; only the outline while no level is known. The percent is on the
  icon's tooltip (mouse hover, long press): "Battery 73 %", or on USB power "Charging (USB power) · 73 % when last on
  battery". The charge comes from the voltage by a 1-cell Li-ion curve (4.20 V = 100 %, 3.10 V = 0 % under
  load, where little charge is left; nothing stops there; the reading is under the K230's own ~200 mA load, a
  little below rest). The freshest channel
  wins: whichever told last (BLE and the cable live, the server as of the last check-in).

### 5.3.10 Every metric in every check-in (user, 2026-11-06; tests/test136)

Every check-in carries **all the metrics the board can give** (user: temperature and humidity over I2C, uptime, the
firmware versions, the probe voltage, "all metrics possible", and every extra the BL616 and the K230 can give). The
check-in is `POST /v1/poll?id=<id>` with a form (the earlier GET's query had no room: a request buffer of 768 B):

| Key | What | Source |
|---|---|---|
| `ssid`, `full`/`setup` | the network, the running image and its version | api.c |
| `bat`, `chg` | the battery (mV, -1 none), USB power | battery.c (5.3.9) |
| `t`, `rh` | the AHT20: 0.1 C, 0.1 %RH (rh -1 = no reading, t then 0) | I2C0 (IO28/IO29), read before the radio starts |
| `troom`, `rhroom`, `roomago`, `quiet` | the room's temperature and humidity (0.1 C, 0.1 %RH), read only after 3 h cool (5.3.15), s since it was taken (-1 = before this boot), s the board has been cool now; the first three left out until a room reading exists | climate.c (full firmware) |
| `probe` | the leak probe node, mV (1650 dry, below the probe threshold wet, 1100 by default; -1 none) | ADC channel 0 (IO20) |
| `thmv`, `thrh` | the leak thresholds in use: the probe's comparator reference (mV), the humidity alarm (%RH) (5.3.16) | thresholds.c |
| `tdie`, `vdd` | the BL616's die (0.1 C, -1000 none) and its supply (mV) | ADC TSEN, VBAT/2 channel |
| `up`, `boots`, `rst`, `crash` | BL616 uptime (s, this firmware), boots since the battery, the reset cause (GLB reset recorder bits, hex), the crash record's count | metrics.c, crash_rec.c |
| `free`, `minfree`, `blocks` | the BL616 heap: free, lowest since boot, live allocations | mem_stat.c |
| `rssi`, `ch`, `scan`, `join`, `dhcp`, `fails` | this check-in's AP (dBm at the scan, or the joined AP's own without a scan; channel), the time of each step (ms; `scan` ~20 ms when the remembered AP is joined, 5.3.34), failed check-ins before it | wifi_check.c |
| `sw`, `usbw`, `ks`, `kfail`, `kon` | since the last good check-in: firmware switches, USB plug wakes, K230 sessions, failed ones, the K230's rails-on time (ms) | metrics.c |
| `klast`, `kms`, `kago` | the last K230 session: ok 1 / failed 0 / none -1, its length (ms), s since its end | k230_session.c |
| `kver`, `kup`, `ktdie`, `kheap`, `kheapmin`, `kpages`, `ksago` | the K230's last STATUS: program version, uptime (s), die (0.1 C), kernel heap free and lowest free, free pages (B), s since (-1 = before this boot) | STATUS frame (k230_link.h) |

- **Sensors read fresh before every check-in** (metrics_sample(), ~70 ms; the ADC calibrates once per boot), before
  the radio starts: the AHT20's RC filter is there against the Wi-Fi bursts. The Wi-Fi figures are this run's: the
  form is written when the request goes out (wifi_check.c's `form` hook).
- **Kept in HBN RAM** (`.hbn_noinit.metrics`, both firmwares at the same address): boots, counters, the K230's last
  STATUS and session survive resets and the switch between the firmwares; lost only with the battery. The counters
  start again after a check-in the server answered; a failed check-in counts in `fails` and keeps them.
- **The K230's STATUS** (every 60 s, 5.3.9) now also carries the program's version (firmware/VERSION + the commit, as
  the BL616's), the die temperature (`/dev/ts`) and the kernel's memory (`/dev/sysstat`, a small LEAKCAM driver:
  the SDK's canmv_misc device has the same numbers but brings NTP, soft I2C and touch along).
- **Ages on the RTC** (2026-11-10): ages (`kago`, `ksago`, `jago`, `roomago`) are kept against the HBN RTC
  (rtc_clock.c), which runs through HBN sleep, every wake and every reset and stops only with the battery (as HBN RAM):
  ages across resets and firmware switches. The wall clock (the server's `X-Time`, 5.3.12) is kept the same way.
  `job` is the last leak check's DONE (5.3.12). `hbnw`: HBN wakes since the last good check-in (a wake is not a boot:
  `boots` counts resets and power-ons only).
- **Wake counters for wakes not built yet** (RTC, leak) join the form with those wakes; there is no field for
  an event that cannot happen.
- **The server** keeps the last check-in's metrics in `GET /v1/devices/{id}` (`metrics`, by these keys, integers as
  numbers) and appends every check-in to LEAKCAM_METRICS (one JSON line each: device, UTC time, image, version, battery,
  metrics) for the history. Unknown keys are dropped. `metrics` on the BL616 console prints the form as it would go.


### 5.3.11 On USB power the K230 runs all the time (user, 2026-11-06)

**Rule: whenever the setup or the full firmware sees USB power (PGOOD), the K230 is on, the whole time, until USB
power goes.** No battery budget applies on USB, and a running K230 has its program, its link and its battery reading
ready at once.

- **Both firmwares, indefinitely** (user: no time limit while USB power is there). The K230 runs the same program
  in either (5.3.8: the relay always, the leak detection in parallel); the session caps apply on battery only, the
  heartbeat watch stays (a failed session starts again 30 s after its end). A firmware switch on USB power ends the
  session first (counted, 5.3.10) and the other firmware starts it again.
- **The battery at once.** The K230's STATUS every 60 s keeps the server and the phone current (5.3.9). On USB the
  ADC reads the charger's rail, not the cell (test023): not kept, the board reports charging. **At the unplug** the
  K230 is already up: the BL616 asks `STATUS` (no new command: the same frame, asked now), the K230 reads the cell at
  once (no boot first) and its STATUS carries it; the BL616 keeps it, reports it on every channel, then switches the
  K230 off (usb_full.c, within 200 ms of PGOOD falling + the reading), and checks in at once (presence_now): the
  server and the app have the new level within seconds, not at the next battery interval (24 h). The plug checks
  in at once too (charging at the server and the app within seconds, not at the next 60 s check-in).
- **Tests.** test046 (the battery at the unplug, within one STATUS), test047 step 5 (the normal job on USB), test131
  (the app's level right after the unplug).
**Commands at once on USB power: the held check-in (user, 2026-12-20: "on USB power ... always using streaming
commands from HTTP from server", "it doesnt make sense to poll 1 minute", "on USB i want to have it long polling
instead of 1 min poll").**
A board on USB power does not wait for its next check-in to hear from the server: it sends the check-in with
`?wait=<s>`; the server holds the answer until there is something for the board (a capture asked for, a Wi-Fi
change, new intervals or thresholds, the wake mode, a new firmware, no user left) or the wait is over (at most 50 s,
the answer's `"hold"`), and the board checks in again 1 s after the answer. It is the same request and the same
answer as every check-in, so there is one protocol: the held answer carries only the settings, what waits is
delivered by the next check-in through the one path that delivers, and a lost answer or a dropped connection only
delays (state, not events). On battery nothing changes.
- **Server:** server/stream.go, stream_test.go.
- **LEAKCAM: the BL616 holds it itself** (bl616_full/presence.c, bl616_common/wifi_check.c `waiting`, tls_link.c
  `tls_link_hold`). On USB power the K230's bridge is up only for an upload (tests/test143: the bridge and the
  BL616's own TLS connection do not share the radio), so between uploads the radio is the BL616's: each held
  check-in is one join, one mTLS request held by the server, one leave. While it waits it asks every 0.5 s whether
  the radio is needed (a leak check, a capture, a check-in asked now, the cable pulled) and gives the connection up
  at once: that end is no failure. No answer 10 s after the hold's end is a failed check-in (a dead server must still
  count as missed). The first idea, the K230 holding the connection and passing the check-in through, was dropped:
  this needs no K230 code and is the same as the feeder's.
- **Cat feeder:** its BL616 owns the radio and holds the same way (not built yet).

**The K230's console over the check-in link (user, 2026-12-20: "forward console over long polling link", "i dont
want to hold cable").** Without the cable the K230's lines were out of reach and a fault showed only as the one FATAL
line of its crash record. The BL616's full firmware keeps the text it passes to the second USB port (the last 12 KB,
RAM, `bl616_full/klog.c`) and sends it after a check-in's answer on the same joined link, in pieces of 2 KB:
`POST /v1/devices/<id>/klog?o=<offset>` over mTLS, a piece done only on the server's 200. Text waiting and the K230
quiet for 2 s ends a held check-in, so it reaches the server about 2-5 s after it was printed. The server keeps it per
board (`klog-<id>.log` beside the crash file, each piece under a line with its time and offset, gaps and BL616
restarts marked, a piece sent twice kept once); the bench reads `GET /v1/devices/<id>/klog?tail=<bytes>`. Limits:
one radio, so nothing arrives while the K230's bridge has it (a capture's text comes right after the capture); lines
typed to the K230's shell go the other way since 2026-12-21 (the next paragraph); a BL616 reset loses what was not
sent. A capture whose K230 session ended
(a FATAL) is failed at once (`capture_session_ended`), not at its 120 s guard: until then the guard held every
check-in, and the console text with them, for 2 min after a K230 fault.

**The console over the check-in link (2026-12-21; user: the high level tests "to be able to run over wifi", the
bench's default is a charger on the relay box and no data cable).** The bench types a line through the server:
`POST /v1/devices/<id>/console` `{"cmd": a line for the BL616's shell | "k230": a line for the K230's console, "ms":
how long the BL616 keeps its own console's text, 100-300000}` (server/console.go). The order ends a held check-in and
rides in its answer (`"console":{"cmd"|"k230", "n", "ms"}`), given to one answer only: an order that resets the board
never comes back after the reset; a lost one shows as no `console <n>` line. The full firmware (`bl616_full/rcon.c`)
runs the line as if typed on the cable and, between `console <n>: ...` and `console <n>: end`, keeps everything its
own console prints in a second log (4 KB, `klog.c`), sent like the K230's: `POST .../blog?o=`. A window of 3 s or
less is waited out inside the check-in that brought the order, so its text goes back on that same link: about 2-5 s
for a command (measured 2026-12-21; 9.5 s before that, a check-in more). Longer windows run beside the check-ins, so
the radio is free for what the command starts (a leak check, a capture); only text printed outside a check-in asks
for a check-in of its own (a check-in's own lines, a join's ~2 KB, would start the next one without end). The server
counts both logs' bytes for reading on from a place: `GET .../klog?from=<n>` and `.../blog?from=<n>`, `X-End` = the
count now. The harness uses it by itself when no cable is there (`tools/power-bringup/board.py` `wifi()`): `bl()`,
`cmd()`, `k230()` and `bl_back()` work as over USB. Only the full firmware takes orders: the setup firmware, a
sleeping board, ISP and flashing need the cable. **Open: this is a test hook in the product firmware** (a line typed
by whoever reaches the server's plain port runs on the board): it is to be limited to bench builds or removed before
a release.

### 5.3.12 The full firmware on battery: HBN between events (user, 2026-11-07)

**Since 5.3.30 (decided 2026-11-17): a leak check uploads its pictures and gets its next wake in the answer, handed to the BL616 in `DONE` over the UART; `DONE`'s fields are upload results, not verdicts.**

- **Asleep in HBN between events** (36 uA, tests/test031), not in the setup firmware (BLE advertising 428-540 uA,
  ~6x the drain). The setup firmware stays for a board with no network, no presence or no user (5.3.1, 5.3.5).
- **Four events wake it:** the **leak check** once a day (RTC), a **presence check-in** every 60 min (RTC; the server
  may set another interval; user: within an hour is quick enough to answer a user's request, a video to record for
  example), a **wet probe** at once (ACOMP1 below 1.10 V, tests/test034), the **humidity reading** every 10 min (RTC,
  ~85 ms awake; 85 %RH or more starts a leak check with the reason `humid`, 5.3.15). USB power (ACOMP0) keeps it
  awake with the K230 on (5.3.11).
- **The leak check** is a K230 session with the WAKE reason `rtc`, `leak` or `humid`: the K230's job (5.3.8) captures both
  cameras and compares each with its history; it reports `DONE,<cam0>,<cam1>` (each `same`, `light`, `changed` or
  `new`). The BL616 keeps the result for the check-in, checks in at once when a camera changed or the probe is wet,
  and on battery cuts the K230's power. A K230 already running (on USB) gets `CHECK,<reason>` instead of a new
  session. Until the cameras arrive the K230 simulates them (a synthetic scene per camera; a scene file on
  /sdcard picks same, light or a new object).
- **The server drives both intervals** (user, 2026-11-07: adjusted at runtime): every check-in's answer carries
  `"checkin":<s>` (5 s - 1 h, default 3600) and `"leakcheck":<s>` (10 s - 7 days, default 86400); per device through
  `PUT /v1/devices/<id>/intervals` (server/README.md), the board takes them with its next check-in and keeps them
  across resets and firmware switches (HBN RAM, metrics.c): a reset with the server out of reach must not fall back to
  the 60 min default (test128, 2026-11-07).
- **The server drives the leak thresholds too** (user, 2026-11-10): the same answer carries `"probe_mv"` and
  `"humid"`; the board keeps them in flash (5.3.16).
- **Time without NTP** (user, 2026-11-07; TLS needs the date): every answer of the server carries `X-Time: <unix s>`,
  and the BL616 sets its wall clock from whatever exchange came last (wifi_check.c); every frame the BL616 sends the
  K230 carries it on (`;t=<unix s>`, k230_link.h), and the K230 sets its clock from it. **Either clock changes only when it
  is more than 5 s off** (user, 2026-11-07), so it is checked on every exchange but not stepped for small drift. The BL616's HBN RTC keeps it through the sleep, resets and firmware switches (wall_clock.c, HBN RAM); after a
  battery loss the first TLS connection trusts the pinned server key (test109), not the certificate's dates.
- **Design decision: the check-in (presence) over mTLS, dates ignored only on the first check without a clock**
  (user, 2026-11-10; SECURITY.txt 4, tests/test109). The chicken-and-egg (TLS checks dates, the date comes from the
  server over that TLS) is broken by the pin, not by dropping TLS:
  - **mTLS both ways:** the board proves itself with its own key and certificate (made at provisioning, kept in
    flash, never printed); the server checks the device certificate's dates with its own clock. Device certificates
    are long-lived (~20 years): the board never renews by its own idea of the date.
  - **The server's key is pinned** in the firmware (the current pin and the next, a rotation delivered by OTA before
    the old key retires). A key that does not match is refused whatever its dates.
  - **No clock (after a battery loss, a first boot): the first check ignores the certificate's dates** (mbedTLS: the
    expired / not-yet-valid flags cleared in the verify callback) and nothing else: the pin, the chain and the host
    name are checked as always. The `X-Time` of that verified answer sets the clock.
  - **With a clock (set from a verified answer, kept on the RTC in HBN RAM): the dates are checked** like any TLS
    client. A clock off by more than the 5 s rule is corrected by the next answer, never by the board.
  - **Time only from a verified answer:** `X-Time` is taken after the handshake succeeded, never from a plain or
    failed exchange; no plain-HTTP fallback.
  - **A floor:** until that first answer the clock reads not earlier than the firmware's build time (logs and crash
    records get a lower bound, marked unverified), never 1970.
  - Fit and cost (BL616 Wi-Fi RAM at 99.6 %, a handshake per hourly check-in: session resumption / a kept ticket) are
    test109 steps 1-2; the K230's TLS (RTMPS, the model) follows the same rule with the BL616's verified time.
  - **Built (2026-11-10):**
    - **PKI:** tools/pki/leakcam_pki.py (openssl): ONE CA (EC P-256, ECDSA-SHA256, 20 years) signs the server's
      certificate (CN/SAN `leakcam-server`, the Pi's IP) and every device's (CN = the device ID, clientAuth), all 20
      years; keys in .secrets/pki (outside git, 600), the CA key never leaves it.
    - **On the board, all in flash:** the CA certificate (`tls_ca`), the board's certificate (`tls_crt`) and key
      (`tls_key`), DER, written once by `make flash` (tools/power-bringup/provision_tls.py: `provision tls` in 48-byte
      hex chunks, length + CRC-32 checked before storing; only lengths/CRCs ever printed). The CA in flash is the
      trust anchor (no CA compiled in): a CA change is a re-provisioning.
    - **The client:** bl616_common/tls_link.c on mbedTLS 3.6 (the SDK's, hardware AES/SHA/P-256): TLS 1.3 with 1.2
      as the fallback, the server's name `leakcam-server` checked whatever the address, dates checked by our own
      verify callback against the wall clock (none while there is no clock), 4 KB records, the whole session on the
      heap and freed after each request. Every request to the API port (8443: the check-in, the crash record, the
      OTA image) goes through it; nothing goes plain to the server, and `X-Time` is taken only from it.
    - **The server:** server/mtls.go, a second listener on :8443 (TLS 1.2+, RequireAndVerifyClientCert with the CA);
      the boards' routes live only there, and a device certificate speaks only for its own ID (CN = `id`, else 403).
      The app and the K230 stay on the plain :8090 until their TLS (open: the phone's TLS to the same CA, the K230's
      uploads/model).
    - **Transport:** HTTP/1.1 over TLS 1.3 / TCP, one request per wake. **QUIC was tried and dropped (user,
      2026-11-10; all QUIC code removed 2026-11-12).** Measured on the board, same firmware and server, 10 rounds each:
      QUIC (picoquic + picotls on the SDK's hardware-backed mbedTLS) handshake 399/447/562 ms (min/avg/max), the request
      433-596 ms, session heap 28-33 KB; TLS 1.3 handshake 307/310/327 ms, ~330 ms with the request, 15.9 KB. QUIC also
      needed +223 KB of flash (a repartition for OTA) and has no way through networks that block UDP.
- **Budget (estimate):** sleep 0.86 + 24 check-ins x 0.036 + one leak check ~0.3 + self-discharge ~0.8 = ~2.85 mAh a
  day (the 144 humidity readings add ~0.02): ~0.9 years on one cell, ~1.8 on two.
- Build order: the K230 job with simulated cameras + `DONE`/`CHECK` (on USB first); the probe and RTC triggers and the
  power cut after `DONE` in the full firmware; then HBN sleep between the events (built 2026-11-10, hbn_sleep.c,
  tests/test141).
- **The sleep (hbn_sleep.c):** on battery, once nothing runs (no K230, no leak check, no check-in running or asked)
  and the next event is 10 s or more away, HBN level 0 until the earliest of the check-in, the leak check and the
  humidity reading (RTC), the probe's next edge (ACOMP1: wet while dry, dry while wet) or the USB plug (ACOMP0). Every
  wake is a reset: the dues, the probe's state and the missed check-ins are kept in HBN RAM against the RTC; a reset
  (not a wake) starts them again (a check-in 5 s after the start, the leak check at once on battery). The Y3 crystal
  clocks the RTC from the first sleep on (rtc_clock_xtal). The BL616's USB console sleeps with it: the bench keeps it
  awake with `hbn off` (until the next reset; the test runner sends it before every unplug, test141 tests the sleep).
  HBN RAM: the LEAKCAM 1 KB is full (the event log 48 -> 44 entries made the room); the SDK's fixed blocks lie below.

### 5.3.13 Change Wi-Fi through the server, the 5-min wake mode, the leak alert (user, 2026-11-07)

**Since 5.3.30 (decided 2026-11-17): while a leak is open the board checks in every 15 s, not 30 s (the first step of the backoff below).**

Replaces the wake of a set-up board through the server for a Wi-Fi change (it waited for the next check-in while the
person watched: 5.3.4's 15 s rule).

- **Change Wi-Fi:** the person types the new network in the app at once; the app sends it to the server as the
  board's pending change and is done (no waiting). At the board's next check-in the server hands it over in the
  answer; the board tests it with wifi_check (join, address, internet, the API) and stores it only when all pass,
  else keeps the old one. The server forgets the passphrase once delivered. Plain HTTP on the bench, HTTPS (test109)
  before real use.
- **A failed change:** the board tells the server (on the old network) and the phone is notified. The board leaves the
  HBN cycle for the **5-min wake mode**.
- **A leak** (a wet probe, 85 %RH or more (5.3.15), or a camera change that the server's judge takes for water (5.3.22)): the phone gets the **leak alert** at once
  and the board goes into the wake mode **checking in every 15 s** (5.3.30; 30 s until 2026-11-17) (user 2026-11-13: "board sleeps only 30 seconds, I
  think it is best user experience"; was every minute since 2026-11-07), waiting for the person's requests (live
  video, photo, video, Wi-Fi): any of them starts within 15 s (half a minute until 2026-11-17). Without a response it slows down (user: "if no
  response in 1 day then start sleeping one minute then 5 minutes in one more day, i.e. exponential"):

  | Since the leak opened, or the person last asked the board for something | Check-in | Battery, about |
  |---|---|---|
  | the first day | every 15 s | 240 mAh a day |
  | the second day | every minute | 60 mAh a day |
  | the third day | every 5 min | 13 mAh a day |
  | after it | the board's normal check-in | - |

  A request from the app (live video, photo, video, focus) counts as a response: 15 s again from then. At once back to
  the normal pace on Not a leak / all clear. All server driven (the check-in answer's `checkin` and `mode`;
  server/alert.go `LeakSteps`, TestLeakCheckinBackoff). The battery figures scale the 60 mAh a day measured for one
  check-in a minute; not measured at 30 s.
  A cleared leak is not opened again by the same leak check's result (it rides on the check-ins for 60 s): only a
  check that ran after the clear counts (server/alert.go `clearedAt`, test140 2026-11-12). Open: the board does not yet
  act on `rearm` (a new reference picture after Not a leak).
- **Every leak is recorded: 2 pictures per camera, spaced in time, and a 15 s video per camera** (user, 2026-11-07:
  "4 pictures and one 15 second video"; 2026-11-12: "two separate pictures from both cameras and two separate videos",
  "take 2 pictures per camera, spaced by time so user can see flowing water"). Each camera's two pictures are
  `gap_ms` apart (2000 ms, the server's LeakGapMs): water that flows or spreads differs between them. Every picture
  and video is a file of its own, one camera each (no side-by-side). The board starts them by itself right after the
  leak check that found it (the K230 is on already), uploads them to the media server and reports them; the alert
  opens them in the app. The server also asks for the set (`capture` kind `leak`: 4 photos, `gap_ms`, 15 s video,
  `cams` 2) in its answer to the check-in that reported the leak, for a board that did not start them. Built: the
  server's part; the board's comes with the real cameras (2026-11-12).
- **After the alert, the app shows the leak** (user, 2026-11-07: "after notification, open app and point to those
  pics"): "I see it" stops the alarm and opens the app on that board with its leak panel on top: which LEAKCAM, when,
  what found it, and its record (2 pictures and a video per camera) to look at and play as the board uploads it; until then
  a spinner says it is being taken.
- **Every picture and video has its ID** (user, 2026-11-07): `<device>-<unix s>-p<n>` / `-v<n>`, made by the server
  for each capture. One file per camera (2026-11-12): picture n is camera (n-1) % 2 (p1 and p3 J4 / CSI0, p2 and p4
  J5 / CSI2), video n is camera n-1 (v1 J4, v2 J5); a photo is p1 p2, a video v1 v2, a leak p1..p4 v1 v2. The check-in answer's `capture` gives the board the IDs to upload under; the push (`media`, the
  IDs) tells the app how many new pictures and videos there are.
- **Stored in the phone's gallery, not an own viewer** (user, 2026-11-07): the app downloads each ID
  (`GET /v1/media/<id>`, 404 until uploaded, asked again every 5 s only while the leak panel is open) into the
  gallery's LEAKCAM album (Pictures/LEAKCAM, Movies/LEAKCAM, saved once: the ID kept in the entry's description).
  **The moment it was taken, readable and in the metadata** (user, 2026-11-12: "timestamp in picture naming, also in
  metadata", "user readable, not unix"): the board sends its capture time with each upload (`X-Taken`, unix ms), writes
  it into the file too (JPEG EXIF DateTimeOriginal, MP4 creation time); the server keeps it as the file's time and
  returns it on download; the app names the file `LEAKCAM_<serial>_<yyyy-MM-dd_HH-mm-ss>_cam<N>_<shot>.jpg|mp4`
  (the phone's time, as every time the app shows; cam0 = J4, cam1 = J5) and sets the gallery's date taken to it. The leak panel shows
  **one preview** (the first file there, a spinner until then) with **"+N more"**; a tap opens the phone's gallery on
  its newest pictures and videos, this leak's record at the top (no gallery opens one album by a standard intent).
  Built: IDs, push, panel, gallery download, the server's media route; the board's capture and upload with the cameras.
- **The wake mode** (every 15 s during a leak (5.3.30; 30 s before), slower by the day as above; every 5 min after a failed Wi-Fi change): BLE sleep (the setup firmware's low-power advertising, ~0.5 mA) instead of HBN, a check-in
  at the mode's interval (a request from the server arrives within it). It ends on success / the
  person's all-clear, or after a time limit, whichever comes first (~13 mAh a day: the limit protects the battery).
- **To the phone: Firebase push** (FCM, high priority) from our server, at once, with the app closed too; one path for
  the leak alert and the failed change.
- **The leak alert is the app's most important use case.** Android's government alerts (cell broadcast) are not open
  to apps, so the app makes the closest: a full-screen alert over the lock screen (like an alarm clock or an incoming
  call), an alarm sound repeating until acknowledged, vibration, through silent mode and Do Not Disturb. The app asks
  for full-screen notifications and Do Not Disturb access once at setup. Android fixes a channel's DND bypass when the
  channel is first made, also against a later setBypassDnd(true) and a delete + remake: the alert channel's ID carries
  the access (`leak_alarm` without it, `leak_alarm_dnd` made once it is granted), so access given after the first alert
  still gets through DND (found 2026-11-09: access granted later, the channel stayed mBypassDnd=false). Acknowledging stops the sound and offers the
  requests (all clear, record a video). An SMS backup through the SMS gateway comes later.

### 5.3.14 Take photo, take video: the app's common actions (user, 2026-11-07)

- The status screen's action row for one of the person's boards: **Take photo** and **Take video**, the most common
  actions; Change Wi-Fi and Delete are rare, behind the three dots. A new board is set up on the setup screen (the
  three-lines menu, 5.3.4).
- **When it runs:** at once over BLE when the board is in range (awake), else at its next check-in (the server keeps
  the request and hands it over in the check-in answer). The app never waits for it: the request is sent, the screen
  says when it will happen, and the person gets a notification when it is ready (5.3.4's 15 s rule).
- **A video is 15 s, one per camera** (two separate videos, user 2026-11-12). The board captures them, uploads them
  to the media server (MediaMTX, memory leakcam-server-mediamtx) and reports them; **a photo is one picture per
  camera** (two separate files), uploaded the same way (`POST /v1/media/<id>`, JPEG).
- **Played in the app** once taken: the notification opens it; the board's row lists its latest photo and video.
- **The pending list (user, 2026-11-07), server driven:** what waits for a board's check-ins, one of each at most:
  one photo, one video, one Wi-Fi change (a new change replaces the waiting one; a photo or video asked again while
  one waits adds nothing, and its button is off). One thing per check-in, in this order: a leak's record, the Wi-Fi
  change, the photo, the video (the board checks in again right after a Wi-Fi change). The server lists it per
  device (`pending`: kind, asked, state waiting / sent) with its next check-in (`next_checkin`, unix s); the status
  screen shows it under the status block, the times in the phone's time zone.
- **The board's path (built 2026-11-12, tests/test143):** the check-in answer's `capture` (kind, IDs, cams, the
  leak's photos and gap_ms, `more` = how many still wait) -> the BL616 sends `SHOOT` to the K230 (a session started
  for it when none runs, k230_link.h) -> the K230 asks `WIFI`, the BL616 starts the NetHub bridge, the K230 binds the
  SDIO card and takes its address -> per round one lit colour frame per camera (the LEDs on until auto exposure is
  steady), a JPEG each with the moment in EXIF (software encoder, quality 85, ~0.3 s), `POST /v1/media/<id>` with
  X-Taken (plain HTTP on the LAN until the K230 has TLS, test109) -> `SENT,<uploaded>,<failed>,<skipped>`. A photo:
  ~1.5 s on the K230, 6-9 s from the check-in. Then the board checks in again at once when `more` > 0.
- **Videos (built 2026-11-12, tests/test147; user: "h265 with native resolution 15 frames", "streaming server to be
  golang, same server", "just add lib"):** per camera 15 s at 2592x1936, H.265 Main on the VPU (h265.c: VENC 1 + cam,
  CBR 2 Mbit/s, an IDR every 15 frames), fed the running native streams (cap_stream: no copy, no restart), the LEDs on
  through the clip when the shot needed them. Each camera's frames go out as they are encoded: a chunked `POST
  /v1/media/<id>-v<n>` (`video/x-leakcam-h265`: [u32 length][u64 the frame's own time, us][access unit]), one uploader
  thread per camera. The LEAKCAM server itself (server/video.go, gohlslib + mediacommon: no MediaMTX) serves it live
  as HLS (`/v1/live/<id>/index.m3u8`, from its 2nd segment) and writes the MP4 at the end (hvc1, the frames' real
  times, the creation time = X-Taken). Measured: both videos uploaded, ffprobe clean, live during the recording.
  - **The rate: 7.5 fps per camera, not 15** (the frames' own times): two native cameras pass the ISP at ~80 MP/s in
    all, the same ceiling test030 met at 1280x960 (32.7 fps each); the ISP clock is not it (PLL0/4, 1/1 = ~400 MHz,
    read from CMU 0x91100068). Open: 15 fps native needs ~151 MP/s from the camera library's two-camera mode.
  - **Memory:** one native H.265 channel takes ~14 MB of RT-Smart pages (list_page): RT-Smart 52 / MMZ 76 MB, the
    leak check's 5 MB history buffer only during a check, the JPEG channel closed for a video.
  - **The link:** 2 x 4 Mbit/s overran the product's Wi-Fi bridge (lwIP out of memory, a 2 MB backlog); 2 x 2 Mbit/s
    goes through (backlog < 0.13 MB). The encoder's first fetch can bring the VPS/SPS/PPS alone: the picture is in the
    next fetch (h265.c), and the server puts them in front of every IDR for the live view.
- **The bridge lives only for the capture:** the session ends after SENT (on USB the K230 comes back at once) and the
  BL616's own check-in waits while a capture runs. Both on one radio and one MAC (two IP stacks, two DHCP leases) lost
  the check-in's frames: 3-8 s handshakes and failed check-ins, 3 in a row would switch to the setup firmware
  (test143, 2026-11-12).
- **Exposure and light (user 2026-11-12: "minimise energy waste", "adapt to the external light"):** the ISP's auto
  exposure is off; each shot first reads one frame with the LEDs off (the room's light at the exposure in use). Enough
  for the target at <= 33 ms x gain 4: the shot in the room's light, no LEDs. Else the LEDs at the camera's last good
  LED exposure (kept in /sdcard/leakcam/exposure for cold starts, with the exposure each sensor was left at: the
  cameras open at it, so a probe after a boot reads the room as a running K230 would, 82 against 83 warm; before, 14
  against 75, user 2026-11-12 "add persistence"), right at once in 3 frames: LEDs ~0.1 s per shot
  (the ISP's AE: 14-40 frames, 0.5-1.7 s). One history per lighting (cam<N>.hist LED, cam<N>.amb.hist room).
  Room-lit comparisons see daylight, lamps and shadows (tests/test144: imgdiff calls 23 of 30 lighting changes a
  change); the plan: a room-lit `changed` is checked by flash / no-flash (two frames at one exposure, LEDs on and off:
  the difference is the scene lit by the LEDs alone, the same day and night, compared with the LED history), then the
  change net's `light` verdict.
- **Native resolution (built 2026-11-12, decided 2026-10-21):** both cameras at 2592x1944 (15 fps), the pictures
  2592x1936 (whole 16-row blocks for the JPEG encoder), JPEG on the VPU (~0.2 s per picture, zero-copy, EXIF spliced
  in), the leak check on the native frame too (user 2026-11-12: "low resolution will not see any leak"; 16x16 blocks,
  ~9 cm at 3 m; per camera 0.54 s history read + 0.17 s compare, the LEDs ~0.27 s); only the light probe uses the
  ISP's second channel at 320x240.
  Memory: RT-Smart 48 MB / media pool 80 MB. The sensor mode cannot change per shot (no stream restart, below): the
  lighting probe and the leak check use the scaled channel of the same native stream.
- **White LEDs only:** the lenses' IR-cut filters block the IR chain (measured: room 67, IR 68, white + IR 96 of 255
  at one exposure); IR off, half the LED power. Back on with IR-passing lenses.
- **The cameras stream while they are open** (vicap_cap.c): the closed VICAP/ISP library cannot restart a stream in a
  running program (stop + start, deinit + init fail; a full close + open per shot leaks kernel threads and heap). A
  shot takes frames from the running streams; a K230 session ends them with its power.
- Built: the app's buttons, the pending list, the server's queue and media store, photos and the leak's pictures on
  the board. Not yet: the videos (SENT counts them skipped), playback in the app beyond the gallery download.

- **The video image: its own light K230 image, chosen by the BL616 at power-on (DECIDED, user 2026-12-20: "separate
  image for video capture which will be super light boot", "bl616 can tell which image to boot at startup", "give
  another slot"; being built, nothing of it has run).**
  - *Why:* a video of both cameras no longer fits beside everything else. Measured 2026-12-20 by the program's own
    `memory:` lines (firmware/VIDEO.txt 6b): the page pool is 33.8 MB, 21.3 MB are free with the cameras open, two
    native H.265 channels need 25.8 MB (27.4 MB at light changes). Since the K230 image carries its program and the
    photographer net in its ROMFS (5.3.7), their 8.1 MB are RAM beside the program's own pages. One camera's video
    still works (225 frames).
  - *What it is:* the same kernel with a ROMFS that holds only the video program: cameras, the two H.265
    channels, the microphone, the upload. No photographer net, no nncase runtime, no picture series, no focus, no
    leak check, no over-the-air writer. Photos, leak checks and the net stay in the normal image.
  - *Where it lives:* its own NAND slot `rtt_v`, 12 MB at 56M (in the gap between /bin and /sdcard: no file system
    shrinks). Not in the TOC (a board made earlier has no entry): the SPL knows the place.
  - *Who chooses:* the BL616, at the K230's power-on: it sends `V` on the link from the moment the rails are up
    (a video asked for: Take video, a leak's video, the live view). The SPL, before it loads a slot, reads what
    waits on its receive side: 4 or more `V` in a row = the video image; it does not load (none written, a bad
    sum) = the normal slots as always, so a fault costs only the video. No NAND write per video, the A/B update
    of the normal image untouched.
  - *Its update:* written by the normal image (the video image is never the running one then): the server's second
    image file, asked for after the normal image's own at the end of a leak check, written through /dev/otaslot,
    read back against its header's sum. No A/B for it: a broken write leaves no valid image and the SPL falls
    back.
  - *The SPL itself is not updated over the air:* the change above reaches a board by wire once (or, at the risk
    of a board that does not boot until the wire, by a raw write of the two SPL copies).
  - *A video then costs* one K230 power-up more (the BL616 ends the running session and starts the K230 with the
    wish); a leak's record is the pictures in the normal image, then the video in the video image.

### 5.3.15 Temperature and humidity: the room after a cool window, the 85 %RH alarm (user, 2026-11-10; tests/test140, test041)

Restores the humidity use case dropped on 2026-11-06. The AHT20 stays on the board (no sensor off the board in rev 2):
the board is only warm while something heats it, and the readings are taken when it is not.

- **What heats the board:** the K230 (~1 W during a session, on the whole time on USB power, 5.3.11) and the charger
  U1 (BQ24072, linear, ~1.1 W while charging). On USB power the AHT20 read 42.6 C in a 21 C room (test048,
  2026-11-06). The BL616 alone (HBN between events, a check-in's 1-2 s of radio) does not warm it measurably.
- **The cool window:** the BL616 keeps the time the last heat source ended (the K230's rails off with no USB power;
  HBN RAM with the sleep step). A reading is the **room's temperature and humidity** only when the board has been
  cool for **3 h or more**, and it is taken **first thing at the wake** (the AHT20 before any rail, the K230 or the
  radio). A shorter window gives no room reading: the last one stays, with its age.
- **The humidity alarm needs no window:** a warm board only lowers the relative humidity it reads (warmer air at the
  sensor, the same water in it), so **85 %RH or more at any reading** is a real humid room: a humidity alarm, as
  before 2026-11-06. It is a leak trigger like the probe: a check-in at once (the server opens a leak, `why`
  "humidity high"), and a K230 leak check with the WAKE reason `humid`. No memory of an earlier alarm: every reading
  at or above 85 %RH does it again; the server's open leak keeps the phone from being alerted twice, and Not a leak
  keeps it quiet until the humidity has fallen below 85 %RH (as a probe until it dried).
- **When it reads:** every 10 min (an RTC wake in HBN, 5.3.12) and first at every check-in, before the radio.
- **In every check-in** (5.3.10): `t`/`rh` the reading of this check-in (the board's, warm or not), and the room's:
  `troom`/`rhroom` (0.1 C / 0.1 %RH), `roomago` (s since it was taken, on the RTC), and `quiet` (s the
  board has been cool now). No room reading yet: the three are left out.
- **Bench:** `climate` shows the state; `climate now` reads now (as the 10-min timer); `climate quiet <s>` shortens the
  window until the next reset (kept through HBN sleep) and `climate sim <rh %>` / `climate sim off` replaces the
  humidity read (tests only, hands-free: test140, lost at an HBN wake). Shortest settings in tests (memory
  leakcam-test-speed rules).
- **The window through the sleep:** the last heat (RTC s), the next reading and the window are in HBN RAM (climate.c,
  both firmwares at the same address); a reset or a firmware switch starts the window again (whatever ran before
  warmed the board); the K230's power-off and the USB unplug end the heat.
- **The setup firmware** reads too (every 10 min, PDS keeps it): an alarm with a network stored switches to the full
  firmware (switch_to_full_humid), whose first reading at its start raises it; none stored: nobody to tell, setup
  stays (tests/test140 step 6).
- **85 %RH is the default:** the server sets the humidity threshold per device (5.3.16).

### 5.3.16 The leak thresholds from the server, kept in flash (user, 2026-11-10; tests/test142)

The two leak thresholds are the server's, per device, like the intervals (5.3.12): the probe's comparator reference
and the humidity alarm.

- **Attributes of the presence answer:** every check-in's answer carries `"probe_mv":<mV>` and `"humid":<%RH>`
  next to `"checkin"`/`"leakcheck"`. No separate request, no command channel: the board takes whatever the answer
  says, every check-in (state, not events).
- **Set per device:** `PUT /v1/devices/<id>/thresholds {"probe_mv":<mV>,"humid":<%RH>}` (server/README.md); 0 = the
  default (1100 mV, 85 %RH). Ranges: probe 500-1600 mV in steps of 50 mV (the comparator's reference is
  `vio_sel` x 50 mV; dry, the probe node sits at 1.65 V), humidity 50-99 %RH. The server refuses anything else,
  and the board ignores it too. The server keeps them in a file (thresholds.json), so a restart keeps them.
- **In flash on the board, written only when different:** thresholds.c (bl616_common) holds both as one easyflash
  blob `thr`. A check-in answer whose values equal the stored ones writes nothing (an hourly check-in must not wear the
  flash); a changed one is written once. Until the server ever sent any: the defaults. Flash, not HBN RAM: a power
  loss (the cell out), a reset, an HBN wake and the setup firmware all keep them; the setup firmware never talks to
  the server for them and reads the same flash.
- **Applied at once:** a changed probe threshold re-arms ACOMP1 (leak_check_probe(); the HBN wake uses the same
  comparator); the humidity alarm compares every reading with the current value (climate.c).
- **Reported back:** every check-in carries the values in use (`thmv`, `thrh`, 5.3.10), so the server and the app see
  what the board applies, not only what was asked. The server judges a leak in a check-in (`probe`, `rh`) with the
  device's own thresholds.
- **Bench:** `thresholds` shows the values, where they came from (the server's from flash, or the defaults) and the
  flash writes this boot; `leak` shows the comparator's reference as armed.

### 5.3.17 Camera focus: detected when bad, tuned by hand with the app's guide (user, 2026-11-12; tests/test146)

**Since 5.3.31 (decided 2026-11-19): the primary camera focuses itself (a motorised lens); the hand tuning below stays
for the fixed-focus fisheye on the bench.**

**Since 5.3.30 (decided 2026-11-17): the focus score, its reference and `unfocused` / `untuned` are computed on the server, from the leak checks' uploaded pictures and from the session stream's key frames; the K230 only streams.**

A camera out of focus makes the leak comparison meaningless: a puddle is a few soft pixels, the change rules
(imgdiff's per-block pixel count, 5.3.12) and the change net see nothing. The M12 lenses are focused by turning them
in their holders; a knock, a loose lock ring or a lens swapped for another (the IR question, 5.3.14) moves the focus.

- **The sharpness score (K230):** per camera, on the native luma, the brightness-normalised gradient energy
  (Tenengrad: sum of squared Sobel gradients / mean^2, so the exposure and the light level do not change it) over five
  areas: the centre and four at half the image-circle radius (a fisheye's field is curved: the best compromise, not
  the centre alone). Cheap (~10 ms on 5 x 256x256 pixels), computed on every LED-lit leak check and every frame of a
  focus session. A number compared only with itself (the same camera, the same scene), never an absolute "sharp".
- **Bad focus in a leak check:** each LED-lit check (the light is the board's own, the same every time) compares the
  score with the camera's **focus reference** (the score saved when the person last tuned it, below):
  below 60 % of it on 3 checks in a row = `unfocused` as that camera's verdict in the check-in's `job=` (5.3.10:
  `job=<cam0>,<cam1>,<foc0>,<foc1>`, the percentages, in every check-in). Room-lit checks do not judge focus (the room's light changes the texture).
  A camera without a reference (a new board) reads -1 as its % (`job=...,-1`): the server pushes "tune camera N" once, the row shows the focus icon.
- **The change net's own output (KPU, DESIGN 5.3.12 / firmware/NN.txt):** beside its change / light verdict a third
  output **`unreliable`**: it cannot tell whether anything changed because the picture is not good enough: out of
  focus, a fogged or smudged lens, the lens covered. Trained with those augmentations (defocus blur of each strength,
  fog, smudges, a hand over the lens) on the same pairs as the change verdict. `unreliable` from the net = the same
  `unfocused` verdict; that camera's `changed` / `same` is not trusted (the server does not raise or clear a camera
  leak on it). The score above works without the net and catches focus alone; the net also catches fog and smudges.
- **A person walking through, a cloth over the lens, a black or broken frame (user, 2026-11-19: "this is part of
  life, there will be someone walking or something covering camera. should flag as unreliable, is someone walking
  temporarily we should ignore succh shot"):** `unreliable` too: that shot is ignored (not a change, not a "same"
  that renews the slot's "before"); the next check judges again. The nets learn it from the board's own unusable
  pictures (leakcam-ml/ML.txt 3b D7: 34 of them, out of the dry pool) beside the made blur, fog and covers.
- **What the person is told:** the server, on `unfocused` (once, not every check-in): a normal notification (not the
  leak alarm) "Camera <N> of LEAKCAM on <SSID> is out of focus: leaks may be missed. Tap to tune it." -> opens the
  focus screen for that board and camera. The board's row shows a small "focus" warning icon until tuned.
- **The focus screen ("LEAKCAM Focus Adjustment", FocusActivity) over Wi-Fi through the server** (user 2026-11-13:
  "focus tuning is done on already setup phone", "when out of focus detected ... current state stored on server and
  then you can go to focus adjustment screen on selected device. It should offer it on status screen"; the cable
  version of 2026-11-12 is gone): the status screen offers **Tune focus** for a board whose camera is flagged
  (`unfocused` / `untuned` from its check-ins, kept by the server), and in the board's ⋮ menu always.
  - **Start, under a minute** (user: "faster check-ins"): Tune focus -> `POST /v1/devices/<id>/focus {"cam":n}`; while
    a camera is flagged or a session is asked for, the server gives that board a 60 s check-in interval (as the
    5-min wake mode, 5.3.13). The board's next check-in answers `"capture":{"kind":"focus",...}`: the BL616 starts the
    K230 with the Wi-Fi bridge as for a video (5.3.14). The app shows a spinner with the moment it starts. A board not
    flagged (Tune focus from ⋮) is still on its normal interval: its next check-in brings the session (the app says
    when), the 60 s ones follow. The BL616's own check-ins wait while the session has the radio.
  - **The stream:** the K230 holds both cameras streaming (exposures held, LEDs on) and sends the shown camera's
    native H.265 (2592x1936, 15 fps, 10 Mbit/s, as the videos) and each frame's score in one chunked upload
    `POST /v1/focus/<id>/stream`: records of [u32 BE length | kind][u64 BE us][payload], kind 0 an access unit,
    1 << 30 a score line `FOC,<cam>,<seq>,<score>`. The server relays the records as they come to the app's
    `GET /v1/focus/<id>/live` (no HLS, no segments: the picture ~0.3 s behind the lens, HLS would trail 2-4 s), the
    parameter sets kept for a viewer that joins later (it starts at the next IDR).
  - **Commands:** the app's `POST /v1/focus/<id>/cmd` (`{"cam":n}` switch, `{"done":<score>}` keep the reference,
    `{"stop":true}`); the K230 fetches them with a long poll (`GET /v1/focus/<id>/cmd`, answered at once when one is
    waiting, else after 5 s with `{}`). A switch shows at the next frame: one encoder fed only the shown camera, an IDR
    asked for. Done -> the reference saved on the board (/sdcard/leakcam/focus), the server's flag cleared at the next
    check-in's `foc` above 90 %.
  - **End:** Stop, no viewer for 20 s, or 10 min: the K230 ends the upload, SENT to the BL616, the bridge off.
    A command reaches only a board that streams: a Stop for a session that never began or is over (the person left
    the screen before the board joined) is not kept, and a new ask starts with an empty queue (2026-11-14: such a
    Stop ended the next session at its first poll, test150).
- **The score, once a second over the whole picture** (user 2026-11-13: "feedback speed of 1 second to user is
  adequate", "score on average whole frame"): the K230 scores a grid of 70 tiles of 256x256 (the whole image circle
  but the frame's very corners; Sobel gradient energy / mean brightness^2), 5 tiles per frame of the shown camera, so
  the whole frame once in 14 frames: `FOC,<cam>,<seq>,<score>` once a second at the cost of one frame's 5 areas. The
  tiles in a fixed order, not random: every second the same tiles, so only the focus moves the number. The leak
  check's focus judgement scores all 70 tiles of its one frame (the same score, so Done's reference fits it; the
  reference file is new, `/sdcard/leakcam/focus_ref`: a reference of the earlier 5-area score is not used). The
  video stays live at 15 fps: the person sees the picture sharpen at once, the arrows follow each second. `CAM,<cam>`
  comes before a camera's first picture (the app gives the pictures after it to that camera).
- **The turn guide (FocusGuide, user: "help user with direction where to rotate lens", "if focus gets worse swap
  direction"):** a hill climb with the person's hand as the motor, on each second's score (no median: it would lag
  seconds; simulated: a hand at 5-30 degrees a second reaches the sharpest point within 15 degrees, 8-25 s):
  - start: "Loosen the lock ring, then turn the lens slowly <way> (looking into the lens)", the first way picked at
    random (user 2026-11-13: "rotation direction randomly initially": neither way is likelier right);
  - sharper by 8 %: "keep turning"; blurrier by 8 % without ever getting sharper: "wrong way, turn clockwise";
  - sharper, then 8 % below the best: "past the sharpest point, turn back, small steps" (after that, any fall means
    passed again; the best is the last pass's, so a noise-high best never makes the end unreachable);
  - back within 3 % of the best after a peak: "Sharpest. Hold it, tighten the lock ring, then tap Done" (green);
  - a jump of 30 % between updates: "Turn slower"; no rise or fall for ~10 s: "Nothing sharp in view".
  - Felt as well as seen: a haptic tick at each new best, a long buzz at each "turn the other way".
  - Layout (skill leakcam-app-ux): camera 1 / 2 switch, the live preview, a picture of the lens (an M12 fisheye in 3/4
    view, user 2026-11-13: "static picture of lens and rotation direction") with two arrows around it: green the way
    to turn, red the other (ic_lens_cw / ic_lens_ccw: the two images swap when it gets blurrier; ic_lens_hold green
    ring and tick when sharp; ic_lens alone while waiting), two fixed lines of text, a bar (now, with the best as a marker), "Turn slower" (kept in place, invisible), Done (only when sharp).
    Done on camera 1 goes on to camera 2. Target: one camera in under a minute.
- **A dirty lens** (user 2026-11-13: "offer to wipe camera with alcohol on screen"): the screen always shows, small and
  grey under the guide, "Hazy or streaky at every position? Wipe the lens with alcohol on a soft cloth, then try
  again." (2026-11-13: the bench's J5 camera gave a hazy picture with flare that no software fault explained.)
- **The camera choice is two radio buttons** (Bottom camera / Top camera), as the device list's (user 2026-11-13:
  "change those buttons to be radio buttons ... same approach as device selection. same UX").
- **No automatic camera switch** (tried and removed 2026-11-13, user: "cameras are switching, this is useless, dont do
  this and remove from design"): the screen switched to the hidden camera when its score moved 20 %. With hands at the
  board and the room's light changing that score moved several-fold and the screen jumped between the cameras four
  times in 30 s. The camera shown is the one the person picked, always.
- **No notifications meanwhile** (user 2026-11-13: "i dont want to be notified while tuning focus, nor ... viewing live
  video"): while a focus adjustment or live video is asked for, running, or over for less than 10 min (`FocusQuietS`),
  a camera change is no leak (no alarm, no leak pictures holding the cameras) and no camera problem is told
  (server/alert.go; TestNoCameraLeakDuringFocus); the app holds back camera pushes already on their way while that
  screen is open (PushService). Water at the probe and the humidity alarm still ring.
- **The screen never closes by itself and never starts a session by itself after the first** (user 2026-11-14:
  "dont self close focus screen, allow user to press button Apply"): opening it starts the session; left (Home,
  another app, the screen off) the session ends and the screen stays, PAUSED, with Resume on its bottom button; a
  session again only on Resume. The bottom button otherwise: Apply (was Done), enabled at the sharpest point: its
  score kept as the camera's reference. Found the hard way: kept on the app's stack and starting by itself at every
  return, the screen held the board with the LEDs on each time the app was opened (test111, 2026-11-14).
- **The screen recovers by itself** (5.3.20): an ended or failed session, a camera that did not start, the server
  away: asked for again 3 s later; a live picture without a record for 8 s: the stream reconnected.
- **After tuning:** the histories of that camera are no longer comparable (every block changed): the K230 deletes
  them when it saves the reference, so the next check reads `new` (never a leak) and stores fresh ones.
- **Built (2026-11-12, not yet on the board):** k230_app/main/focus.c (score, reference, session; FOCUS lines only after
  the phone's PIN got the BL616's OK: the preview is the camera's picture), DONE / `job=` as
  `<cam0>,<cam1>,<foc0>,<foc1>` (the BL616's job field 32 B: the % capped at 999), server/alert.go focusAlerts
  (one `focus` push per camera and reason, `unfocused` / `untuned`), the app's notification, row icon and PIN step.
- **Open:** the lens must be reachable in the enclosure (today the cover has to come off: the fit, memory
  leakcam-fit-rework-pending); the score's 60 % and the guide's 8 % / 3 % are first values, to be measured
  (tests/test146).
- **Near and far both sharp: the hyperfocal point, not the average's peak (user, 2026-11-19: "camera obviously will
  focus better in certain range, however we need ceiling to be also focused and sharp"; "maybe not yet with net").
  Planned, not built.** The guide above climbs the whole frame's mean score, which the textured near parts dominate:
  it stops where they are sharpest, and a bare, far ceiling hardly moves the mean. A fixed lens holds everything from
  half its focus distance to infinity when focused at the hyperfocal distance (f^2 / (N c): the 222 degree lens,
  f ~1 mm: ~20 cm, then ~10 cm to infinity sharp; the current M12 lens, f not recorded: ~2.3 m if f is 3.6 mm). So:
  1. measure first: per tile, the score through a slow turn over the whole range (the session's 70 tiles), near
     and far tiles apart - is the ceiling soft, or only without texture (a bare ceiling scores low when sharp too);
  2. the guide's target: each tile's score against its own best seen in the session, and the position where the
     worst textured tile is best (max of the min), not the mean's peak; tiles without texture (their best stays low)
     left out;
  3. a sharpening net (KPU or server) only if 1-2 leave the far part soft: not now (user). Its risk: invented texture
     differs between two shots and reads as a change to the change net (judge it by the change net's scores; the
     judge may then get the unsharpened picture).

### 5.3.18 A camera that sees nothing: an unreliable capture, ignored or tuned (user, 2026-11-13)

**Since 5.3.30 (decided 2026-11-17): `dark` is judged on the server from the uploaded picture; the ignore mask stays on the server (the board sends every camera, no `ignore` capture kind, no mask in flash).**

User: "dark frame should also be triggering unreliable capture and give user option either to ignore camera completely
or tune its focus in focus screen."

- **Why:** 2026-11-13 the bench's camera 1 looked into a dark room past the LEDs' reach: its kept frame's mean
  brightness was 7 of 255 with the exposure at its end. Sensor noise against the stored history read "changed" in
  17929 of 19602 blocks at every check: a leak alarm, 4 pictures and a video per check.
- **The K230 (job.c):** a kept frame below `JOB_DARK_MEAN` (16; the exposure aims at 105, black is below 4) reads
  `dark`: no comparison, the history kept, the focus not judged. `dark` in the job field
  (`<cam0>,<cam1>,<foc0>,<foc1>`) is not `changed`, so the BL616 and the server open no leak.
- **The server (alert.go focusAlerts):** `dark` is told once per camera like `unfocused` / `untuned` (a `focus` push,
  `why` = `dark`), the camera flagged (60 s check-ins as for a focus problem) until a check reads it fine again.
- **The person's two answers (the status screen, next to the flag):** Tune focus (5.3.17: far out of focus looks the
  same as dark, and the live picture shows what the camera sees), or Ignore camera:
  `PUT /v1/devices/<id>/cameras/<0|1> {"ignore":true}`. An ignored camera's `changed` opens no leak and its problems
  are not told or flagged; `{"ignore":false}` uses it again (a problem it still has is told again). Kept with the
  thresholds (`thresholds.json`, `ignore` in the device's `thresholds`).
- **On the board (user 2026-11-13: "store ignored camera somewhere and skip it. store in flash of k230"):** the
  server hands the mask of ignored cameras to the board at its next check-in as a capture of kind `ignore` (no
  picture, the mask in `photos`; the BL616 passes it in SHOOT). The K230 keeps it in its flash
  (`/sdcard/leakcam/ignore`, written only when it changes) and no longer judges those cameras: they read `ignored` in
  the job, nothing compared or stored. A camera used again starts with `new` (its old history deleted).
  - **State, not events:** the server compares the job's `ignored` with the person's choice at every check-in whose
    leak check ran after the last hand-over, and hands the mask over again when they differ (the K230 was off, the
    write failed).
  - **Still both cameras:** photos, videos and the focus session show an ignored camera too (so it can be looked at
    and tuned before it is used again).
- **The app:** the status screen's flag row says what is wrong ("Camera N sees nothing: its picture is dark", out of
  focus, not tuned yet) with two buttons side by side, Tune focus and Ignore camera (asked first: "leaks in its view
  will no longer be noticed"); "Use camera N again" in the board's ⋮ menu; the `focus` push says "sees nothing".
- **Measured on the board (2026-11-13):** camera 1 in the dark: `dark` (was `changed` at every check); camera 2
  ignored from the app's API: handed over at the next check-in, the next check `dark,ignored` in 0.4 s (1.2 s
  before), no leak; used again: `dark,new`. Server: TestDarkAndIgnoredCamera.

### 5.3.19 Live video (user, 2026-11-13)

User: "we need a live video screen in app", "should be available after leak detected", "in addition of scheduled work,
if no leak", "then still should be available but user have to wait longer".

- **What:** the board's cameras live on the phone, one at a time, with the camera switch (Top / Bottom): the focus
  session's stream (5.3.17: the shown camera's native H.265 at 15 fps through the server, a switch on a keyframe)
  without the lens guide, the bar and Done. The same screen (FocusActivity, `EXTRA_LIVE`), the same server routes and
  the same capture kind (`focus`) on the board: nothing new there.
- **Where:** the status screen's third action, Live (next to Photo and Video), for any board at any time; and Live
  video on the leak panel next to Not a leak.
- **When it starts:** at the board's next check-in, and the screen says when: within 30 s while a leak is open
  (5.3.13), else at the board's scheduled check-in (up to its interval: the person waits longer). The session ends
  when the screen is left, 20 s without a viewer, or after 10 min.
- **Open:** sound (the stream carries none yet; the recorded videos do); the exposure follows the light only at the
  session's start (set for focus tuning: a steady score); measured only on USB power (the battery cost of a session
  not taken).
- **Tested:** on the bench phone with the real board 2026-11-13 (the waiting state with its time, the bottom camera
  live, the top one after a tap); no automated test yet.

### 5.3.20 Every screen recovers by itself (user, 2026-11-13)

User: "why screen never recovers? this is ridiculous, it should be examined so we are eventually consistent, and self
recovering on all screens."

- **The rule:** a screen shows the state of the board and the server, read again and again, never the memory of an
  event. Whatever went wrong (a request lost, the server restarted, the board busy with something else, the network
  away, a session ended by the other side), the screen comes back to the true state by itself: it retries, re-reads
  and says what it is waiting for. No state needs the person to leave the screen and open it again.
- **What that means for a screen:**
  - every wait names what is waited for and until when (the board's next check-in, its time);
  - every failure text ends in what happens next ("Trying again…"), and it does happen, on a timer;
  - a stream or a long request has a stall limit: nothing for that long, and it is started again;
  - a tap that did not reach the server is not shown as done; the screen re-reads the server and shows what is so;
  - nothing a screen shows may be covered or changed by a notification about the same thing.
- **Found the hard way (2026-11-13):** the focus screen stayed on "the board ended the session", on "camera does not
  answer" and on a black picture until it was left and opened again, while the board was busy with a leak's pictures
  that the person's own hands at the lens had triggered.
- **Done:** the focus / live screen (FocusActivity: the ask-and-read loop, RETRY_MS 3 s, STALL_MS 8 s). Retrying is for a
  session the person asked for and still watches: a screen that was left does not ask again until Resume. **To examine,
  screen by screen:** the status screen (it polls: what if a tap's request fails?), setup over BLE and the cable, the
  leak panel and alert, Change Wi-Fi. Each gets a test that cuts the server or the board mid-way and expects the
  screen back without a hand.

### 5.3.21 The cameras' exposure and white balance: right at the first frame kept (user, 2026-11-13)

User: "tune exposure better, it was much better yesterday", "white balance is heavily off", "one is warmer another is
colder", "if environment changes? we should adapt exposure continuously", "can you persist settings so it find faster
next time?"

- **The rule: every setting a camera finds by itself is kept for the next time**, so the next shot starts right
  instead of searching again: a search costs frames, and every frame of a lit shot costs LED time.
  - **Exposure: kept** (per camera, the LED shots' and the sensor's last: `/sdcard/leakcam/exposure`, since
    2026-11-12).
  - **White balance: two kept presets, the same for both cameras** (k230_app/common/wb.c; user 2026-11-14: "maybe we should
    not recalibrate white balance all the time? only exposure", "keep two presets one with led lighting and another
    with native lighting", "make it very slowly adjusting or fixed"). The SDK has no call for it, so the closed
    library's three setters the AWB uses are wrapped at link time (found by disassembly: `CamerIcIspWbSetGains` 4
    gains, `CamerIcIspSetCrossTalkCoefficients` the 9 matrix values, `CamerIcIspSetCrossTalkOffset` 3 offsets, each
    per camera handle).

    | | The LEDs' preset | The room's preset |
    |---|---|---|
    | Learnt | once: with no preset the AWB runs; when both cameras' gains are steady for 4 rounds (~14 frames) their mean (matrix and offsets: the first camera's) is the preset | the same, in the room's light |
    | Used | every frame while the LEDs are on, set at once when they go on | every frame without the LEDs, set at once when they go off |
    | Changes | never (the LEDs' light does not change) | follows the AWB very slowly: 1/512 of the difference per steady round, both cameras pulling on the one preset: 62 % of a new light after ~1 min of live video; a shot's few rounds move it by 0.25 % |
    | Kept in | `/sdcard/leakcam/wb.kinds`, the dark and dim lines (since 2026-11-19 one preset per light kind, below) | the daylight, warm and cold lines; written again when one moved by 3 % |

    Why one preset for both cameras: left to itself the AWB judges each camera's own scene, and the two came out one
    warmer, one colder in the same room (2026-11-13/14: a bright screen in one camera's view). Why not the AWB at
    all times: the colours changed from shot to shot, and it needs frames to follow the LEDs going on (blue at the
    2nd-3rd frame; it runs only every 3rd-4th frame, a short shot is over before its first round). A preset is learnt
    anew only when the file is removed (K230 console). Until 2026-11-14 only the LEDs' set was kept, per camera, and
    held for a shot's first rounds only (`/sdcard/leakcam/wb`, no longer read).
    - **The kept frame must be lit:** `LIT_FRAMES` 2 frames pass after the LEDs go on. A camera on a long exposure
      kept its 2nd frame, exposed mostly before the light: with the LED white balance its white wall came out yellow
      (J4, red 1.92 x blue over the picture), with the room's it had been right.
    - **Measured 2026-11-14** (daylight in the room, 3 photos, the K230 restarted between them): J4's white wall red
      1.08-1.11 x blue from the stored set at the first frame, LEDs on 270 ms (136 ms before, with frames that were
      not lit; 336 ms when waiting for the AWB instead). J5 0.77-0.82 on its brightest pixels, but its picture was
      hazy with a blue flare that day: no clean white to judge.
    - **First time:** a lit shot without the LEDs' preset waits 14 frames once; it is learnt then. A NAND flash
      erases the file (an OTA does not).
- **A frame kept too early (found 2026-11-13, two faults of the same kind):**
  - **Dark:** with the stored exposure already at its limit, the grab kept the first frame at once, one exposed
    before the LEDs' light: mean 15 where the scene gives 105 (and green: blue clipped at that level). Now it measures
    once more at the limit (vicap_cap.c): 105-111 in 5 checks, 120 ms more LED time when at the limit.
  - **Blue:** the LEDs switched on for a shot, the white balance still the room's (warm lamps): the J5 camera's LED
    shots blue (red 0.38-0.75 x blue), its room-light shots and its streams neutral. Now `CAP_LIGHT_FRAMES` 3 frames
    passed after the light changed before a frame was kept (the step before wb.c, replaced by it): both cameras red
    0.99-1.01 x blue, brightness 88 / 94; LEDs
    on 336 ms per lit shot (135 before). The AWB's damping is off too (install.sh patches the SDK's
    ov5647-2592x1944_auto.json); that alone changed nothing.
- **In every stream the exposure follows the light** (user 2026-11-14: "exposure should be still dynamic and adapting
  even during video streaming"): a focus / live session and a 15 s video, both cameras (in a session the hidden one
  too: it is right when the person switches to it). Every 5th frame of a camera is measured (`cap_stream`); outside
  the brightness band the exposure takes a step (the ratio to the target to the power 1.5, at most x2.8), which
  shows 2 frames on. Until 2026-11-14 only a session's shown camera followed, and a video not at all. The white
  balance does not follow (the presets above).
- **The brightness band is 95-115** around the target 105 (of 255), for a kept frame and in a stream (user
  2026-11-14: "we want perfect exposure", "better to keep pictures on lighter side"). It was 67-117 around 90: after a
  disturbance the same scene rested at 73 where it had been 102 before
  (test150), a visible difference between two pictures of one scene. A shot whose first frame is outside the band
  takes one more measurement (3 frames, ~200 ms of LED time); the kept exposure makes that rare on an unchanged scene.
- **The two cameras' exposures are set separately** (each on its own view), both to that band.
- **The dark room: our LEDs the only light, the hard case** (user 2026-11-18: "there is no lamp now, i think we
  should optimize better to shot without additional light, only our led", "damn white balance needs to be tuned big
  time", "room is dark now, based on that decision we should select dark profile and dominance of led lights in white
  balance", "light room is much easier case"). Daylight gives the sensor plenty and the AWB a scene to judge; at night
  the LEDs are all there is, the sensor is at its limit and the AWB has no grey to go by.
  - **Two profiles, picked by the probe (built)** (job.c `grab_lit`): before every shot one small frame per camera with
    the LEDs off. The room's light enough (exposure x gain <= 0.132 s for the target): the **room profile** (LEDs off,
    the room's preset, the sensor's last exposure). Not enough on either camera: the **dark profile** for both: LEDs
    on, the LEDs' white-balance preset from the first frame, the last lit exposure (`/sdcard/leakcam/exposure`, values
    1-2) as the starting point.
  - **Light profiles per block, more than four (DECIDED 2026-11-18; built 2026-11-19, host-tested, not yet on the
    board; user: "we need more profiles", "we should have more than four profiles and again it should be split by
    blocks of image"):** the two profiles above
    lump very different lights together, and one room is often lit two ways at once (a window on one side, a lamp on
    the other). So a profile is not one choice per picture but a map: each block of the picture (e.g. 4x3 per camera)
    has its own light kind(s) and level, from an open list (dark; our LEDs; dim mixtures; daylight; halogen /
    incandescent; LED lamps by colour temperature; gas discharge; more as real rooms show them, see the kinds below).
    - Per picture only what must be one setting: the LEDs on or off and the exposure (the probe: the room's light
      enough on either camera or not).
    - Per block: the white balance (gains and colour matrix of that block's kinds, blended by their shares) and what
      the server is told (the map in the shot line), so it compares a block with the same block's earlier pictures in
      the same light and tells a change of light from a change of the scene.
    - Measured on the bench: the "70 % dark" room and the 100 % dark one both gave the LEDs nearly all the light
      (camera 0 338 ms x 1 against 351 ms x 1, the probe 3-4 of 255 against ~0); a dim room's warm tint would still
      pull one shared LED preset away from the LEDs' own colour, which per-block kinds avoid.
    - Each kind keeps its preset (gains, matrix) and the LEDs' exposure is kept per camera as today; the thresholds and
      the kinds' sets come from measurements (the light signs below, the server's kept pictures), not guessed. Tests:
      tests/test156-light-signs (the signs per block: level, colour, flicker), tests/test157-light-profiles (the map
      and the white balance per block; the dark and dim rooms automatic, the lights switched by hand).
    - **As built (lightmap.c, wb.c, job.c; user 2026-11-19: "finally make 4..5 profiles and apply per block", "if
      warm_lamp maybe cold_lamp? gas lamp are worth special category? flicker can be orthogonal parameter and present
      in all except daylight?"):** five kinds by colour, flicker apart:

      | Kind | A block is it when (the probe, LEDs off; in this order) | Preset |
      |---|---|---|
      | dark | light (brightness / exposure) < 5 (100 % dark reads 0, "70 % dark" ~9) | LEDs, calibrated to grey |
      | dim | not dark, the shot lit by the LEDs | the ISP: LEDs, calibrated to grey (its own); each block then moved to the mix of the LEDs' and the room's preset by the light's shares (below) |
      | warm lamp | red / blue >= 1.6 as the sensor sees it (the probe's white-balance gains divided out: the probe runs under the last shot's preset, judged as seen the kind flapped, 2026-11-19) | learnt from the AWB, followed slowly |
      | cold lamp | not warm, flicker >= 1 % in that block | learnt, followed |
      | daylight | otherwise (a cool LED lamp on steady current too, until the KPU net) | learnt, followed |

      Gas discharge is no kind of its own: a fluorescent tube is a cold (or warm) lamp, and each board learns its
      kinds' presets (gains and matrix) where it hangs, so its tubes' green is in that board's cold-lamp preset.
      Flicker (Hz, strength, per block) is sent as it is. Per shot: the kind with the most blocks over both cameras
      (ties to the brighter) is the **main kind**, its preset goes to the ISP; every other block's colour is moved to
      its own kind's preset on the NV12 UV plane before the JPEG (BT.601 dU/dV from the gains' ratios times the
      block's brightness, bilinear between block centres: no seams). In the room's light a dark block takes the main
      kind. A new LED preset is calibrated to grey **before** the picture: small lit frames, each 2 frames after the
      last one measured, at most 8 rounds (7 at a 1:1 colour answer from R/G 0.78), every step pushed to both cameras
      at once. Presets in `/sdcard/leakcam/wb.kinds` (5 lines: gains 4, matrix 9, offsets 3, grey flag). The shot line
      says `profile=<main kind>` and `kinds=` (a letter per block, rows top to bottom: d dark, m dim, s daylight, w warm, c cold).
    - **A dim block's colour from the light's shares (2026-12-22, lightmap.c `light_share`, `light_mix`; host-tested
      and simulated on real pictures, not yet on the board):** one dim preset cannot fit every mix. The bench's (r 1840
      b 1668) was calibrated with a lamp on; at 14:00 the room's light was mostly daylight (r 1490 b 1483) and the
      LED-lit picture came out pink (R/G 1.18, B/G 1.16; without the LEDs 0.98 / 0.97). Now per block: the room's share
      s = (probe brightness / picture brightness)^2 x picture exposure / probe exposure, at most 1; the gain
      1 / (s / g_room + (1 - s) / g_LEDs), g_room the block's room kind's preset, g_LEDs the dark preset. On the 14:00
      pictures: 1.03-1.08 / 0.99-1.00. Without one of the two presets: dim's own, as before. The shot line's `rsh=` (the
      shares, %); off with the token `roomwb=0`. It needs true room presets: a room kind learns and follows only gains that fit its light
      (blue / red gain 1.6 or more: warm; less: daylight, cold), and a kept preset that does not is dropped at the start
      (wb.c `fits`). On USB power the streams run all day under the last probe's kind, and by 2026-12-22 lamp light had
      turned the daylight preset into r 1044 b 2448, daylight the warm one into r 1354 b 1847. Pictures only: a video's frames take the main kind's preset as they are.
  - **The light estimator on the KPU (planned; user 2026-11-18: "actually KPU might help you to get type of light is
    currently present in the room?", "it is perfectly capable of saying how much daylight, how much lamps, etc"):** a
    small net on the probe frame (the 320x240 picture with the LEDs off, both cameras) answers the room's light as
    shares of its kinds, plus the level and the colour temperature.
    - **The kinds matter, not only warm or cool** (user 2026-11-18: "daylight color balance vs halogen lamps can be
      tricky, also leds of various temperatures, also gas lamp"): a sensor with only red, green and blue sees each
      spectrum differently, so the white balance needs gains and a colour matrix per kind:

      | Kind | Spectrum | White balance | Flicker (a sign) |
      |---|---|---|---|
      | daylight | smooth, 5000-6500 K | gains | none |
      | halogen / incandescent | smooth, 2700-3000 K | a strong blue gain | slight 100 Hz |
      | LED lamps | a blue peak and a phosphor hump, 2700-6500 K | gains by temperature; a matrix other than daylight's at the same temperature | none, or PWM at other rates |
      | gas discharge (fluorescent, sodium, mercury) | narrow lines (green, orange) | its own matrix: gains alone leave a green or orange cast | strong 100 Hz |
      | our LEDs' spill | known (wb.kinds: dark, dim) | the LEDs' presets | none |
      | none | - | - | - |
 The KPU is free on the board since
    change detection moved to the server (5.3.30); a net of this size runs in ~0.5 ms there (int8, test013).
    - **Per block, not one answer per picture** (user 2026-11-18: "part of picture can be lit by daylight more, other
      can be lit by lamp, so proportion can change by block"): the net answers a map, e.g. 4x3 blocks per camera, each
      with its shares and level (a window lights one side, a lamp the other).
    - What it gives: the profile (the picture's shares and level pick dark / dim / lamp / daylight); the white balance
      per block: the ISP applies one global set, so the board corrects the colour planes per block (a smooth gain map
      on the NV12 UV plane before the JPEG) towards the blend of the kinds' gains and matrices that block's shares
      say (each kind's set learnt like the presets: the AWB's result in a room of that light, then held), so lamp light with
      a window gets each part right instead of a jump between two presets; the map goes to the server in the shot line
      (about a dozen numbers per camera) as a record. It is for taking the picture only: the server's change net
      tells a light change (the sun moved, a lamp went on) from a scene change by the pictures alone (user
      2026-11-20: "once picture taken backend net should concentrate on finding differences from pictures taken, it
      will recognize sun by itself"; 5.3.30).
    - Simple signs first, also as the net's labels and inputs: the level (`light=`), the probe's colour (R/G/B) and the
      flicker (user 2026-11-18: "flickering is another aspect how can we separate lights, good idea").
    - **The KPU is the photographer (DECIDED as the direction, 2026-11-19; user: "KPU should replace human
      photographer", "to always achieve best settings", after a lamp facing camera 0 blew out its picture: "on that
      fact setting will need dramatic changes"):** the net does not only name the light, it decides every setting a
      person with the camera would, from the probe frame of both cameras, each picture:
      - where light faces the camera (a lamp, a window in view: a mask per block; the metering, the white balance and
        the change judge leave those blocks out, the server gets the mask);
      - what to meter on (a weight per block), the exposure (time, gain) and whether the LEDs go on, and how bright;
      - the white balance per block (the kinds' shares, as above);
      - later what the rules cannot: two exposures when one cannot hold the lamp and the room (bracketing), a flare or
        reflection told from a real lamp.
      Its target is the best picture, measured, not a rule: as sharp, as grey, as clean and as bright as the reference
      pictures (tests/test154-dark-room-led-picture/reference; pictures.py `edge`, colour, noise, brightness), and the
      user's own judgement of pictures as new references. The way there:
      1. the rules first (the probe's clipped pixels per block = a lamp in view; metering and white balance skip those
         blocks), on the board at once; they are the net's first labels and stay as its sanity bound;
      2. a bench sweep per scene (lamps on and off, facing the camera or not, daylight, dark): settings tried one after
         another, each picture scored against the reference measures, the best one the scene's label (user
         2026-11-19: "KPU decision is to adjust picture taking settings", "if we can take picture better with lights
         into camera we should do best job on KPU side"). tests/test158 does it: every capture setting is a test
         token in /sdcard/leakcam/sim (`tmax=` the longest exposure, `target=` the metering's brightness target,
         `ledpct=` the LEDs' power, `lit=` LEDs or room light); each picture is scored on the room's blocks (the lamp
         blocks left out): edge sharpness, contrast, noise, grey, brightness, and the lamp's halo (the clipped area
         around it); the winner's settings and its probe frame are the scene's label. A light into the camera is the
         case that gains most. What a photographer does there (user 2026-11-19: "very good points"):
         - meters on the room, not the lamp (step 1's lamp mask);
         - uses fill light: our LEDs raise the room, so the exposure can be shorter and the lamp's halo and flare
           shrink;
         - keeps the gain low enough that the room is not grainy;
         - with a very strong lamp, takes two exposures (bracketing).
         **Several short frames (user 2026-11-19: "very good points add to design and implement test cases"):** what
         exposure and averaging give, focus aside (they cannot undo defocus; the motorised lens of
         5.3.31 sets the focus, the primary camera since 2026-11-19):
         - less grain, so fine detail shows: the mean of N frames has 1 / sqrt(N) of the noise (4 frames: half);
           room light at 66 ms needed gain 8 and noise 0.45-0.51 in the window sweep (test158), the detail drowned;
         - no shake blur: N short frames instead of one long one (the 528 ms frames of 2026-11-18 were blurred);
           the board is still, so the frames need no alignment;
         - less smearing by the ISP: its denoise wipes texture at high gain; with the frames doing the denoise it
           can be turned down (an ISP setting: to be measured);
         - classical sharpening with the lens's measured blur (deconvolution) only after the focus plan, if needed.
         Built (2026-11-19): the test token `stack=<n>` (1-8, job.c) averages the shot's held frame with the n - 1
         frames after it, at the same exposure, the LEDs still on (vicap_cap.c cap_stack_all). The mean is kept in
         place in the held frame (stack.c: a running mean, rounded without bias): sum buffers for a 5 MP frame
         would be ~15 MB a camera and the program's heap has ~7 MB free. A median would also drop a passing
         flicker, but needs every frame kept: not with this memory. The shot line says `stack=<n>`. A multi-frame
         super-resolution needs shifts between frames, which a still board does not have: not done. tests/test159
         (host 8/8: exact rounding, the grain at 1 / sqrt(N), no bias in luma, U and V); test158's grid sweeps it.
         **On the board it gets no second frame (2026-11-19):** each channel has 2 output buffers; one held for the
         shot leaves the other to the ISP, and the driver gives out no more. A third buffer (7.5 MB a camera) does
         not fit the media memory (73 MB of the 128, 0.5 MB free with two videos): tried, no picture at all. So
         the code stops after one frame and keeps the shot. Next: the ISP's own temporal noise reduction (3DNR, the
         same averaging in hardware, no frame held by the program), turned up for stills.
         Which of these wins, by how much, is the sweep's answer per scene, not a rule.
         **Every situation gets its sweep, matched to a reference** (user 2026-11-19: "always have a sweep of settings
         in each situation and collect best results matching in sharpness and noise level to our references", "if no
         reference make some long found reference the best so far, show to me please so i can approve"): a situation
         (dark room, dim, daylight, a warm or cold lamp, a lamp facing a camera, mixed light) is swept; its best
         result is the one closest to the situation's reference in sharpness (`edge`) and noise; a situation without
         a reference gets the sweep's best as a **proposed** reference, shown to the user, and becomes the reference
         only when the user approves (tests/<test>/reference/<situation>-cam<N>.jpg, git LFS; the first one, approved
         2026-11-19: the dark room, test154);
      3. the net trained on probe frame -> best settings (int8 on the KPU, ~0.5 ms, test013), checked on held-out
         scenes against the rules: it replaces them only where it scores better.
      Prior work (web research 2026-11-19): no ready small model covers the whole job, and no public colour-constancy
      set has the OV5647. Usable: FC4 on SqueezeNet (MIT, weights, plain CNN; its per-patch estimates before pooling
      are a per-region white-balance map) as the white-balance base, pre-trained on Cube++ (CC BY 4.0) / Intel-TAU
      mapped into the OV5647's colours (a 3x3 matrix from ColorChecker shots); FFCC (Apache-2.0, a log-chroma
      histogram, tiny, CPU) as a baseline. Learned auto-exposure (Onzon et al. 2021) and flare nets (Flare7K: a
      transformer: not for the KPU, possible on the server; Google's: no weights) give nothing for the board. LEAKCAM is
      a non-commercial hobby open-source project, so non-commercial and research-only licences are usable (user
      2026-11-19: "non-commercial is ok"): LSMI's per-pixel illuminant-mixture U-Net (CC BY-NC 4.0; Galaxy / Nikon /
      Sony raw, 512x512 crops) is the strongest start for the per-region white balance (plain convolutions; size on
      the KPU to be measured), Afifi's mixed-illuminant WB and SIIE (sensor-independent) as alternatives, Flare7K's
      light-source annotations as training data for the lamp mask. The light-source mask, exposure, LED and bracketing
      heads are still ours, on the MobileNetV2-0.35 the KPU already runs, labelled from bench brackets (step 2; a lamp = still
      clipped at about -4 EV); Google's flare-only images (CC BY 4.0) for augmentation. Phones do the same in kind:
      Pixel's learned AWB is trained per phone; Qualcomm's "AI 3A" meters on saliency and tunes per segmented region;
      Canaan's K230 ISP has only the classical Planckian-locus AWB.
    - **The photographer net on the board (as built, 2026-12-20; user: "do damn light judging", "and white balance
      and exposure"; tests/test164: pass).** The light part runs on the KPU at every probe: MobileNetV2 1.0 at
      224x168, int8, 2.79 MB, a file in the slot's ROMFS (`/app/photonet.kmodel`, loaded through a stream by
      photonet.cc; made by firmware/k230_nn; inside the program until 2026-12-20, which cost its RAM twice), whole on the
      KPU, 1.6 ms an inference. Its input is the probe frame the ISP gave (320x240 NV12 to RGB), with the white
      balance's gains divided out and the brightness scaled to one reference exposure (PN_REF_EXP), both on linear
      light. Its answer per camera goes to the console and into the picture's header (`netwb= netexp= netface=
      netled= netms= netus= netctl=`, "What the board tells the server"). It sets what the `netctl=<n>` token names
      (since 2026-12-21, user: "need to have camera control by photographer net"; tests/test166; a sum, shot.h
      NET_*): 1 the blocks metered on (its lamp blocks left out, in place of vicap_cap.c's lamp mask), 2 the LEDs on
      or off (on when it asks for power on either camera), 4 in the room's light each block's kind where it names
      daylight, a warm or a cold lamp (so the white-balance preset); dark and dim stay the rules' (a level), 8 the longest
      exposure time, 66, 132 or 264 ms (since 2026-12-22, user: "find optimum parameters for dark room please that
      train NN to tune the same"; its label: the shortest time that keeps the gain at 2, measured in test166; the
      longer of the two cameras' answers). Its 3 x
      3 blocks map onto the rules' 4 x 3 by block centre. Only with its answer for both cameras, else the rules.
      The rules (lightmap.c, vicap_cap.c) set the rest, and everything while the default is 0 (job.c
      NETCTL_DEFAULT): until test166 shows its shots at least as good as the rules' on real views. Open (test164): on the bench's
      evening light it says warm lamp on camera 0 and daylight on camera 1 where the rules say dim; its LED power
      is not steady from check to check; a probe far below the reference exposure (the 10 ms cold start) reads as
      dark. Not outputs yet: the light's amount per block as a number and the side the light comes from (a
      training variant, leakcam-ml `model_train_photographer.py --more`).
    - **The photographer in three stages: statistics first, the net for what numbers cannot say (DESIGN, user
      2026-12-20; not built, not trained; the working plan with cohorts and variants: leakcam-ml
      `step0-photographer-train/photographer-net-ml-plan.md`).**
      - *Three frames, each judged before the next* ("we need to have fast pic first to judge just lights. thne we
        have picture with lighting and exposure, and then we take one more and correct white balance and focus
        run"): **1. Light:** the fast probe, LEDs off: the light per block (how much, what kind, from where, a lamp
        into the camera, flicker), a first guess at the throw; sets the LED power and the first exposure and gain.
        **2. Lit:** one frame with those LEDs and that exposure: exposure right, burnt or too dark per block, how
        much of our own light comes back, the colour left over; sets the exposure and LED correction and the white
        balance. **3. Final:** one more frame with the corrections: white balance right or which way off, sharpness
        per block, lens dirt; then the focus run (sweep and merge, 5.3.31) and the pictures.
      - *Plain statistics first* ("maybe light amount per block needs no NN, it can be done bhy plain stats and
        decide how much LED light needed"): what is a measurement stays a rule: the light level per block (block
        mean over exposure x gain, lightmap.c's `lvl=`), the LED power (the darkest third of the blocks against
        the target; after stage 2 the measured return), exposure right / burnt / dark (clipped and near-black
        shares), the light's direction (the gradient of the block levels), flicker (`flk=`), and lit level minus
        unlit level per block = our LEDs' return. A net takes an output over only where it scores better than the
        rule on the same held-out and real views. Expected to need the net: the kind of light (a coloured wall
        looks like coloured light), a lamp into the camera against a bright surface, lens dirt, the throw before
        the LEDs and the sweep have run.
      - *The throw is an output* ("photographer net should judge how far perspective we have short throw needs
        compeltely difrerent settings"): short (a cabinet, a pipe 10-40 cm away), middle, far; limits proposed at
        0.5 m and 1.5 m, to confirm on the bench. At a short throw full LED power burns the picture out, the lens
        at rest is out of focus and our light falls off steeply across the frame. Three sources compared on the
        same measured views: the sweep's sharpest lens position, the LEDs' return (falls with the square of the
        distance), the net's guess from the probe alone (the only one available before the other two).
      - ***Our own light coming back is the key measurement (user 2026-12-20: "very good poiint, emphasize in
        design").*** Lit frame minus unlit frame, at the same exposure, is our LEDs' light alone, with the room's
        light taken out. **How much of it comes back per block tells the throw and the surface:** a near or pale
        block returns much, a far or dark one little, and the return falls with the square of the distance. One
        frame cannot tell these apart: its brightness is light x surface (a dark wall in good light and a pale
        wall in poor light give the same number; the rules alone on made single frames: the light level off by
        0.7 stops in the middle and 2.4 at the 90th percentile, leakcam-ml `model_test_photographer_rules.py`).
        The pair can: the LED power is known, so the return is the board's own flash meter. It gives, per block:
        the LED power and exposure that block needs (the correction after stage 2); the throw, with the sweep's
        sharpest lens position telling distance and surface apart; where our light does not reach (far corners,
        an opening) and where it burns (a pipe close by); a veil on the lens (LED light where the scene returns
        none). Everything in stages 2 and 3 is built on this pair.
      - **LED power: the lowest of 0, 50, 75 and 100 % that gives an equally good picture (user 2026-12-22: "we shoudl
        minimize shadows if possible", "maybe also take 50% LED and 75% led"; it replaces the full power only of
        2026-12-20).** Less of our light means fewer shadows and less energy. Which power is enough at which light and
        distance comes from the 36 cases (tests/test167, on the assembled unit); until then the board switches between
        off and 100 % (shot.c led_percent). The white chain lights both views (led.h: the chains are white and IR, not one
        per camera), so a power of its own for one camera means a second LED window for its picture.
      - **Overlit is reported, per block and per camera (user 2026-12-20: "maybe NN needs to report overlit").** A
        block burnt out by our own LEDs (as opposed to bright from the room's lamp or window) is its own answer:
        it is what asks for the shorter exposure and, when that is at its end, for the dimmed window of that
        camera. The rule first: clipped in the lit frame and not clipped in the unlit one at the same exposure =
        overlit by us; clipped in both = the room's own source. The net's output where the rule cannot say (a
        block near clipping that will burn in the final picture's longer exposure; a pale near thing covering only
        part of a block). It goes into the shot line and the upload's metadata with the other judgements, so the
        server sees which blocks of a picture cannot be judged for change.
      - **The two cameras' pictures at a time offset, each in its own LED window (DECIDED to prepare, user
        2026-12-20: "prepare to dim per camera by taking pics with timing offset").** Today both cameras' frames
        come from one LED window at one power. To be built in job.c: the capture takes camera A's picture in a
        window at A's power, then camera B's in a window at B's power (the LEDs settle between: frames count as
        lit from 1.5 frame periods after a change, tests/test154); with equal powers it stays one window. Each
        camera's LED power, its window's time and the offset between the two pictures go into its shot line; the
        per-camera power gets its sim token. The server's change judge already takes each camera on its own, so
        the offset costs it nothing; a leak's picture series keeps the pair's order.
      - **Overlit: one more shot of that camera at 50 % (DECIDED, user 2026-12-20: "if overlit then take another
        shot with 50% dim").** The first rule for the second window, no search: a camera whose lit picture is
        overlit is taken again with the LEDs at half power, and that picture is the one kept and sent; the other
        camera keeps its full-power picture. Both the first picture's overlit share and the power of the kept one
        go into the shot line. Still overlit at 50 %: reported as it is (no third shot until measured views show
        the need).
      - **The net's input is the pair: 6 planes (DECIDED, user 2026-12-20: "as 6 input planes. go with it").** The
        unlit stage 1 frame and the lit frame, both at the same exposure, red, green and blue each. The unlit
        frame is the room's light alone (its kind and direction judged there, untouched by our LEDs).
      - *What the net is given* ("NN can get on input already initial lightness leve per blokc, and then it can
        get light level used to take pics"; "more beneficial cuuld be to have also initial frame to be sent to NN,
        sio iut can calculate light present in each block without our artificial led light"): beside the frame
        the board's own numbers (stage 1 levels per block; from stage 2 the LED power, exposure time and gain
        used; in stage 3 the corrections and white-balance gains) as extra input planes on one shared scale table,
        beside the 6 planes of the pair above. The encoding is searched, not assumed ("search best encodings"; leakcam-ml skill ml-coding
        "Decide by measurement"): variants with one change each on the same frames and seed (linear, gamma or
        log light; planes or pixels; the difference or the ratio of the two frames given or left to the net), the
        winner on the real cohorts is the input.
      - *Training frames must look like the camera's* ("traning data needs to be close to real camera captures we
        have same qualithy and sharpness", "so need to have different cohorts of trainig data"): measured
        2026-12-20 against 54 of the board's own pictures made small (leakcam-ml
        `data_photographer_realism.py`): sharpness matched (made / real 0.94-0.96), the grain was 14 times too
        strong and is corrected in the generators; every net trained before that (light, focus, dirt) is to be
        retrained. Two gaps: no real probe frame has ever been kept (the board is to send its probe frames with
        each check), and all real pictures are one room. Cohorts, made and real, per value of: darkness (no light
        at all to direct sun), kind (daylight, overcast, warm, cold, coloured, our LEDs only), mixed kinds,
        direction, a source or its reflection in view, flicker, a light changing during the capture, throw, lens
        dirt; stage 2 and 3 frames add our LEDs at each power. Results are reported per value.
      - *On the board this changes:* the probe frames uploaded with each check; job.c's capture in the three
        stages, first with rules in every stage (each new setting with its sim token and in the shot metadata);
        the net's input with the planes and the second frame; its outputs into the shot line. Each with its test.
    - **The photographer net (DESIGN, 2026-11-20; user: "take as a basis some proven net"):** one net per camera, on
      the KPU, from the probe frame to every setting of the shot.
      - **Base: MobileNetV2 (width 1.0, ImageNet weights, torchvision BSD-3)**: proven on this KPU (the change net's
        MobileNetV2-0.35 ran whole on the KPU in int8 at 0.5 ms, test013; Canaan's own K230 examples ship
        MobileNetV2), the most used backbone for on-device colour constancy and exposure work, quantises to int8 well
        (ReLU6). Width 1.0 at 224x168: ~0.25 GMAC, a few ms on the KPU (to be measured, test013's way); 0.5 or 0.35
        if that is too slow. The input: the probe frame (both cameras' probes run at once, one net each), resized,
        before the ISP's white balance (its channel gains known, so the net sees the light's real colour).
      - **Outputs: our profiles, per block** (user 2026-11-20: "we need to have as output our white balance profile
        and exposure profile", "per block", "final refinement can be on CPU"). Small 1x1 convolutions on the
        backbone's last feature grid (7x5 cells at 224x168), pooled into the 3x3 blocks, each a softmax:
        - **white-balance profile** per block: one of the five kinds as built (dark, dim, daylight, warm lamp, cold
          lamp; lightmap.c / wb.c, the `kinds=` letters): the net replaces lightmap.c's thresholds, the presets in
          wb.kinds stay what they are;
        - **exposure profile** per block: one of a fixed set (proposed, to be fixed by the bench sweeps: lamp in view
          (left out of metering, white balance and the change judge), bright (-2 EV from the probe), normal, dim
          (+2 EV), dark (LEDs, power by the dark preset)), and the facing (none, partial, full: a lamp or window into
          the camera) with it;
        - **LED power** per camera's shot (user 2026-11-20: "KPU should say how much led light is needed"): one of
          off, 10, 25, 50, 100 % of the white chain (IR as the profile says; the chains are one driver each, not per
          block, so this is per shot, not per block), from the blocks' exposure profiles and how much the LEDs can
          add where they light (the bench sweep's label: the lowest power whose picture scores as well as full).
          First bench sweep (2026-11-20, daylight from the window, no lamp on, old cameras, leakcam-ml/step1-change-real/
          board-2026-11-20): LEDs at 10, 25, 50 and 100 % gave the same exposure (66 ms, gain 3.00: the LED preset's
          stored exposure is used whatever the power, job.c) and nearly the same brightness (mean 107-109): against
          daylight the LEDs add almost nothing; and with them on every block took "dim" (the LED preset) and the
          picture turned blue (B/G 1.08-1.16), worse than the room light alone (B/G 0.91-0.93). So: the net must see
          that daylight dominates and say "off"; and the kinds with LEDs on must weigh the LEDs' share of the light,
          not take "dim" for every block (to fix in lightmap.c / the rules).
        - the shot's settings follow from the blocks (rules on the CPU): metering weights = the blocks not "lamp in
          view", LEDs on when the main exposure profile is dark or dim, bracketing when lamp and dark blocks meet,
          the focus block = the floor block with the most room in it (the VCM sweep, 5.3.31, finds the position).
      - **Final refinement on the CPU, per block** (user: "final refinement can be on CPU"): the net only picks the
        profile; the CPU then fine-tunes inside it from the probe's own numbers, as job.c / wb.c already do: the
        block's gains moved from its kind's preset towards grey on that block (bounded around the preset, so a
        wrong small change cannot pull a colour far), the exposure time and gain from the metered blocks to the
        target, the UV correction per block (wb.c's bilinear map). No continuous value comes from the net.
      - **Pre-training for colour:** FC4's colour-constancy data (Hu et al. 2017; Cube++ CC BY 4.0, LSMI's
        mixed-light per-pixel set CC BY-NC 4.0, allowed: non-commercial project) mapped into the OV5647's colours
        (a 3x3 matrix from ColorChecker shots), each block's illuminant turned into its kind; FC4's confidence-
        weighted pooling as the block pooling (MIT).
      - **Labels, three sources:** (1) the rules of step 1 (clipped pixels per block = a lamp; at once, also the
        sanity bound); (2) the permutation grid's made pictures (ML.txt 3c): every picture's per-block profile and
        facing is known by construction, 29,160 permutations; (3) the bench sweeps (step 2, tests/test158): the
        winning settings per scene, the only label for exposure, LEDs and bracketing.
      - **Judged** on held-out bench scenes by the picture it gets (pictures.py: edge, contrast, noise, grey,
        brightness) against the rules and the reference pictures; it replaces a rule only where it scores better.
        Trained after the cameras arrive (the probe frames must come from the OV5647 behind the 120 degree lens).
    - **Flicker, measured by the sensor itself:** the OV5647 reads its rows one after another (32.5 us a row), so a
      light whose intensity flickers shows as horizontal bands in a short exposure. A flicker probe: one frame at ~1 ms
      with the LEDs off (an exposure of a whole multiple of 10 ms averages 100 Hz away), each row's mean, the strength
      at the band frequencies (one frame, ~70 ms):

      | Light | Flicker | Bands in the 1944 rows |
      |---|---|---|
      | mains lamps, 50 Hz (halogen weakly, gas discharge strongly) | 100 Hz | a cycle every ~307 rows, ~6 a frame |
      | mains lamps, 60 Hz | 120 Hz | every ~256 rows |
      | LED lamps dimmed by PWM | ~1-20 kHz | fine stripes, every 2-30 rows |
      | daylight, our LEDs, LED lamps on steady current | none | none |

      The depth of the 100 Hz bands says how much of the light is mains lamps (the lamp share's label for the
      estimator); per block it says where. It also gives anti-flicker: with 100 Hz found, the exposure goes to a whole
      multiple of 10 ms, so pictures and videos under lamps carry no bands.
    - Data: bench sessions with known light (curtains, a halogen, LED lamps of 2700 / 4000 / 6500 K, a fluorescent
      tube, full dark, switched by hand, every probe frame labelled by what was on), then real rooms from the server's kept pictures and shot lines. The net is trained only
      if the simple signs leave the rooms' lights overlapping; either way the thresholds or the net come from the
      measured data (leakcam-ml/, the change net's conventions).
  - **The LEDs' white balance is judged by the pictures, not by the ISP** (wb.c `wb_measure`): the AWB's guess, learnt
    once, was red 1056 / blue 2331 (of 1024) and every lit picture came out cyan (the white ceiling R 37 G 127 B 169,
    2026-11-18 21:04 UTC). Now every lit frame kept is measured on its way out (a sparse sample, luma 24-245, its mean
    colour from the NV12 picture): the ceiling seen by the LEDs is white, so grey on average, and the preset's red and
    blue gains move by (G/R)^0.2 and (G/B)^0.2, at most 0.87-1.15 a step (each camera once a shot: both pull on the
    one preset; the gains kept within 0.25-3.9), until both are within 2 % of grey. Gently, because the picture's
    colour answers about 3x the gain's change (the colour matrix after the gains): the full ratio swung R/G 0.82 ->
    1.23 -> 0.61 -> 2.31 -> 0.29 in five checks (test154's first run). Written to wb.kinds with the move. The LEDs' light never changes, so once grey it stays
    (a scene that is not mostly white, e.g. a coloured floor, pulls it: open, tests/test154).
  - **Exposure in the dark: long and low gain, the frame rate sacrificed (DECIDED, user 2026-11-18:** "of course do
    it", "we need to start shooting video only in case user asks us to do, but leak decision we decide by pictures, so
    rise exposure to optimum", "in dark environments it is acceptable to sacrifice framerate in favour of recognizable
    picture", "probably recording video always is cheap? then do it just with reduced framerate for dark mode").
    - Why: the 2592x1944 mode runs at 15 fps, a frame is 66 ms, so a dark picture was 66 ms x 8 (camera 0, the
      sensor's top analog gain) or 66 ms x 4.9: amplified noise (0.45 against 0.06-0.09 lamp-lit), amplified again by
      the colour gains. The scene is still: a long exposure at gain 1 gives the same brightness with a fraction of the
      noise.
    - How: the OV5647's frame (VTS) follows the exposure (install.sh, rtsmart/patches/ov5647_long_exposure.py: from
      2051 lines = 15 fps up to 32000 lines = ~1.04 s; the SDK never changed it in this mode and capped the exposure
      at 66 ms). Our exposure takes time first, then gain (vicap_cap.c), up to `cap_t_max` (cap.h CAP_T_LONG: 66 ms
      since 2026-11-19, the reference pictures' setting; 528 ms, camera 0's dark-room need at gain 1, made the
      pictures blurred next to the reference, test154; longer times only by the `tmax=` token until a dark-room
      comparison shows them at least as sharp). Up to 66 ms nothing changes (15 fps, so daylight and lamps are
      as before); longer, the stream runs at 1 / the exposure: the probe, the check's frames and a video or live
      session in the dark alike (no separate still mode: the stream that already runs simply slows). Frame waits grow
      with it (CAP_FRAME_TIMEOUT_MS).
    - The price: LED time. The LEDs stay on through the kept frame and the frames before it (`LIT_FRAMES`, the
      exposure's settling): ~270 ms a dark check at 66 ms; with 528 ms frames 3-4 frames are ~1.6-2.1 s. The optimum
      (`cap_t_max`) is chosen by tests/test155 from noise, sharpness and LED time on one view (the `tmax=` token), not
      guessed, and never softer than the reference pictures (tests/test154-dark-room-led-picture/reference, user
      2026-11-19: "always tune cameras to match"); CAP_T_LONG is set to it.
  - **Tests: tests/test154-dark-room-led-picture** (automatic, the room dark: every check lit, the white ceiling grey
    within 0.90-1.10 and steady, brightness, noise <= 0.50 between neighbour pixels (cam0 0.45 judged "very good for
    dark env" by the user at 66 ms x 8; 0.06 / 0.09 lamp-lit), the exposure x gain and LED time recorded);
    **tests/test155-dark-long-exposure** (the long exposure: the frame really stretches, time before gain, noise
    against `tmax`, LED time, a video in the dark at the reduced rate); daylight and lamps in test151 and test150.
- **What the board tells the server: how each picture was taken** (user 2026-11-18: "we need to pass this
  metainformation to backend", "to ensure smooth operation", "pass also exposure settings and compensations for white
  balance, it would make decision easier on server", "also send lighting level we measured and amount of led lights
  power"). The check's upload (5.3.30) carries one header per camera next to `X-Cam0-Length` (job.c), kept by the
  server beside the picture (`media/check/<dev>-<t>-cam<N>.shot`) and in its log:

  `X-Cam<N>-Shot: profile=dark time=351.0 gain=1.00 led=1332 white=100 ir=0 frames=4 mean=113 room=0 roomexp=351.0
  light=0 wbr=1745 wbb=1650 seen=113/117/116 flk=dark fhz=0 fstr=0.0 blk=0,0,.. lvl=1,1,.. uv=0/0,..`

  | Key | Meaning |
  |---|---|
  | `profile` | `dark` (the LEDs) or `room` (the room's light), the probe's choice |
  | `time`, `gain` | the exposure the picture was taken at: time (ms: up to 66 at 15 fps, longer in the dark with the frame stretched, `cap_t_max`) and analog gain (1-8), split as the sensor is set (time first) |
  | `led`, `white`, `ir` | the LEDs on for (ms), at that power (% of full, white and IR chains) |
  | `frames`, `mean` | frames until the kept one; its brightness (0-255, the target 95-115) |
  | `room`, `roomexp`, `light` | the probe with the LEDs off: its brightness, the exposure it was taken at (ms x gain), the room's light level = brightness per second of exposure (one scale for every exposure) |
  | `wbr`, `wbb` | the white-balance gains applied (1024 = 1.0): the profile's preset, the compensation for the LEDs' or the room's colour |
  | `seen` | the colour the board measured on that lit picture (R/G/B, `wb_measure`); 0/0/0 in room light |
  | `flk`, `fhz`, `fstr`, `blk` | the room's flicker (LEDs off, 2 ms x 8, flicker.c): `dark` / `steady` / `flicker`, its frequency (Hz) and strength (% of the brightness, the two frames' ratio), each block's strength (12 values, 4x3, left to right, top to bottom) |
  | `lvl`, `uv` | the probe's brightness and colour per block (12 values each; `u/v` the NV12 offsets from grey: +u bluer, +v redder, seen through the white balance on during the probe: the last shot's, not this shot's `wbr`/`wbb`): the light map's level and colour |
  | `netwb`, `netexp`, `netface`, `netled`, `netms`, `netus`, `netctl` | the photographer net's judgement of the probe (photonet.cc, since 2026-12-20; tests/test164) and what it set (`netctl`, the sum of NET_* in the shot, 0 the rules set it all; tests/test166): 9 letters each for its 3 x 3 blocks, row by row: the white-balance kind (`d` dark, `m` dim, `s` daylight, `w` warm lamp, `c` cold lamp), the exposure profile (`l` lamp in view, `b` bright, `n` normal, `m` dim, `d` dark), the facing (0 none, 1 partial, 2 full); the LED power it asks for (%); the longest exposure time it asks for (ms); the inference's time (us). `netwb=none`: the net did not run. With `netctl` 0 the rules above set the shot |

  The server judges with them: two pictures of a slot are compared knowing whether the light (profile, light level,
  LED power) or the camera's settings changed between them; a picture at the gain's limit is expected to be noisy; a
  lens check (below) compares a camera only with its own pictures of the same profile.
- **A dirty or wet lens is recognised by the server and the person told to clean it** (user 2026-11-18: "we should
  recognise this as well, dirty lens", "probably starts on the edge", "we need to suggest dirty lens"). Found on the
  bench: camera 1's milky haze and low contrast was dirt (sharpness 3.4 against 7.6 cleaned, contrast 42 against 68);
  a wipe with water left droplets (camera 0 9.8 -> 3.4) and a dried film that splits the LEDs' light into rainbow
  streaks; isopropyl alcohol and a dry cloth cleaned both (test154 HISTORY).
  - **Not the change net's `unreliable`:** run on these real pictures it does not separate anything (clean against
    clean 0.74, wet 0.89, dirty 0.87, streaks 0.65; the tiles 0 or 1 at random): it was trained with made blur and fog
    on another camera's daylight pictures. **Open, a bug to fix first:** check.go tests `unreliable` before
    `changed`, so with this output every night picture is `unreliable` and a real leak in the dark would never reach
    the follow-ups.
  - **The plan (not built):** per camera and profile, a clean reference: the camera's own picture judged clean (after
    setup, after a cleaning). Every check's picture is compared with it region by region (a 4x4 grid: dirt starts at
    the lens's edge, a whole-frame mean hides it): sharpness, contrast (haze lifts the darks) and colour in a grey
    scene (a film's rainbows), with the shot's details (above) to tell a lens from a change of light or exposure. A
    region that lost them in 2 checks in a row (a drop may dry) is a dirty lens: the check's answer says so, the app
    shows "Camera N may be dirty or wet: clean it with alcohol and a dry cloth" once (not a leak alarm), and that
    camera's changes in that region are not trusted until it is clean again (the next clean check renews the
    reference). The sharpness and contrast numbers depend on the view (camera 0 9.8 -> 7.9 when the board was turned),
    so only the camera's own reference counts, never a fixed limit.
  - **Data:** the clean / dirty / wet / streaked pictures of 2026-11-18 (server media/check, test154 HISTORY) are the
    first cases; every dirty-lens answer the person confirms by cleaning is another.
- **Tests (tests/test150-exposure-follow-wb-presets):** on the bench PC, wb.c's logic with stand-ins for the ISP
  library (learning, a preset per lighting, the LEDs' fixed over 3000 rounds, the room's slow follow, the file at a
  new start: what the bench cannot make without a hand is a room whose light changes colour). On the board: presets
  learnt from nothing and read at a new start, colours the same from shot to shot in each lighting, and the exposure
  set to a quarter in mid-stream (the test token `kick=<n>`, as if the light fell to a quarter) followed back in a
  video and in a live session, on both cameras.

### 5.3.22 A camera change is not a leak: the server's judge decides (user, 2026-11-14)

**Since 5.3.30 (decided 2026-11-17): the server now runs the whole chain (usable, long-gap change, follow-ups, series, then this judge) on every check's pictures, not only after a board-side `changed`.**

User: "change detection should not trigger leak immediately on phone, instead it should send to server and server
should decide if this is leak or not. change detected doesn't mean leak"; "by default gate all those notifications,
they are annoying". On the bench every person, lamp and moved phone in the cameras' 222 degree view rang the alarm.

- **The board only reports.** Its leak job's `changed` goes to the server with the check-in, at once, as before
  (5.3.12). Nothing else happens on the board.
- **The server asks, quietly.** A `changed` from a camera the person did not ignore (5.3.18), outside a focus / live
  session's quiet time (5.3.17) and from a leak check after the last all-clear: the check-in's answer asks for one
  picture per camera (to the board an ordinary `photo`). No leak, no wake mode, nothing sent to the phones. Once per
  leak check: the job result rides on the check-ins for 60 s.
- **The judge.** Each picture is judged at its upload, before the server answers the board: the camera's picture from
  before and the new one go to the leak judge (`server/judge/judge.py`, on 127.0.0.1:8091 beside the server,
  `LEAKCAM_JUDGE`), which runs the water model (~/leakcam step5, converted to ONNX) and answers
  `{"severity": 0..1, "inop": 0..1}`.

| The judge's answer | The server |
|---|---|
| inop >= 0.7 (the camera moved, covered, blurred) | no leak; this picture is the camera's "before" from now on |
| severity >= 0.15 (water) | **the leak** (`camera change`): the alert with these pictures, the leak's record, the wake mode (5.3.13) |
| else (no water) | no leak; this picture is the camera's "before" from now on |
| a camera's first picture (no "before" yet) | kept as the "before", not judged |
| no judge set, no answer, an error | no leak (logged) |

- **The "before" picture** is kept per device and camera at the server (`media/base/<device>-cam<N>.jpg`): the last
  picture judged without water. After the person's "Not a leak" on a camera's leak, the picture judged as water
  becomes it (the board takes a new history too: `rearm`, 5.3.13).
- **Still a leak at once, without the judge:** a wet probe, 85 %RH or more (5.3.15).
- **Limits (2026-11-14).** The model was trained on another camera (fixed, 640x480, a cement floor, the wall in the
  top quarter); on LEAKCAM's pictures it answers sensibly on the bench (an unchanged scene 0.005, the board moved:
  inop 1.0) but real water in front of a LEAKCAM has not been judged yet. Until a camera's first change the server
  has no "before" picture of it, so the first change of a camera only stores one. Tests: the server's
  TestCameraChangeAsked and TestCameraChangeJudged (a stand-in judge); test135 (the real judge, a real dry and wet
  floor pair from the model's own set, `server/judge/sample-*.jpg`).

### 5.3.23 Leak checks at fixed times of the day; what a check keeps is kept per time slot (user, 2026-11-14)

**Since 5.3.30 (decided 2026-11-17): the per-slot history pictures live on the server (`media/base/<device>-cam<N>-<HHMM>-led.jpg` / `-room.jpg`); exposure and white balance per slot stay on the board.**

User: "we should quantize time we are running leak detection, so we get same lighting condition on each slot, so
00:00 06:00 12:00... and store white balance presets for each slot separately and initially use current adjusted
settings as starting point"; "also exposure per slot please". **Designed, not built yet.**

Why: a room's light repeats with the time of the day (the sun, the lamps in the evening, darkness at night). A check
at 12:00 compared with yesterday's 12:00 sees the same light; compared with a picture from 03:00 it sees a different
room and reads `changed` for the light alone.

- **The slots.** The day (UTC, the board's clock from the server, 5.4) is cut into slots as long as the leak check
  interval, from 00:00: with 6 h they start at 00:00, 06:00, 12:00, 18:00. A slot is named by its start, `HHMM`.
  The leak check interval the server hands out becomes **6 h (21600 s)**, was once a day.
- **When the check runs.** The BL616's RTC wake for the leak check is set to the next slot start (not "interval after
  the last one"): `next = (now / interval + 1) * interval`. A board without a clock yet (no check-in so far) counts
  from its start as before and falls into the slots at its first check-in.
- **Kept per slot** (each camera, in the K230's flash, the slot's name in the file name):

  | What | Now | Per slot |
  |---|---|---|
  | The history picture the check compares with (5.3.8) | `cam<N>.hist` (LEDs), `cam<N>.amb.hist` (room) | since 5.3.30 on the server: `media/base/<device>-cam<N>-<HHMM>-led.jpg` / `-room.jpg`; no history on the board |
  | The exposure (5.3.21) | one per camera and lighting, `exposure` | the same per slot, `exposure.<HHMM>` |
  | The room's white balance preset (5.3.21) | one per room kind, `wb.kinds` | one per slot, `wb.<HHMM>` line 1 |
  | The LEDs' white balance preset | two (dark, dim), `wb.kinds` | stays one for all slots, fixed (user: "keep one preset, but decision to turn on led is based on lighting around"): the LEDs go on only when the room is too dark for the shot (below), so a lit shot's light is nearly the LEDs' alone at any hour |
  | The focus reference (5.3.17) | one per camera | stays one: judged under the LEDs only |

- **The start.** A slot without its own files takes the current ones as its starting point (today's exposure and
  room preset, copied at the slot's first check), then goes its own way: its room preset follows the automatic white
  balance slowly, as now, but only from this slot's checks.
- **LEDs on or off is decided at every shot from the room's light** (as built, job.c): the first frames are taken
  without the LEDs and measured; if the room alone would need more than 132 ms of exposure x gain (66 ms at gain 2)
  to reach the target brightness, the LEDs go on, at the slot's kept LED exposure. The LEDs are dimmed by PWM (25 kHz
  duty on the drivers) but run at one level, white 100 %, IR off: the brightness is set by the exposure, not the duty.
- **A check outside the slots** (a wet probe, the humidity, one asked on the console or by the server): it uses the
  slot whose start is nearest in time, to compare and to start from, and **writes nothing back**: only a check at its
  slot's start updates that slot's history, exposure and preset. Photos, videos and live sessions the same: the
  nearest slot's exposure and preset as the start, the exposure following the light in the stream (5.3.21), nothing
  kept.
- **The server's judge (5.3.22)** keeps its "before" picture per device, camera and slot too
  (`media/base/<device>-cam<N>-<HHMM>-led.jpg` / `-room.jpg`); the slot from the leak check's time.
- **The change net** (NN.txt), when it is on the board, compares with the same per-slot history.
- **UTC, no daylight saving:** the slots do not jump with the clock change; the seasons move the light inside a slot
  slowly, which the history's own renewal and the preset's slow follow take up.
- **Flash:** 4 slots x 2 cameras x 2 lightings x 5 MB of history = 80 MB at most on the K230's SD card partition
  (to check against its size before building); the small files are a few hundred bytes.
- **Battery:** a leak check costs ~0.3 mAh (5.3.12): four a day are 1.2 instead of 0.3 mAh, the day's budget 3.75
  instead of 2.85 mAh: about 0.7 years per cell where once a day gave 0.9. The interval stays the server's setting
  per device: 24 h gives one slot at 00:00, 12 h two.
- **To build:** BL616 hbn_sleep.c (the wake at the slot start), leak_check.c (on-slot or not, told to the K230 with
  the CHECK / WAKE reason); K230 job.c, wb.c, the exposure file (per-slot names, copy at the first use, no write
  outside a slot); server (default interval, the judge's base per slot); tests: test108 (the checks land on the slot
  starts with the clock set close before one), test137 / test150 (per-slot files, an off-slot check writes nothing),
  test141 (battery: the wake at the slot start).

### 5.3.24 The change net's dataset: its own repository leakcam-ml, by the ML project's conventions (user, 2026-11-14)

**Since 2026-12-05 the ML side is its own repository, `leakcam-ml` (the home Gitea only, never GitHub; cloned beside
this one as `~/k230d-hw/leakcam-ml`); this repository's `leakcam-ml/` folder went into it with its history and was removed
here on 2026-12-14. A path written `leakcam-ml/<path>` in this document is `<path>` in that repository.**

State and results: leakcam-ml/ML.txt.

User: "train better change net, produce more training data if needed, use nanobanana in my gcp", "produce
artificial leaks on ceiling", "generate different ceilings, inspired by our current ceiling and camera specifics",
"we should place change-net dataset in this project git", "we should use conventions developed already in
leakcam-ml project", "always be data driven, test multiple encoding variants, judge by results of net".

- **Where:** the repository `leakcam-ml` (README.md there: the stages, the cohorts, the obstacles). The board's own pictures
  (`leakcam-ml/step1-change-real/`), what is made on them (`leakcam-ml/step2-change-synthetic/`), the reviewed set
  (`leakcam-ml/step3-change-label/`), the nets (`leakcam-ml/step4-change-long-train/`, `leakcam-ml/step5-change-short-train/`, `leakcam-ml/step6-change-series-train/`, compiled in `leakcam-ml/step7-change-kmodel/`; shared code in `leakcam-ml/lib/`). The pictures are in git (LFS).
- **Conventions:** the ML project's (the first one, ~/leakcam), kept as that repository's skills `ml-naming`,
  `ml-dataset-layout`, `ml-coding`, `ml-cleanup`, `ml-genai-image-edit`: stages link forward and never copy; the
  name is the label (generator, the cohort with its kind, the number, the measurements) and there is no CSV; the
  baseline and the mask are siblings with the picture's whole name as their prefix, and a sample that has a mask
  always ships it; scripts named by role (`data_`, `model_`).
- **Made data:** leaks on ceilings and walls (six kinds), light-only changes of the same scene (three kinds), other
  rooms' ceilings as this camera would take them (twelve kinds), with Nano Banana 2 in the user's own cloud project.
  Only the leak's pixels come from the model; the mask is the measured difference; each picture passes gates
  (leakcam-ml/README.md). A person in a picture: never sent, never a base.
- **Decisions by measurement:** the input's encoding (colour, CLAHE, a difference channel, the native resolution
  in tiles), the net and the loss are compared as variants, each trained on the same data and judged by the same
  report (the held-out real water found at a threshold no light-only pair crosses; small wet areas; the same under
  another light). The table of variants stays in `leakcam-ml/step4-change-long-train/README.md`.
- **The floor pairs** (wet, dry, camera failures, the held-out real poured water) stay in the ML project and are
  read in place (`LEAKCAM_ML`): the projects share conventions, not files.
- **State 2026-11-14:** firmware/NN.txt 2.3 and `leakcam-ml/step4-change-long-train/README.md`: the third net finds every
  held-out real puddle at a threshold no light-only pair crosses, small wet areas not yet; not on the board.

### 5.3.25 Small leaks first (user, 2026-11-14)

**Since 5.3.30 (decided 2026-11-17): the nets run on the server; the KPU rules here (no CPU layer, int8) no longer bind.**

**The ML side as a whole (decisions with their numbers, every result table, the data, what runs next, the gaps):
leakcam-ml/ML.txt.** This section and 5.3.24 hold the rules; ML.txt holds the state.

User: "we should concentrate trainings on small leak detections, it is super important for user, big leaks means
our device is useless already".

- **The goal:** the device earns its place by reporting a leak in its first hour: one hanging drop, a damp spot of a
  few centimetres, a hairline drip trail, a seep along a crack. A stain of half a metre has already done the damage.
- **The measure every change-net variant is judged by first:** the share of small wet areas (under 5 % of the
  frame, down to 0.3 %) found at a threshold that no dry or light-only pair crosses. The whole wet area found is
  only the second measure. A variant that finds more big leaks and fewer small ones is worse.
- **Data:** most of the made wet pictures are small kinds (`SMALL` in `leakcam-ml/step2-change-synthetic/
  data_generate_board.py`: single-hanging-drop, small-damp-spot, hairline-drip-trail, small-drop-cluster,
  pinhole-wet-halo, seam-seep, small-fresh-ring), made before the others, each with its mask; a small kind whose
  mask is over 0.4 % of the frame is rejected (not what was asked). The real poured water is also cut down to small
  areas in training and in the report (`small_wet`).
- **Where a leak comes from does not matter** (user, 2026-11-14: "we should judge by texture change, where leak
  comes from should be irrelevant"; "use augmentation, it is already clear we need it"): every training pair is
  turned by any angle, mirrored and scaled anew each time it is drawn, reference, current picture and labels
  together; nothing is multiplied on disk (`geom()` in `leakcam-ml/lib/change_net.py`).
- **The whole wet area is not a case** (user, 2026-11-14: "we dont care about whole wet area at all, it is
  unrealistic case, we have wide camera"): a leak is a small part of what a 222 degree lens sees. 90 % of the wet
  training pairs are cut to a disc of 0.1-6.5 % of the frame; the report's whole-area line is for the record only.
- **The input: reference, current and their difference in one pass** (measured, ML.txt 4.1): the only encoding of
  five that found a small area at the strict threshold (a 1.6 % disc: 11 %, the others 0 %).
- **No net layer on the K230's CPU** (user, 2026-11-14): a candidate is compiled and its layers counted before it
  is trained; 14 of the 16 compiled so far pass, nearest upsampling and the two-pass comparison head do not
  (ML.txt 4.3). Among the passing ones the most modern architecture is tried too.
- **The change net is not a leak detector** (user, 2026-11-14: "change net should pass non-light changes, shadows
  etc [filtered], and only server side big model should decide leak or not"). On the board it answers one
  question: did only the light change (the room's light, the LEDs, a shadow, a sun patch, the exposure), or the
  scene itself? Light only: nothing is sent. Anything else, water or not (a mark, a moved object, a cobweb, a
  repainted spot), is passed to the server, and only the server's big model says leak or no leak (5.3.22). So the
  net is never taught "what water looks like": its positives are any change of the surface, small first, and a
  non-water change it passes is correct, not a false alarm. Its errors are counted as: a real small change held
  back (the costly one), and a light-only change passed (costs one upload and the server's work, never an alarm).
- **The change net works on the camera's full frame, 2560x1920** (user, 2026-11-14: "go with fullframe then";
  1280x960 was decided the same day and replaced). A leak always starts small, and through this lens a small mark
  on a ceiling 2.5 m away is a few pixels: a 5 cm mark is about radius 4 px at 1280x960 and 8 px in the full
  frame. Measured (leakcam-ml/ML.txt 4.8, one run each): centimetre marks (5, 9, 16 cm) found with no light-only frame
  passed in 8 % at 1280x960 and 27 % in the full frame; the 16 cm mark 22 % against 60 %. The ceiling is the hard
  case: what is found there is found on every nearer surface. The net keeps its 320x240 input and its weights:
  the frame is 64 tiles (8x8), a 120x160 map in all. What this changes on the board, each to be built and
  measured: a check keeps the sensor's frame whole (cropped from 2592x1944 to 2560x1920, no binning); 64
  inferences per camera and check (0.5 ms each measured for the first net); the stored earlier picture of each
  camera (and of each time slot, 5.3.23) grows from 77 KB to 4.9 MB of grey (it stays grey with the colour input
  below: only the current picture is used in colour); the difference channels are computed
  on 64 times the pixels before the net (CPU arithmetic, to be timed against the battery budget); the first-stage
  picture comparison (imgdiff) must be as fine, or small marks never reach the net.
- **The net's input: five channels** (user, 2026-11-15: "switch to color picture we have plenty of space"): the
  current picture in colour (R, G, B) and two difference channels made before the net from the two grey pictures
  (the change of the gradient's direction; the difference of the locally normalised pictures), ML.txt 4.5 and
  4.8b. Measured on the trial data against the same with a grey picture (found at the strict threshold, means of
  4 and 3 trainings): marks of 5-16 cm 28 % against 25 % (inside the spread between trainings), patches of
  26-65 cm 57 % against 44 %, made ceiling leaks 7 against 8 of 30. CLAHE, colour inside the difference channels
  and other window sizes were measured too and are not used (level or worse). On the board: the current frame is
  needed in colour for the net (the stored earlier picture stays grey), the net's first layer takes 5 channels.
- **Consequences to measure, not assume** (5.3.24): at 320x240 a 0.03 % mark is a third of one cell of the net's
  15x20 map, so the native 2592x1944 frame in tiles and a finer map are the first variants to try; the board's
  first-stage picture comparison (imgdiff) must also be checked on small marks, since the net only runs on what it
  passes.
- **State 2026-11-14:** small areas are the weak point: the current net finds 0 % of areas under 5 % of the frame
  at the strict threshold (leakcam-ml/step4-change-long-train/README.md).

### 5.3.26 A leak spreads: follow-up checks with a growing pause (user, 2026-11-15; net trained on made series, not on the board)

**Since 5.3.30 (decided 2026-11-17): the follow-ups are asked by the server in its answer (`next`); the series is judged on the server.**

User: "good design could be to have series of measurements, to see water spreading over time. once first
candidate is detected, next check in 15 seconds, then next check in 1 minute, then 5 minutes. some exponential
backoff, and all these could be fed into network as well, to see vector of differences ... various pauses could
measure various speeds of leaks, some might be fast, another can be slow. fast are attempt to detect early, then
backoff can detect slower leaks."

- **The idea:** one picture against an earlier one says "something changed here". Water keeps changing: it
  spreads, in place, in one direction of time. A shadow moves or goes, a lamp stays as it is, an object put
  somewhere does not grow. So the first change is only a CANDIDATE, and the board looks again.
- **The schedule:** after a candidate, checks at 15 s, 1 min, 5 min, then on with a growing pause (25 min, 2 h)
  until the regular slot (5.3.23) takes over. The short pauses catch a fast leak while it is still small; the long
  ones catch a slow one, whose growth in 15 s is nothing. A follow-up that shows no further change at two pauses in
  a row ends the series.
- **What each follow-up is compared with:** the picture before the candidate (how far it has gone in all) and the
  picture of the follow-up before it (what the last pause added). The series is a vector of differences at one
  place, with the pauses known.
- **Why it also helps against light:** two pictures 15 s or a minute apart are taken in almost the same light, and
  with the LEDs in exactly the same light. The hardest part of the single comparison, a light change between
  slots hours apart (leakcam-ml/ML.txt 4.5), is nearly absent between follow-ups.
- **The net (decided 2026-11-15: "ok use maps"; measured in leakcam-ml/ML.txt 4.9):** two stages.
  1. *The change net* (5.3.25, 5.3.28), run on seven pairs of pictures of the same tile (the three pause pairs
     by the short-gap change net: 5.3.29, decided 2026-11-19). With P0 the
     picture before the candidate and C1..C4 the four checks (candidate, +15 s, +1 min, +5 min):
     P0-C1, P0-C2, P0-C3, P0-C4 ("how much is different from before, at each check") and C1-C2, C2-C3, C3-C4
     ("what each pause added"). Each run gives its 15x20 change map.
  2. *The series net:* the seven maps stacked as seven channels of one 15x20 picture, through two 3x3
     convolutions (32 filters each) and a 1x1 output: a 15x20 map "growing here". A few thousand weights; it sees a
     cell and its neighbours over the whole series, never the pictures themselves.
  The construction (layer shapes printed from the built nets; drawn also in the page "LEAKCAM change and series
  nets", https://claude.ai/artifact/QREJt1W9EcjCbbrjHY5qZA):

  ```
  pictures of one tile:  P0 (before)   C1 (candidate)   C2 (+15 s)   C3 (+1 min)   C4 (+5 min)
                           |              |                |            |             |
  stage 1, the change net (5.3.28), the same weights, seven runs:
     against before:   P0-C1   P0-C2   P0-C3   P0-C4      (a spot that widens from map to map)
     against the last: C1-C2   C2-C3   C3-C4              (only the new wet rim lights up)
                           |  each run: one 15x20 change map, 0..1
                           v
     seven maps stacked as channels           15 x 20 x 7
     3x3 conv, 32 filters, ReLU               15 x 20 x 32      2 048 weights
     3x3 conv, 32 filters, ReLU               15 x 20 x 32      9 248 weights
     1x1 conv, 1 filter, sigmoid "growing"    15 x 20 x 1          33 weights
  ```
  11 329 weights in all; each output cell sees 5 x 5 cells (80 x 80 pixels of the tile) across all seven maps.
  The candidate's own run is P0-C1, so a series costs six more change-net runs per candidate tile and one run of
  the small net.
  A static mark gives four equal "before" maps and three empty "pause" maps; light alone gives nothing in either;
  a growing mark gives "before" maps whose changed area widens and "pause" maps that light up at its rim, at the
  pauses its speed shows in. The board still does not decide "leak" (5.3.25): a growing change is passed to the
  server with the whole series, and the server's model decides. A change that appears and stays as it is (an
  object) is still passed once, as now.
- **Why this form** (trial data, 1000 test series of one tile, found at the strict threshold / with 1 % of the
  not-growing series let through): one comparison with no series 1 % / 6 %; the last check against the candidate
  only 0 % / 9 %; the pauses' differences stacked into one net 23-47 % / 55-60 %; the maps form 33-40 % / 60-62 %,
  the steadiest between trainings, the lowest on moving shadows, and it needs no second big net. By speed (maps,
  1 % let through): fast 60-62 %, medium 69-71 %, slow 51-54 %.
- **A mark that shrinks is wanted too, for moderate leaks** (user, 2026-11-16: "we need to detect not only growing
  but also shrinking because some leaks tend to shrunk over time but this is relevant to moderate leaks only"). The
  series net's answer is "changing size in place" (its output keeps the name `growing`). Moderate is taken as a mark
  from about 26 cm across (radius 20 px of the 1280 frame at 2.5 m; our reading, to be confirmed): the shrinking
  series are made only from that size up, a small mark only grows. Counted as wanted, the earlier figures were
  33-40 % strict / 60-62 % at 1 % let through; counted as not growing it was the hardest negative (fast leaks found
  0 % strict).
- **Telling a shadow from a leak** (user, 2026-11-16: "shadow and leaks grow differently ... some clever way of
  encoding data", "leaks shrink very differently from shadows", "we can judge by sun movement speed"). A sun shadow
  moves at the sun's speed (0.25 degrees a minute: its edge moves the object's distance from the surface x 0.0044 a
  minute, x 1-3 at a slant; on the board's picture, 3.5 mm a pixel at 2 m, 0.1-11 px a minute), steadily, in one
  direction, its shape kept: between two checks it leaves a thin pair of strips, darker in front and lighter behind,
  as wide as the pause is long (the 4 min pause about 5 times the 45 s one), and the floor behind it comes back. A
  cloud fades the whole shadow in place. A leak grows at its rim all round and darkens there only; a shrinking
  (drying) mark lightens evenly at its rim, keeps its centre and goes far slower; a wet cell stays wet. The change
  maps say only "changed", so the series net also gets, per 16x16 cell (a few sums on the CPU):
  *sign*, the log ratio of mean brightness for each pause pair (one-signed for a leak, a dark/light pair for a
  moving shadow, the same everywhere for a lamp), and *revert*, how much a cell that changed against P0 earlier
  no longer does; and *sign2*, per pause pair the share of the cell's pixels clearly darker and clearly lighter
  (a cell mean averages a moving shadow's thin strips away, the shares keep them). Measured as variants
  (leakcam-ml/ML.txt 4.10): *sign2* is kept (decided 2026-11-17, three seeds), *sign*, *revert* and *time* gave nothing
  on made data. The made shadows of the training were random jumps of up
  to 40 px; they are now sun shadows at that speed (a third with a cloud), and a few jumping ones (a person or a
  thing moving outside the view).
- **Time is part of the input** (user, 2026-11-16: "so we need to know also period what we are differing for, so
  each image should include timestamp", "which should be encoded to input", "and difference of timestamps should be
  encoded"). How much a mark or a shadow may change depends on the time between the two pictures (a sun shadow 5 px
  in 4 minutes is normal, in 15 s impossible; a leak's speed is size against time). So:
  - every picture carries its UTC capture time: the board's names already do (`<serial>-<unix>-p<N>.jpg`), the
    capture session keeps it as `-t<unix>` (ml-naming's one exception to "no clock times");
  - the series net gets, for each of its seven pairs, the difference of the two timestamps (log2 of the seconds,
    a plane beside the pair's change map); the made series have real-looking times (the checks at 15 s, 1 min,
    5 min each x 0.6-1.6, P0 1-24 h before), and the made leaks grow and dry with time (radius x sqrt(1 +- t/tau)),
    the sun shadows move with it;
  - no time of day, sun or time zone for the nets, and no time zone kept for the board (user 2026-11-20: "lets
    abandon sun input by time. always better judge by picture", "no need to store timezone no need to store time in
    user timezone"; 5.3.30): the pictures and every time stay UTC; the phone shows times in its own zone by itself.
  - **The most daylight there can be** (user, 2026-11-16: "then we can use time as well as good measure of how much
    maximum daylight can be present"). From UTC and the location, the sun's height h: below the horizon there is
    no daylight (a light change is a lamp, a moving sun shadow impossible); above it the most daylight is about
    sin(h) (clear sky; clouds and windows only lower it). Per board and camera, its own history gives the room's
    daylight envelope: the scene's brightness (from the camera's exposure and gain, fixed at the first frame:
    5.3.21) with the LEDs off, its highest seen at each sun height. Inputs then: sin(h), the sun's direction, the
    envelope at h and where the picture's own brightness stands against it. A change brighter than daylight could
    give at that hour is a lamp; daylight that changes faster than the sun can is a cloud or a curtain. Dropped
    2026-11-20 with the sun inputs (5.3.30): the light is judged from the picture.
  - **Both strategies, trained together** (user, 2026-11-16: "however if this is basement that could be pretty
    invariant, so we should train for both strategies"). A basement, a cellar or a utility room has no daylight:
    only lamps and the LEDs, its envelope flat. The made series and pairs come from both kinds of room (with windows:
    daylight with the sun's height, sun shadows; without: lamps only, steady), and the time, sun and envelope inputs
    are left out at random in training (and are "unknown" for a new board without history or without a location),
    so the nets work without them and use them where they say something. The board knows which kind it is in from
    its own envelope, not from the user.
  - **The camera's settings too** (user, 2026-11-16: "yes, same applies for exposure, white balance slots etc").
    Every picture carries what the board set for it: exposure time and analog gain (5.3.21: kept, still adapting),
    the white balance preset used (LEDs or room) and its four gains, LEDs on or off, the check slot (5.3.23). A
    brightness or colour change the settings alone explain is not a change of the surface. Stored IN the picture
    (EXIF, written by the board or by the server on receipt: DateTimeOriginal in UTC, ExposureTime, the gain, the
    white balance gains, LEDs and slot in a short JSON UserComment), so it travels with the file and needs no
    manifest; the name keeps only `-t<unix>`. Inputs per pair, like the timestamps: the log ratio of exposure x gain
    (the brightness change the settings make), the ratios of the white balance gains (R/G, B/G), same LEDs or not,
    same slot or not. Both strategies again: made pairs with and without a settings change (the made light already
    changes the gain; its settings planes are made to match), and the planes dropped at random in training and
    "unknown" where a picture has none (all the trial data), so the nets work with and without them.
- **Not solved:** a lamp switched during the checks and a hard-edged shadow that moves set the threshold. The
  LEDs' own light at the checks should make both smaller than in the made series; to be measured on the board.
- **Cost:** follow-ups happen only after a candidate. The 15 s and 1 min ones keep the K230 on (a boot costs more
  than the wait); from 5 min on the board sleeps between them. Each is a check of both cameras at the full frame.
  The budget per candidate and per day is to be set from ENERGY.txt once a check at the full frame is measured.
- **To decide when it is built:** how many follow-ups before the first report (report at the candidate and add
  the series, or wait for growth: the first loses no time, the second saves uploads); the pauses' exact values and
  the growth factor; what "no further change" is in cells.
- **ML side:** leakcam-ml/ML.txt 4.9 (the made sequences, the test by leak speed, what goes into the net).

### 5.3.27 The sensor stays 5 MP (OV5647) with the 222° lens (user, 2026-11-15)

**Since 5.3.31 (decided 2026-11-19): the lens is the motorised 120° one; the sensor (OV5647, 5 MP) stays.**

Asked because the change net finds a mark reliably only from about 48 pixels across in the full frame (ML.txt 4.8),
and a finer sensor or a narrower lens would put more pixels on a leak. Decided: neither, for now.

- **12 MP does not fit the K230.** The SDK's capture stage takes pictures at most 3840 wide
  (`VICAP_IMG_MAX_WIDTH`, mpp/include/comm/k_vicap_comm.h); IMX708 is 4608 wide, IMX477 4056, and there is no driver
  for either. The 13 MP OV13850 driver stops at 3840x2160 for the same reason.
- **The most the K230 takes is 8 MP** (3840x2160: IMX415, OV13850): 1.5 times finer than 2592 across. In the SDK
  both exist only as four-lane modes; the camera connectors J4/J5 are the Pi two-lane type. So: a new board
  revision (connectors, routing for two cameras; whether the K230D has the lanes for two four-lane cameras is NOT
  checked), a new driver setup, and 2.2 times the stored picture and the tiles to check.
- **A larger sensor needs a larger lens.** The 12 and 8 MP sensors have pixels of the same size as the OV5647 or
  larger (1.4-1.55 um); they are larger chips. The 222° M12 lens draws its circle for the 1/4" sensor: behind it a
  larger chip sees the room on the same number of pixels. A 220° lens for the larger format is bigger (the exterior
  is frozen) and about 15-40 EUR more a camera; with the sensor about 45-100 EUR a camera against about 9 EUR now
  (prices from memory, not looked up).
- **A narrower lens buys little and loses the all-round view** (the reason for 222°, section 2). The smallest
  mark found scales with the angle; at 2 m on the lens's axis, calculated from the trial results (ML.txt 4.8, not
  measured): 222° 14 cm (19 cm if the whole circle is on the sensor), 180° 12 cm, 160° 10 cm, 120° 8 cm with a
  third of the room unseen.
- **Cheaper ways first:** most surfaces under a sink or in a cabinet are within 1 m (every size above halves);
  the net on real small-leak pictures, a finer output map, the follow-up series (5.3.26).
- **To re-open** when real pictures through the mounted 222° lens show what size is found in the room: then
  8 MP on a next board revision is the one step up there is.

### 5.3.28 The change net's network: MobileNetV2-0.35 (decided 2026-11-15; numbers in leakcam-ml/ML.txt 4.3, 4.7, 4.8)

**Since 5.3.30 (decided 2026-11-17): the net is chosen anew without the board's limits; this MobileNetV2-0.35 is the baseline a server net must beat.**

The network stays what the board already runs: MobileNetV2, width 0.35, cut at block 13 (a 15x20 map of a 320x240
tile), ImageNet weights, the input channels of 5.3.25 (five since 2026-11-15; the comparisons below were run with the three of the grey-picture form). Every other network that fits was measured and none
is clearly better. The rule was set before the runs: a challenger must be above it on the centimetre marks by more
than the spread between two trainings of one net; otherwise the cheapest stays.

The construction for one 320x240 tile (a 2560x1920 picture is 8 x 8 = 64 tiles, the same weights on each;
shapes printed from the built net):

```
earlier picture P (stored, grey)    current picture C (colour)
          \                                  |
           +-- CPU: C to grey; from P and C:   |
           |     gradient-direction change     |
           |     locally normalised difference |
           v                                   v
input tile 240 x 320 x 5, uint8: R G B of C + the two differences (the net scales it itself)
Conv1 3x3 stride 2              120 x 160 x 16   TRAINED (ImageNet filters; the 2 extra channels start as their mean)
blocks 0-2                       60 x  80 x 8    ImageNet, kept
blocks 3-5                       30 x  40 x 16   ImageNet, kept
blocks 6-9                       15 x  20 x 24   ImageNet, kept
blocks 10-11                     15 x  20 x 32   ImageNet, kept
block 12 + block 13 expand       15 x  20 x 192  TRAINED          (backbone: 98 800 weights)
   |                                     |
   1x1 conv 64, 1x1 conv 64, 1x1 sigmoid 1x1 conv 32, average + max pool, dense sigmoid
   v                                     v
"change" map 15 x 20, 0..1               "unreliable" 0..1 (focus, fog, lens covered)
+ since 5.3.32 (2026-11-23): a box head on the same features: one rectangle x, y, w, h (0..1) + its score
(one cell = 16 x 16 pixels)              (about 23 000 weights in the two heads; int8 kmodel ~210 KB)
```

1. **Must run on the KPU alone** (5.3.25: a layer left on the CPU costs seconds a check). Compiled as int8 kmodels
   and the CPU operations counted: 19 of 20 candidates pass (MobileNet V1, V2, V3, V4, EfficientNet B0 and V2-B0, a
   plain conv net). Out: MobileNetV2 with an upsampling head (2 operations on the CPU), the two-pass comparison
   head (8), ConvNeXt-tiny (the compiler refuses it).
2. **At 1280x960 tiles, one run each** (26-65 cm patches found, strict): MobileNetV2-0.35 45 % (mean of 8 runs,
   39-54), V2-0.5 59 %, V3-small 42 %, V1-0.5 38 %, V3-small minimalistic 32 %; the cuts with a finer 30x40 map
   8-17 %. Only V2-0.5 was above the spread, so it went on to three seeds.
3. **At the full frame (2560x1920, 64 tiles), found at the strict threshold** (no light-only test frame above):

   | Net | Runs | 5 cm | 9 cm | 16 cm | The three | 26-65 cm | Made ceiling leaks of 30 | kmodel |
   |---|---|---|---|---|---|---|---|---|
   | **MobileNetV2-0.35** | 3 | 0, 0, 0 | 20, 15, 10 | 60, 60, 55 | 27, 25, 22 (mean 25) | 53, 53, 27 | 9, 8, 6 | 210 KB |
   | MobileNetV2-0.5 | 3 | 5, 10, 10 | 5, 15, 40 | 40, 50, 75 | 17, 25, 42 (mean 28) | 47, 37, 43 | 5, 10, 11 | 309 KB |
   | EfficientNet-B0 | 1 | 0 | 15 | 65 | 27 | 55 | 6 | 1390 KB |
   | EfficientNetV2-B0 | 1 | 5 | 5 | 65 | 25 | 40 | 6 | 1935 KB |
   | MobileNetV4-conv-small | 3 | 0, 0, 0 | 0, 0, 0 | 10, 5, 0 | 3, 2, 0 | 3, 15, 5 | 2, 3, 2 | 408 KB |

   Sizes are a mark's width at 2.5 m through the present lens (taken as 190° on the frame's width, not measured);
   percentages of 20 test frames a size, so one frame is 5 points.
4. **Why not the others.** V2-0.5: 28 % against 25 % on the centimetre marks while one net's own trainings spread
   over 17-42 %, for about twice the compute (an estimate from its width) on 64 tiles a check. The EfficientNets:
   level on the centimetre marks at 7 and 9 times the size, 2-3 times the training time. MobileNetV4: its training
   loss ends where V2-0.35's does (0.24 against 0.25) but on unseen light-only pictures it answers near 1 (strict
   threshold 0.995-0.999 against 0.84), so almost nothing gets above it.
5. **What the board gets:** the trained net compiled whole runs on the KPU alone (checked at the 1280x960
   training: 242 KB); the full-frame training is NOT yet compiled or timed on the board.
6. **Limits of this decision.** All of it is on the trial data (pasted floor water, pictures not through the
   222° lens; ML.txt 7): to re-check on real-lens pictures. The network is not what holds the centimetre marks at
   about a quarter: no candidate moved them. What could: real small leaks from the device, a finer output map, a
   loss that counts a mark, the follow-up series (5.3.26).

### 5.3.29 Two change nets: a long gap and a short gap (DECIDED, user, 2026-11-16 / 2026-11-19)

**Since 5.3.30 (decided 2026-11-17): both change nets and the series net run on the server; no kmodels.**

**DECIDED 2026-11-19 (user: "ok decided Best so far: two separate nets, not one joint net"; leakcam-ml/ML.txt 4.12):** two
change nets, both DINOv2-small with the last 4 blocks trained (5.3.30), trained apart: the **long-gap net** on pairs
1-24 h apart (any light change), the **short-gap net** on pairs 15 s - 5 min apart (the same light; half of its
light-only pairs carry a lamp, a cloud or a sun edge moving at the sun's speed; half of its changes a grown rim,
shrinking from 26 cm up). Measured on two test sets with times (long and short gaps), two seeds: one joint net
trained on both gaps lost the strict line in both seeds (one light-only frame at 1.0) and on each net's own
strength; only the short-gap training learns shrinking (46 % strict against 14-24 %); the long-gap net finds the
most new 5-16 cm marks. The sun's place (the time zone's reference point, the pair's UTC)
as input gave nothing on made light per picture; in made rooms over days it first looked better, but on the use
cases it lost to the pair alone and swung between seeds: dropped (user 2026-11-20, 5.3.30, ML.txt 4.13).

User: "to have different change net which detects changes from long times 1h, 6h etc and different net to detect
changes on short time intervals, probably use cases are a bit different?"

The two comparisons the board makes are different problems:

| | Long gap: a check slot against the one before (1 h, 6 h, a day; 5.3.23) | Short gap: the follow-ups after a candidate (15 s, 1 min, 5 min; 5.3.26) |
|---|---|---|
| Light between the two pictures | may be completely different: day and night, sun, lamps | nearly the same: the board's LEDs, seconds apart |
| What the net must ignore | light, shadows, white balance | the second shot's jitter only: noise, JPEG, a little exposure |
| What it must find | any new mark | the thin new rim of a mark that grew |
| Pairs in the series | P0-C1 .. P0-C4 | C1-C2, C2-C3, C3-C4 |

- **The plan (2026-11-16, board era; the construction since 2026-11-19: DINOv2-small, above):** two change nets of
  the same construction (5.3.28: MobileNetV2-0.35, five input channels, a 15x20 map), trained apart. The long-gap net is the one there is (trained with made light changes). The short-gap net
  is trained without light changes (both pictures in one light, the second jittered) and with growth: half of its
  changes are a mark already in the first picture that grew 1.15-1.6 times in radius, labelled only at the new rim;
  half of those from 26 cm up run backwards (the mark shrinks, the dried rim is the change).
  Paying nothing for light, it should be far more sensitive to small changes.
- **In the series (5.3.26):** the long net reads the four pairs against the picture before; the short net reads
  the three pauses. Decided 2026-11-17 (leakcam-ml/ML.txt 4.10, three seeds): the series net reads the long net's seven
  maps, the short net's three pause maps and *sign2* (10 maps + 6 planes); against sign2 with the long net alone +2
  strict / +5 at 99 % on growing marks and shrinking +4 in every seed. On the board: three more short-net runs
  per candidate tile (0.5 ms each).
- **1 h against 6 h is not split:** the same problem with a larger light change; to be checked on real slot
  pictures, not guessed.
- **Judged** (leakcam-ml/ML.txt 4.10) on the 1000 test series of 4.9: the pause pairs alone, by the long net and by the
  short net (does anything show between checks, by size and speed); then the series net with the short net on the
  pauses, two seeds, against 33-40 % strict / 60-62 % at 1 % let through. The risk: a lamp switched or a hard
  shadow moving between checks is a light change the short net never saw; if it fires on them, lamp switches go
  into its training as "same".
- **The server holds both nets** (board era: two kmodels on the KPU, retired by 5.3.30).
- **Folders (ml-naming):** `leakcam-ml/lib/` the shared code (`daylight.py`: the sun and the timed light), both nets
  from `leakcam-ml/step4-change-long-train/model_train_long_dinov2.py --gap long | short --timed 1` (test sets
  `output/test-2560-long-timed`, `-short-timed`). The board-era step4-step6 folders are gone; the series net is to
  be rebuilt on the DINOv2 nets.

**Training data for small changes.** Every small mark trained or tested so far is made: real floor water from
another camera (640x480) or a made ceiling leak, scaled down to a few centimetres and put into a dry picture. A
real drop of a few millimetres to a 5 cm spot does not look like a big puddle made small: a bright point of light on
it, a dark ring, a thin trail. And no real short-gap pair exists at all. The data that fits both nets is one capture
session under the device (`leakcam-ml/step1-change-real/data_capture_session.py`, extended):

- the steps it has: dry, light only, one drop, a cluster, a 5 cm spot, a 15 cm trail, a 10 cm patch, drying; each
  with the LEDs and in the room's light, both cameras, at full resolution;
- added: after each step, shots at +15 s, +1 min and +5 min with nothing touched (real short-gap pairs: real
  noise, real exposure jitter, a drop still spreading), and the steps one after another as a real growth series;
- on several surfaces (painted ceiling, tiles, wood, a pipe) and in two or three room lights.

It is the held-out test of both nets first (real small marks are what decides), and training data once there is
enough of it. It needs the 222° lens and camera mounted (picture generation is stopped until then, leakcam-ml/ML.txt 7),
the board on the bench, and a person with a syringe for about an hour per surface.

### 5.3.30 Change detection on the server; the board takes and sends pictures (DECIDED, user, 2026-11-17)

User: "ok decided go serverside, and transfer all our design there for change detection and choose better net, dont
be constrained. update all usecases please focus test should also be done on server side now"; "update design and
mark as decided"; "board will wait for server answer having next wake period, if leak present then server should
make wakes every 15 seconds in case user might want to have live video etc".

**Decided. This section overrides the board-side parts of 5.3.8, 5.3.12, 5.3.17, 5.3.18, 5.3.22, 5.3.23 and
5.3.25-5.3.29** (each carries a pointer here). Why (estimates, ENERGY.txt): an upload of both cameras' full
pictures (~1-2 MB each, a guess; TCP up 17.1 Mbit/s measured, SPEEDS.txt) adds ~1-2 s of K230 time at ~215 mA,
~0.1-0.15 mAh a check, beside 0.86 mAh a day of sleep; the follow-up pictures must be taken either way; the per-slot "before" pictures and the water judge are on the server already; every check's real
pictures become training data (all numbers so far are on made data); the nets are free of the KPU's limits (int8,
every layer on the KPU, ~210 KB, no upsampling, no two-pass head) and change without a board update.

**The board: takes, sends, waits for the answer.**
- **A leak check** (the slot's RTC wake, 5.3.23; the probe; humidity; `CHECK`; asked by the server; a follow-up;
  never a K230 start for USB or setup alone, and never in the setup firmware): the K230 takes both
  cameras at the full frame (2592x1944) with the slot's exposure and white balance (5.3.21, 5.3.23), writes each
  picture's settings into it (EXIF: DateTimeOriginal UTC, ExposureTime, gain, white balance preset and gains, LEDs,
  slot; 5.3.26) and uploads both (`POST /v1/devices/<id>/check`, through the BL616's bridge). Nothing is compared,
  scored or kept on the board: no history files, no imgdiff, no change net, no kmodel, no focus score, no `dark`
  test, no ignore mask.
- **It waits for the server's answer** before it powers off (user: "board will wait for server answer having next
  wake period"). The server judges the pictures before it answers (below) and the answer carries what comes next:
  `{"next": <s>}`: when to take the next pictures, counted from the answer's arrival at the K230 (a follow-up at
  15 s, 1 min, 5 min ...; absent = no follow-up, the next slot), and the check-in interval as every check-in's answer
  does (`checkin`, 5.3.12). A follow-up of 60 s or less keeps the K230 on (a boot costs more than the wait); a later
  one is an RTC wake of the BL616. A slot start that comes before `next` runs its own check as usual; its answer
  sets the following wake (a follow-up never moves the slots).
- **How long it waits (ours):** at most 20 s after the upload's end (the server aims at 5 s); then the check is
  `noserver`. The job's time cap (`JOB_MAX_MS`, 60 s) is per check (capture + upload + answer), not per series:
  each follow-up kept on starts it anew.
- **A leak found:** the answer that raises it also carries the leak record's capture (`capture` kind `leak`: 4
  pictures + the 15 s video, 5.3.13), done by the K230 while it is still on, before `DONE`. **Built for now
  (2026-11-18): the record waits at the server for the board's next check-in, which the answer's `checkin` 15 s
  brings within 15 s (the BL616 moves its check-in sooner at once); taking it before `DONE` is a later step.**
- **The answer goes to the BL616 at once, over the UART link** (user, 2026-11-17: "after image upload we should
  send new wake time immediately to bl616 try uart link perhaps"): the K230 sends
  `DONE,<cam0>,<cam1>,n=<next s>,c=<checkin s>` (5.4; the two fields tagged, so a K230 and a BL616 of different
  releases never read the old `DONE`'s focus % as seconds: an untagged field is ignored) the moment the answer
  arrives; the BL616 ACKs, sets its RTC wake for the next pictures and
  its check-in interval from it, and (on battery, no follow-up within a minute) cuts the K230's power and sleeps.
  No extra check-in of the BL616 to learn them: the K230's upload already went through the server, and the UART
  answers in milliseconds. `n=-1` = no follow-up, the next slot; a follow-up within a minute keeps the K230 on,
  `DONE` is sent after each check, a kept-on follow-up's too (built
  2026-11-18: the BL616 then knows the K230 stays on, and its 60 s job cap starts again from the follow-up's time). The BL616 keeps `next` in HBN RAM like the other dues (5.3.12), so a reset
  between the answer and the wake loses nothing. A K230 that gets no answer (the server away) sends
  `DONE,noserver,noserver,n=-1,c=-1`: the BL616 keeps its own intervals.
- **The job field** of the check-in (5.3.10) becomes the upload's result per camera: `sent`, `failed` (no picture),
  `noserver`; the verdicts `same/light/changed/new/dark/ignored/unfocused` and the focus percentages leave the board.
- **No server, no camera judgement:** a check that cannot reach the server is logged (`noserver`), the pictures are
  dropped (no store-and-forward). The probe and the 85 %RH alarm still raise a leak on the board without the
  server (5.3.6, 5.3.15). Accepted by the decision.
- **A leak open: wakes every 15 s** (user, 2026-11-17; was 30 s, 5.3.13): while a leak is open the server answers
  every check-in with `checkin` 15 s, so a live video, photo or video the person asks for starts within 15 s. The
  backoff of 5.3.13 stays with the first step at 15 s: the first day every 15 s (~240 mAh a day scaled from the
  measured 60 mAh at one a minute: a 1000 mAh cell lasts about four days of it), the second day every minute, the
  third every 5 min, then the normal check-in; a request from the app starts 15 s again; Not a leak / all clear ends
  it at once. These check-ins are the wake mode's own (5.3.13: the BL616 in BLE sleep, the K230 off); `DONE` and `next`
  belong to leak checks only.

**The server: everything that judges.** Per picture, at its upload, before the answer:
1. **Is the picture usable?** (moved from the K230, 5.3.17/5.3.18): `dark` (mean grey below 16 of 255 with the
   exposure at its end, from the EXIF); the **focus score** (the same Tenengrad over the 70 tiles of 256x256, on the
   decoded picture's grey) against the camera's focus reference, below 60 % on 3 LED-lit checks in a row =
   `unfocused`; no reference = `untuned`; the change net's `unreliable` (fog, smudge, a covered lens). Each flags the
   camera and is told once (the `focus` push), as before. An ignored camera (5.3.18) is still sent by the board and
   skipped here: the ignore mask stays on the server only.
2. **The long-gap change net** against the camera's "before" of the same slot (5.3.23; the history moves from the
   K230's flash to `media/base/<device>-cam<N>-<HHMM>-led.jpg` / `-room.jpg`): a change map of the whole frame. Light only: the picture
   becomes the slot's "before" (as the K230's history renewal did), the answer is the next slot. A check off its
   slot (the probe, humidity, asked) is judged against the nearest slot's "before" and renews nothing (5.3.23).
3. **A candidate** (a change that is not light): the answer asks for follow-ups (15 s, 1 min, 5 min, then 25 min and
   2 h, 5.3.26); each is judged on arrival: the long net against "before", the short-gap net against the follow-up
   before it, and the **series net** over all of them (the maps, `sign2`, the timestamps' gaps, the settings) ->
   "changing size in place".
4. **The decision:** the series' changing-size cells and the candidate's crops go to the water judge (5.3.22); a
   leak is raised as there. A change that stays as it is (an object) is judged once and becomes the "before".
- **The answer must come quickly:** the K230 waits on it, and a candidate's 15 s follow-up depends on it. Target:
  the answer within 5 s of the upload's end on the server's machine; measured before a net is taken.
- **The focus session** (5.3.17) is scored on the server too: the K230 only streams (H.265, an IDR each second: the
  encoder's GOP set to 15 frames; the recording test146 replays has one only every 90 and is to be made again); the
  server decodes the key frames, scores each over the 70 tiles and sends `FOC,<cam>,<seq>,<score>` in the relay to the
  app as the K230 did; Apply keeps the reference on the server (`focus_ref.json` per device and camera). The guide,
  the screen and the commands stay as in 5.3.17; k230_app/main/focus.c keeps only the stream.

**The net: chosen by measurement, without the board's limits** (user: "choose better net, dont be constrained").
The KPU rules of 5.3.25 / 5.3.28 no longer apply: float32, any layer, any size the server answers in time with,
finer maps (upsampling heads), two-pass comparison heads, whole frames. The judging stays: the same test sets and
report (strict and at 99 %, the centimetre marks first, ML.txt 4.8 / 4.10), several seeds, a challenger must beat
the board-era net by more than the spread. First proof of concept (2026-11-17): a frozen DINOv2 with no training
(the per-patch feature change between the two pictures), `leakcam-ml/step4-change-long-train/model_server_dinov2.py`;
results ML.txt 4.11: it fails (light moves the untrained features as much as water). Then the board-era training without the KPU's limits: **MobileNetV2 width 1.0 (677 k weights) is the server's long-gap net for now (2026-11-18)**: 5-16 cm marks found strict 35 % (mean of 3 seeds, 28-45) against 25 % (22-27) for the board-era net, 26-65 cm level, made ceiling leaks 11 against 8 of 30; 1.06 s a full frame on a 5-core CPU. A finer 30x40 map gained nothing. **Decided 2026-11-18 (ML.txt 4.11, GPU machine): the long-gap net is a pretrained DINOv2-small with its last 4 blocks and a comparison head trained** on the same made pairs: 5-16 cm marks found strict 63 % (mean of 2 seeds: 50, 77) against 41 % for MobileNetV2-1.0 at 24 epochs and 22 % for the board-era net, 26-65 cm 84 % (58, 67), the 5 cm mark 40 % (0, 5). Frozen it found 27 %, every block trained 2 %. A full frame pair takes 2.5 s on an L4 GPU, several times that on a CPU: serving it needs a GPU (or a cheap CPU net answering first, the DINOv2 net on candidates). Further candidates: DINOv2 features with a trained head, MobileNetV2-1.0 / EfficientNet-B3 /
ConvNeXt-tiny with a 30x40 or 60x80 map, the current net in float as the baseline.

**Built 2026-11-18** (user: "implement now tests and change design toward server model, put whatever current trained
model best on server"; "implement waiting for server decision before shutting down, and implement communication of
next wake from k230 to bl616"):
- **Where to upload:** the BL616's `CHECK,<why>,<device>,<host>,<port>,<slot>` (slot: the RTC check's time of day to
  the nearest 30 min, HHMM UTC; `-` off-slot), sent after the WAKE of every session started for a check; the K230
  checks only when asked (bl616_full/leak_check.c, k230_app/main/job.c).
- **The K230 (job.c):** both native frames to JPEG (the video encoder, quality 90, the moment in EXIF), one
  `POST /v1/devices/<id>/check` (camera 0's JPEG then camera 1's, `X-Cam0-Length`, `X-Slot`, `X-Taken`), the answer
  waited for up to 20 s (http_post_answer), `DONE,<sent|failed|noserver>x2,n=,c=`; a follow-up of 60 s or less taken
  itself. imgdiff, the histories, the board's dark test and its focus judging in checks are gone. Not yet: the EXIF
  settings beyond the time, the leak record before `DONE`, focus.c's stream-only form (the session still scores on
  the board; its `focus_ref` file stays until the server keeps the reference).
- **The BL616 (leak_check.c):** `c=` -> the check-in interval at once (presence_checkin(): a shorter one moves the next
  check-in sooner), `n=` over 60 s -> the RTC wake in HBN RAM, `n=` up to 60 s -> the K230 kept on, the job cap from
  the follow-up's time; otherwise the K230 off on battery as before.
- **The server (server/check.go, tests in check_test.go):** usable (failed, ignored, dark: mean below 16), the change
  service (server/change/change.py, 127.0.0.1:8092, `LEAKCAM_CHANGE`: DINOv2-small tune4 seed 1 exported to ONNX by
  leakcam-ml/step4-change-long-train/model_export_onnx.py, the "before" features kept), `unreliable` from 0.5, a candidate
  from 0.957 (above every light-only test frame, strict), the follow-ups at 15 s, 1 min, 5 min, 25 min, 2 h each to the
  water judge; water opens the leak; a change that stays without water becomes the slot's "before" after the last;
  a change gone ends it. Every check's pictures kept in media/check/ (training data). Not yet: the short-gap and
  series nets (the water judge decides alone), the focus score on the server, EXIF read.
- **The answer time on the bench PC (measured 2026-11-18, i7-7700K, 4 cores, no usable GPU):** the backbone takes
  24.2 s for one picture's 64 tiles in onnxruntime, 15.5 s in OpenVINO (now used; the same scores, f32 pinned); a
  check has a new picture from each camera, so ~29 s (14.3 s each, 2026-11-19) with both "befores" kept, ~45 s without.
  The K230 waits 45 s on the bench PC (`ANSWER_WAIT_S`, user 2026-11-18: "let the board wait about 45 s while we're on
  the PC"), the server judges within 42 s (`CheckS`). **Every slot's "before" has its features kept on disk**
  (server/change/kept/<dev>-cam<N>-<slot>.npy + .sha, 39 MB each, change.py `X-Before`; 2026-11-19): in memory (8
  kept) they were gone by the slot's next check, which then computed both pictures (~27 s a camera) and left the other
  camera `unjudged` past 42 s (06:45 and 06:59 UTC). The server sends a new or renewed "before" to the service at once
  in the background (check.go warmUp), so the next check finds it. Serving the DINOv2 net in the design's 20 s (aim
  5 s) needs a GPU (2.5 s a pair on an L4); each 10 s of the board's wait costs ~0.6 mAh of K230 time per check.
  **Open: the user's choice.**
- **Board tests answer with mocks (user, 2026-11-18: "use mock answers for server asap", "only few tests do real net"):**
  `PUT /v1/devices/<id>/check-answer` fixes the server's answer (next, checkin, a delay) for one device; the real net
  runs only in the tests that judge pictures (test144, the server's TestCheck* with stand-ins for speed).
- **One net, no MobileNet (user, 2026-11-18: "single arch please, no any mobilenet anymore, we need to select one
  best net"):** DINOv2-small with its last 4 blocks trained is the only change-net architecture; no CPU first tier.
  The MobileNet models (the board-era long net, MobileNetV2-1.0, the short-gap and series nets) are deleted; the
  short-gap and series nets are to be rebuilt on the same DINOv2 backbone.

**What goes from the board** (to remove when the K230 program is rewritten for this; tests 137, 144, 146, 013, 103
change accordingly): job.c's comparison and history files, imgdiff, change.cc and the kmodel load, wb/exposure
stay; focus.c's scoring and reference; the `dark` test; the ignore mask in flash and the `ignore` capture kind;
leakcam-ml/step7-change-kmodel/ (no kmodel is built).

**Tests on the server** (Go, `server/`): the check upload judged and answered with `next`; a candidate answered with
the follow-up schedule (`next`); light only renews the slot's "before" (an off-slot check never); `dark`, `unfocused`, `untuned` flagged from uploaded
pictures; an ignored camera skipped; the focus score from a stream's key frames; a leak open -> `checkin` 15 s and
the backoff (tests/test152). On the board: test153 (`DONE` with `n=`/`c=` sets the BL616's RTC wake and interval at
once, survives a reset in HBN RAM, `noserver` keeps the BL616's own), test137 (the job takes, sends and waits), test146 (the focus stream scored on the
server), test103 (timing: capture + upload + answer), test102 (current of a check with its upload).

**No sun, time-zone or time inputs in the change nets: the light is judged from the picture (DECIDED, user,
2026-11-20: "ok, lets abandon sun input by time. always better judge by picture"; replaces the 2026-11-19 decision
to add them).** Measured on the use cases (leakcam-ml/ML.txt 4.13 round 3, 2026-11-19): the pair alone was best (TINY 64 %,
SMALL 89 % found at the strict line), the sun inputs swung between seeds (0 % and 38 % TINY strict) and the history
picture broke the light-only pairs (median 0.93, 0 % found). The served long-gap net (no sun) stays; the work goes
into that net (user: "concentrate on more experiment with that net"). The two sides split the work (user
2026-11-20: "KPU will tell you how much daylight instead for taking best picture. once picture taken backend net
should concentrate on finding differences from pictures taken, it will recognize sun by itself"): the board's KPU
judges the light (how much daylight, which lamps, per block: 5.3.21) only to take the best picture; the server's
change net judges the differences between the two pictures alone, a sun patch or a shadow included. No time zone
is kept anywhere (user 2026-11-20: "no need to store timezone no need to store time in user timezone"): times are
UTC.

### 5.3.31 The primary camera: motorised focus (VCM), 120 degrees (DECIDED, user, 2026-11-19)

User: "motorized focus is killer feature even lens are not so wide, it is much more usefull to end customer. so make
this primary design now"; "will test fisheye on one side and motorized focus on the other side". Ordered 2026-11-19:
5 x OV5647 "AF-120 Degrees" (EXTERNAL_PARTS.md part 6). Supersedes for the product: section 2's View (two 222 degree
fisheyes), 5.3.27's "the 222 degree lens stays", and 5.3.17's hand tuning for these cameras.

- **The camera:** the same OV5647 (driver, ISP, pictures unchanged) on a Pi v1.3-format board with a phone-type lens
  in a voice-coil can, focus driver DW9714 (I2C 0x0C, a 10-bit current; to confirm on arrival), 120 degrees. No VCM
  lens wider than 120 degrees exists for the OV5647: a coil moves only a small lens, not an M12 or a fisheye.
- **Why it wins for the customer:** sharp at every distance by itself: no "tune focus" step for the person, no lens
  turned by hand, no soft far corner (5.3.17's near-and-far problem goes away: the board focuses where it looks).
  And about 1.7 times finer on what it sees: the smallest mark found at 2 m drops from ~14 cm (222 degrees) to ~8 cm
  (5.3.27's scaling, calculated, not measured).
- **What it costs:** the view. Two 120 degree cones back to back see about half of the sphere (each cone 25 %), not
  all of it: the unit must be aimed (the floor, the sink cabinet), and a leak outside both cones is not seen. The
  "spherical coverage is a hard requirement" of section 2 is relaxed by this decision.
- **Typical orientation** (user, 2026-11-20): one camera mostly down (the floor and what stands on it), the other
  mostly up (the ceiling and the pipes under it); "mostly": tilted, not exactly vertical. Places are as often
  crowded (a boiler, shelving, pipes, meters filling much of the view) as spacious (open, at most one fixed thing):
  the made training scenes are half and half (user 2026-11-20: "crowded and spatios images 50% by 50%"). Distances: the bottom
  camera mostly close range, 15 cm to 1 m from the floor; the top camera mostly 40 cm to 3 m from the ceiling. The made training scenes
  follow it (ML.txt 3c, the views).
- **Focus is the photographer's** (5.3.21): contrast autofocus on the tile scores the board already has (5.3.17's 70
  tiles), the KPU picking where to focus (the floor first, small leaks). With a motor, focus stacking becomes
  possible too (shots at two focus positions, the sharpest tiles of each), and frame stacking (`stack=`) works at any
  focus.
- **The before and the now must match:** a change net compares two pictures; a different focus between them reads as
  a change. Each slot's focus position is kept with its "before" and used again for its check (the shot line says
  it, `af=`); the board refocuses only when the score has dropped (a moved board, a new scene), and the server then
  takes the new picture as the "before" rather than judging it.
- **Power:** the coil draws current only while it holds the lens off its rest (DW9714: up to ~100 mA at full code,
  far less at mid range), so only during a shot: to be measured on arrival (battery budget, ENERGY.txt).
- **Mechanics:** the lens stands out of the enclosure (user 2026-11-19: "need to adjust mechanical stuff to stick
  this camera out of plastic"): a change of the frozen exterior, asked for by the user. Waits for the module's
  measured outline (the VCM can's size and height), then the base/cover openings in SolidWorks.
- **Both cameras motorised** (user, 2026-12-16: "both cameras will be motorized focus"): the enclosure is built for
  two of these modules, top and bottom; the 222 degree fisheye (part 4) no longer has to fit it. (Before: one side
  fisheye, the other this camera, as a bench comparison.)
- **The change net** was trained and judged on 222 degree frames (leakcam-ml/ML.txt): a 120 degree view needs its own check
  (and likely data) once real pictures exist.
- **To build, in order:** the DW9714 driver on the K230 (I2C on each camera's bus), the contrast autofocus and its
  test, the slot's focus position kept, the enclosure openings for both cameras.

- **As built, 2026-12-20 (tests/test162; passed with the protective film still on the lenses, not yet passed without it):**
  - *The motors* (vcm.c): both modules answer at I2C 0x0C on their camera's bus (slot 0 /dev/i2c0, slot 1
    /dev/i2c4), driven as a DW9714 (10-bit code 0..1023, two bytes); found at the cameras' open, a camera without one
    is said once and its lens left alone. A position is always reached from below: a move down (or the first move)
    goes to 0 first, rests 60 ms, then goes to the code, and the frames after such a move wait longer (AF_REST 4
    frames in the sweep, 300 ms for `af=`). That is the usual practice against a voice coil's hysteresis; its size
    on these modules is not measured.
  - *The autofocus* (af.c, job.c): one sweep of the lens before the shot, the range in steps (64: 16 positions),
    every position's 70 tile scores kept (focus.c), then the 6 quarter steps round each camera's best. The pick: the
    position at which the most tiles WITH DETAIL have at least 90 % of their own best score (the same sharpness to
    the eye), the higher sum of score / best deciding a tie; of positions as good (the same number of tiles, the sum
    within 2 %) the lowest code wins, so a view that is sharp over a range of positions keeps the lens nearest its
    rest. A tile has detail when its best score is at least 1.5
    times its lowest and at least 1 point: a plain wall, grain and a lens that did not move pick nothing, the lens
    then stays at rest. "The most of the picture sharp", not "the sharpest spot": one near object does not take the
    focus from the room behind it.
  - *Where it runs today:* only by the test tokens `afstep=<n>` (the sweep) and `af=<code>` (both lenses held); the
    shot line carries the position used (`af=`). The sweep costs 6-13 s of a leak check (22 positions, each a
    settled frame of both cameras), so the product does not sweep at every check: to build next, the pick kept per
    slot with its "before" (above) and the sweep only at setup, after a move, or when the kept position's score drops.
  - *Measured* (the bench as it lay, a dim ceiling view). With the film on: cam1 picked 448 then 432 in two sweeps,
    10 of its 19 tiles with detail sharp at once; its picture's edge 8.30 against 5.66 / 7.67 / 6.45 / 5.87 with the
    lens held at 0 / 341 / 682 / 1023; cam0 not judged. Without the film (the same day): cam1's edge about 14, picks
    480-528; cam0 picks 0 in every sweep (its scores are flat from 0 to 320 and fall from 384: edge about 12 at rest,
    about 1.4 at 682 and 1023). Open: in the last run one lens code gave different edge in two shots (cam0 at 0:
    11.88 and 5.87), most likely the view changed during the run; the test is to be run again on a still bench.
    Pictures of one view are compared under one common lamp mask (the board's mask can differ by a block between
    shots, and `edge` then covers different areas).
  - *Decided (user, 2026-12-20):* one lens position is not the goal. "Our priority is surfaces" (floor, walls,
    ceiling), not clutter close to the lens; a view takes "range of focuses. 2..3", merged into one picture; the
    photographer net decides the positions ("thats why we need to have dmn NN to decide"), the sweep being the
    baseline and the source of its labels. A lamp into the camera with things close to the lens is a fair scene: the
    best picture is required there too: "it is realistic scenario when cover will look thru some wires, some
    pipes, etc and still need to focus on surfaces". Tried on the recorded bench view (cam1, clutter at a few cm and the ceiling
    behind): the shots at codes 0, 384 and 512 merged on the host (tools/test-runner/focus_sweep.py `merge`) show
    the ceiling, the wires and the near parts sharp at once, which no single shot does. The picture grows with the
    lens code (+7 % from rest to 512), so the shots are aligned first and the result is the area they share
    (2414 x 1798 of 2592 x 1936).
  - *The merge runs on the board* (user, 2026-12-20: "Board (K230)"; the full sweep stays: "you can do full sweep if
    this is easier, 8sec is not a problem"). As built (tests/test163: pass on the board, one view):
    - *Positions* (af.c `af_stack`, the host's twin focus_sweep.py `stack`): the lens at rest always first; then up
      to two codes, each the one serving the most tiles with detail no earlier one serves, at least a tenth of them
      and at least 2 tiles, the lower code on a draw; none among the codes at which the lens has not left its rest.
      The scores are kept as logged (tenths) and a tie counts as reached, so both twins decide the same.
    - *The shots* (vicap_cap.c `cap_focus_begin` / `add` / `end`, job.c): the rest shot is taken as any shot
      (exposure, white balance, LEDs), copied to plain memory (7.6 MB) and its frame given back: the channel's two
      output buffers give no second frame while one is held (tests/test159). A camera at a time: the lens to each
      further position, the frame after its settling frames merged into the copy, then the copy written into a
      fresh frame of the camera, which the JPEG encoder takes. The LEDs stay as they are.
    - *The merge* (afmerge.c): the shot is fitted to the rest picture (a scale about the centre and a shift, by
      correlation of blurred 1/8 and 1/2 size copies, the scale searched within 2 % of the lens's law
      1 + 0.00025 x (code - 230)); a 64-pixel block is taken from it when its sharpness there is over 1.15 times
      the block's and at least 1 level more; taken blocks are resampled into the rest picture's geometry (UV too),
      blended linearly between block centres. The picture keeps the whole frame, no crop. No fit (correlation
      under 0.6), no frame or no memory: the picture stays as merged so far, at least the rest shot.
    - *Told to the server:* the shot line's `afs=<rest>/<code>:<blocks>/<code>:<blocks>` beside `af=`.
    - *Measured* (cam1, wires and the board's edge before the ceiling): positions 0 / 416 / 464, size fits 1.0480
      and 1.0602, 47 + 36 blocks taken; against the rest shot 65 blocks sharper and 8 less sharp of 275 with
      detail; 1.65 s a merge step (the lens move and settling included), the check 13.2 s with its sweep, the LEDs
      on 12.5 s of it. cam0 (the ceiling alone): one position, no merge.
    - *Where it runs today:* only with the test tokens `afstep=<n>` and `afmerge=<n>`. To build: a normal check
      asks for it (the sweep only when the view changed, else the kept positions), and the energy (the LEDs' time).
    - *The net does not choose the positions:* three variants of the photographer net's focus head, trained on
      made frames, were wrong on all 6 recorded real views (leakcam-ml step0-photographer-train/README.md); the
      sweep's rule stays.
  - *The lens's state* (user, 2026-12-20: "i need net to output how dirty lens is in percentages", "all this to be
    uploaded in metadata to server", "to rise alert about cleaning lens"): the photographer net's dirt head gives
    per block (7 x 10) dirty or clean; the shot line carries `dirt=<percent>` (the dirty blocks' share). The server
    keeps each camera's last value with the device (`lens`: pct, at, told; server/lens.go) and sends one "lens"
    push after LensDirtyN 2 checks in a row at LensDirtyPct 10 or more (both provisional), again only after a clean
    check; the app shows it as a quiet notification like a focus problem. Built 2026-12-20: the server part with
    its tests, the app's notification, the training (leakcam-ml `model_train_photographer_dirt.py`, made dirt). Not
    built: the net on the KPU and `dirt=` in the shot line; no real dirty-lens pictures yet.
  - *Not built yet:* the kept positions per slot; the motor's current.

### 5.3.32 Every leak net also says where to look: a rectangle (DECIDED, user, 2026-11-23)

User: "neural net should also output some rect where to look for leak along its outputs".

- **What:** beside its present outputs (the change map, `unreliable`; the series net's `growing` map), every net that
  judges a change for a leak (the server's long-gap net, the short-gap net, the series net, 5.3.29 / 5.3.26) has a
  box head: one rectangle per camera picture, `x, y, w, h` as fractions of the picture (0..1, top-left origin) and its
  own score 0..1 ("there is something to look at here"). One rectangle, the most leak-like change; more than one
  only if real pictures show that one is not enough.
- **Why a head, not the map:** the change map's cells are 16 x 16 pixels of a 320 x 240 tile (5.3.25), a coarse,
  noisy outline; the box is regressed directly, finer than a cell, and is what the user and the follow-ups need.
- **Training labels, nothing new to store:** the box of the pixels of the leak's `-mask.jpg` (the data already has a
  mask beside every leak picture: the relit Nano Banana leaks, the shader series, the marks); in a series the
  newest frame's mask (where it has got to). Dry, light-only and other changes: no box, score 0, only the score
  trained (the box loss counts on leaks only: L1 + GIoU). Derived at load time from the mask (naming: no manifest).
- **Judged:** IoU with the mask's box on the test set's leaks, per size (5-16 cm, 26-65 cm) beside the found rates;
  a box that misses the leak (IoU < 0.1) counts as a miss for the box, even when the verdict is right.
- **Used for:**
  - the user (user: "we will show to user that rect in red, so we can find leak easier visually"): the app draws the
    rectangle in red on the camera's picture, in the leak alert (5.3.13) and in every check picture shown, so a
    few-centimetre leak is found at a glance; the picture opens zoomed out enough to show the room around the red
    rectangle (where in the room), one tap zooms into it;
  - the follow-ups (5.3.26): the server's answer names the rectangle; the board's photographer (the KPU
    photographer, 5.3.21) focuses (VCM, 5.3.31) and exposes for it, the LEDs aimed by its block;
  - the leak video (15 s): framed or cropped to it on the server.
- **Cost:** a few hundred weights on the shared features (a 1x1 conv + pooling + dense 5); the server returns it with
  the verdict (check answer and leak record: `rect` per camera, absent when the score is below 0.5).

### 5.3.33 Growing water is the change nets' first use case; shadows are told apart by how they move (DECIDED, user, 2026-12-15)

User: "add shadow training to teach net separating water from shadows and especially moving water from moving
shadows"; "they move differently"; "5 minutes will not move shadown by much, while leak will grow"; "in constant
light shadows alwayts stay same"; "growing water traning should be priority! becase this is the most im0portant
use caqse, add to design".

**Decided.** A leak is water that grows. That is what the change nets (5.3.29) are trained and judged on first;
a wet-looking patch alone is not enough, a soft shadow looks the same in one picture.

- **Water** stays where it was and spreads: wet in the earlier picture, wet over a larger area in the later one.
  The change is the newly wet area. Seconds to minutes apart (the follow-ups, 5.3.26) a leak has grown.
- **A shadow** never grows from its own place. In constant light (the follow-ups: the same lamp, minutes apart)
  it is the same in both pictures. When the light changed (slots hours apart) it appears, leaves, or slides as a
  whole and leaves nothing behind; minutes apart it has hardly moved.
- **Training (leakcam-ml/lib/scenes.py, ML.txt 4.21):** half of the water pairs (most of them for the short-gap
  net, `LEAKCAM_GAP=short`) have the water in the earlier picture already, smaller; only the newly wet cells are
  the change. Shadows, soft and sharp-edged, are never a change: the same in both pictures when the light is
  the same, else in one only or slid; a share of the water pairs carries a shadow too.
- **Judged on:** grown leaks found (the report's GROWN line) first; then new leaks; shadow pairs that would alarm
  (the same shadow, a slid one, one beside a leak).
- **The follow-ups (5.3.26) are where this decides an alarm:** a candidate that has not grown at the follow-ups is
  not a leak; one that grows is. Not built on the server yet.

State 2026-12-15: the pair maker and the report are written and checked on drawn pairs; no net is trained on them
yet (leakcam-ml/ml-plan.txt R1b).

### 5.3.34 The server's address is a setup parameter; the check-in joins without a scan (DECIDED, user, 2026-12-15)

User (on the cat feeder, which shares this firmware): "setup should include server address", "same for leakcam";
"you need to optimize wifi in leakcam in a similar way".

- **The server's address, set at setup.** Until 2026-12-15 both BL616 firmwares carried the server as a constant
  (192.168.1.131:8443); another server meant another build. Now the phone writes `host[:port]` with the Wi-Fi network:
  BLE characteristic `...0006` (write, authenticated like SSID and passphrase) or the cable's `SERVER <hex>` line
  (host: letters, digits, `.`, `-`, up to 63; port 1-65535, none = 8443). From the commit on the credential check runs
  against it; only when that server answers are network and address stored together (flash key `api_addr`, written
  only when it differs); a failed check leaves the stored one in use. Both firmwares read it (api.c `api_host()`,
  `api_port()`): check-in, crash upload, OTA, and the K230's uploads (same host, `API_MEDIA_PORT`). The certificate's
  name is checked as before, whatever the address.
- **Without it nothing changes:** a board never told one uses the built-in default; the app skips the write on a setup
  firmware without the characteristic or the line (`ERR CMD`). The app's value is its build setting `BOARD_SERVER`
  (android/app/build.gradle.kts, `-PleakcamBoardServer=`), the LAN address in both build types. A dotted address is
  preferred: a name costs a DNS query in every check-in. By hand: `provision server <host[:port]>`; `provision`
  prints the one in use. A change of server needs a new setup.
- **The check-in joins at the remembered AP, no scan.** The BL616's own check (wifi_check.c: the presence check-in
  and the setup's checks) scanned every channel first, ~1.0 s of a ~1.3 s join; the K230 bridge's join already used the
  remembered AP (test100). Now both share one record (`wifi_ap`, wifi_check.h): the check joins at that channel and
  BSSID; a join that does not come within 3 s leaves and scans in the same run (wrong channel or BSSID tried on the
  feeder's bench board: ~0.9 s longer, then the fast path again). Measured on the feeder (same code, 8 check-ins):
  scan step 1010 -> 22 ms, join ~215 ms. The request is written after the TLS session is up, so `rssi` is the
  joined AP's (it reads 0 right after a join without a scan).
- **Not run on the LEAKCAM board yet:** built (full, setup, setup_test, powertest firmwares and the app); the test
  firmware runs it first (tests/test040/test106 for the setup, test100/test148 for the check-in) when the board is on
  the bench again.

### 5.3.35 Our LEDs' shadows are never a change: the LED state is part of every comparison (DECIDED, user, 2026-12-22)

User: "always take into account lighting presence LED on/off because that could create false shadows"; "we should
minimize shadows if possible".

**Why.** The LEDs sit beside the camera, so everything near them throws a shadow that is in the picture only while they
are on, darker bands and edges on a wall that is dry. A picture taken in the room's light compared with an LED-lit one
shows these shadows as new dark areas: what a damp spot looks like. The state flips by itself, at dusk and dawn, or
when somebody switches a lamp, in the same time slot (5.3.23).

- **The state is known, not guessed:** every picture's shot line says it (`led=`, `white=`: on for how long, at what
  power). It is kept with the picture wherever the picture is kept.
- **Like with like** (user: "compare led with led and no led with no led"): a check is compared only with an earlier
  picture of the same LED state. The server keeps one "before" per slot AND state
  (`media/base/<device>-cam<N>-<HHMM>-led.jpg` / `-room.jpg`). With the LEDs on, the same view gives the same shadows in both
  pictures, so they cancel out.
- **No "before" in that state in the slot yet:** a lit picture is judged against the nearest slot's lit one (the LEDs' light
  is the same at any hour); a room-light picture becomes the slot's first. Nothing is ever compared across the two states.
- **The state flips while a candidate is followed up (5.3.26):** without a "before" in the new state the follow-up decides
  nothing, neither water nor "gone"; the next one does.
- **The nets are taught it:** pairs of the same dry view with the LEDs off, at 50, 75 and 100 % are "no change",
  shadows included. The board's own LED sets (leakcam-ml `step1-change-real/board-<date>-daylight/`) are such pairs,
  real ones; the made pairs get LED shadows on one side only. The LED state of both pictures is given to the net or, until
  then, decides which pictures are paired. Water stays a change in every combination.
- **Fewer shadows at the source:** nothing in front of the LEDs (the enclosure's openings, cables on the bench); the room's
  light used where it is enough; the shot settings chosen for the least LED shadow at equal sharpness (5.3.21).
  Exposure alone does not soften an LED shadow in a dark room: it brightens light and shadow alike.
- **State 2026-12-22:** the comparison is built in the server (check.go `shotLight`, `judgeSlot`; three tests in
  check_test.go), not run with the board yet. "Before" pictures kept without a state (older files) are used only for pictures whose shot line
  names none. To do: the pairs in the change nets' training and their own line in the report.

### 5.4 K230-BL616 link and time

- **The UART carries session control.** UART1 at 2 Mbaud 8N1 (stable; 4 Mbaud lost short writes, tests/test039), frames `$<seq>,<CMD>[,args]*XX`
  with a CRC-8 (polynomial 0x07, `link_crc8()` in `k230_link.h`, shared by both ends); invalid
  lines are dropped. It is available as soon as RT-Smart runs, without Wi-Fi.
- **Every command is answered.** `ACK,<seq>` means accepted; `NAK,<seq>,<code>` means received but
  refused, with a reason: 1 invalid argument (a `TIME` before 2026), 2 no Wi-Fi credentials
  stored, 3 BL616 radio failed. The agent never refuses `WAKE`: sensor values out of range are
  dropped instead, so a bad reading cannot stall a session. The sender keeps one command
  in flight, resends it after 300 ms without an answer, and gives up after 5 sends. A NAK ends the
  command at once. A corrupted frame gets no answer, because its seq can't be trusted, so the
  timeout covers it. Repeats (a lost answer) get the same answer again and are not acted on twice.
  A `READY` restarts both sequence states, unless it repeats the one just accepted. The timeout,
  retry count, result names and NAK codes are defined once in `bl616/k230_link.h`, which the agent
  includes too.
  - K230 → BL616: `READY`, `USB,<line>` (the relay), `STATUS,...` (5.3.9), `DONE,<cam0>,<cam1>` (a leak check
    finished, 5.3.12; since 5.3.30 `DONE,<cam0>,<cam1>,n=<next s>,c=<checkin s>`: each camera's upload result and the
    server's answer, the BL616 sets its wakes from it at once). (The first product's `SLEEP`, `TIME`, `WIFI` are
    not in the rewrite.)
  - BL616 → K230: `WAKE,<reasons>,<unix s>,<rh_x10>,<t_x10>,<probe_mv>,<bat_mv>`, reasons being
    every cause that applies joined by `+` (`cold`, `leak`, `rtc`, `usb`, `humid`, `setup`; e.g. `rtc+leak`)
    (rh -1 = the AHT20 read failed, probe -1 = no reading, bat -1 = no reading since the power loss),
    once per `READY`, answered `ACK,<seq>`; `USB,<line>`, `STATUS` (send it now), `CHECK,<reason>` (a leak check
    now); `ACK`. Every K230 frame carries `;b=<mV>` (5.3.9), every BL616 frame `;t=<unix s>` once it has the time.
- **K230 side: the product program `/app/leakcam`** (firmware/k230_app, in the slot's ROMFS), started at boot
  (`RTT_AUTO_EXEC_CMD`): READY, the WAKE, then the USB relay and the leak job in parallel (5.3.8). (The first
  product's `leakcam_agent` with its capture hook and `WIFI` is in attic/firmware.) Nothing probes MMC0 at boot.
- **The program reads frames from `/dev/link`** (the kernel's link_mux splits UART1 into the console and the frames,
  firmware/CONSOLE.md 4): `poll()` then `read()`. A driver's own `dfs_file_ops` must be attached after
  `rt_device_register()`, which clears them: before 2026-11-05 they were set first, devfs's generic `poll()` never
  reported data and no K230 program had ever received a frame (the old agent's READY went unanswered as well) -
  tests/test045 proves the path end to end, and `link_stat` shows `/dev/link fops attached`.
- **GPIO2 heartbeat.** Every 500 ms while the agent runs; its stop ends the session. It is
  edges, not a level, because IO2 is JTAG_TCK with a pull-down at reset.
- **Time (5.3.12, no NTP).** The server is the clock of record: every answer carries `X-Time: <unix s>`, the BL616
  sets its clock from it, and every BL616 frame carries it on to the K230 (`;t=`; `WAKE`'s unix field too, 0 = not
  known). Either clock changes only when it is more than 5 s off. The BL616's HBN RTC (a 40-bit counter on the Y3
  crystal, drifting about 1.7 s/day) will keep it through the sleep; until then a reset loses it until the next
  server answer.

### 5.5 Wi-Fi ([attic/firmware/bl616/WIFI.md](attic/firmware/bl616/WIFI.md))

- **Split.** The BL616 is only the radio and the WPA supplicant. The K230's lwIP owns the IP
  address: DHCP, DNS and every socket, with the BL616's station MAC (no NTP: the time comes from the server, 5.3.12).
- **Why this split.**
  - It is the split Bouffalo's own host driver uses.
  - It keeps one IP stack.
  - Streaming and uploads come straight from the K230.
- **BL616 side.**
  - NetHub on the SDIO profile.
  - Its default receive filter (which keeps DHCP and ICMP on the BL616) is replaced: only EAPOL
    stays, every other frame goes to the K230.
  - It joins with `use_dhcp = 0`.
- **K230 side.**
  - A new RT-Smart driver.
  - SDIO transport to the BL616 SDU (424c:0606, 4 ports per direction, CMD53 in 512-byte
    blocks).
  - The NetHub message router with per-channel handshake and download credits.
  - One worker thread woken by the card interrupt, plus a 1 s safety poll.
  - Fixed transmit rings; `wlan0` registered with the RT-Thread WLAN framework.
  - It is a clean reimplementation: Bouffalo's Linux host driver is GPL.
- **Control messages** (status, join, leave, scan) go on the USER virtual channel. They are
  defined once in `wifi_ctrl_proto.h`, shared by both sides.
- **BL616 task rules (rev 1 bring-up, tests/test100):** the Wi-Fi manager's event callback never blocks (it runs
  with the scheduler suspended) and the NetHub virtual-channel task never blocks (the K230's credits stop): both only
  queue, one worker (`wl_ev`) does the work and the sends; sends retry for up to 2 s (5 upload buffers); one scan at
  a time; a join leaves first.
- **The card interrupt (tests/test100, 2026-10-25).** RT-Thread's SDIO core enables a function's interrupt in the
  card but never the host's card interrupt, and the K230 SDHCI arms only half of it at init: no BL616 message ever
  woke the worker, everything ran on the 1 s safety poll (link up 2 s late, DHCP 2.8 s, joins 9-14 s).
  `k230_board/install.sh` arms it at the first attach; `bl616_stat` counts interrupts against polls (late polls 0).
- **DHCP without the ARP probe.** lwIP's check of the offered address (500 ms timeouts on its 500 ms DHCP timer) held
  the address back up to 1 s: off on the K230 (install.sh, lwipopts.h). The lease is the BL616's MAC's anyway.
  K230 card bound -> address 0.33-0.59 s with the BL616 already joined (was 5.05 s).
- **Throughput, measured** (test100 step 4, home router ch 11, -47 dBm, LAN PC wired): TCP up **17.1 Mbit/s**
  (12-20 per second), down **~26 Mbit/s** (18-31); after the upload fixes below **27.5 up** (peaks 32), UDP 35.4.
- **Upload limit (2026-10-25):** the bridge, not the radio. The K230 driver now waits up to 20 ms for a transmit slot
  instead of dropping the frame (drops made TCP back off), with 16 slots; the BL616 gets 26 NetHub download buffers
  and 23 netdev credits instead of 15 / 8 (`firmware/bl616_common/sdk_patch.py`, applied by host.mk before every build). Two H.265 streams at full resolution (2592x1944, an estimated
  4-8 Mbit/s with audio) fit; RTMP over TCP stalls on the dips, so a steady upload matters more than the peak. Next:
  find the upload limit (air, BL616 transmit credits, one frame per SDIO transfer, K230 TCP buffers; a UDP run and
  the counters), then the real load (two RTMP streams, after the cameras).

### 5.6 Imaging pipeline per camera

**Since 5.3.30 (decided 2026-11-17): the board only captures, encodes and uploads; imgdiff, the `cam<N>.hist` histories and the KPU net below are the board-era design, to be removed with the K230 rewrite.**

```
capture (LEDs at 100 %, AE settled)
 -> imgdiff vs the history view: a low-threshold gate, its job is recall
 -> change net on the KPU where imgdiff saw a change: light only -> not changed
 -> anything changed, or a sensor alarm -> server check (leak / no leak), history
```

- **Change detection (`imgdiff.c`).**
  - Native frames (2592x1936 luma, read in place), masked to the image circle and gain-normalised.
  - Blocks of 16x16 pixels (162x121), each judged by its mean |difference|.
  - One reference per camera: the history view (`cam<N>.hist`), the last keyframe with every
    stored delta applied. A slow seep is not absorbed, because nothing enters the history
    before the server has judged it.
- **Image history on NAND.** It must be on NAND because the K230 loses its RAM at every
  power-off.
  - Per camera: a keyframe (full luma, compressed) plus deltas holding only the changed 80x80
    blocks.
  - A new keyframe after 96 deltas, or when more than half the image changed.
  - A 4 MB quota per camera (one keyframe group: the history needs only one large image per camera);
    a group over half the quota (2 MB) starts a new keyframe, so the oldest group can go (the prune never
    deletes the current group);
    the oldest group is deleted first.
  - Every file is written as tmp + fsync + rename, with a CRC.
  - Reference files use two slots, because UFFS cannot rename onto an existing file.
- **LED control.** Start at maximum current, because 2 m must be lit. Back off only when
  highlights clip. White and IR are independent; IR is useful only with the IR-cut filter
  removed.
- **Change net** ([firmware/NN.txt](firmware/NN.txt): design and retraining plan; `change.[ch]`).
  - MobileNetV2-0.35 with frozen ImageNet weights up to stride 16: a 15x20x192 feature map of
    the reduced frame, int16 kmodel (372 KB), 69 MMAC.
  - Distance: the max over cells of (1 - cosine) between the history view and the current
    frame. Per cell, because a small puddle changes 1-3 of 300 cells.
  - Below 0.44, the largest distance of any lighting or AGC pair, the change is light only
    and the wake sleeps without Wi-Fi. The history view stays, so a growing leak is still
    compared with the dry floor.
- **Encoders.** H.265 (Main) only, one VENC channel per camera.

### 5.7 Streaming and audio (built, not run)

**Superseded for the product's videos (2026-11-13):** the videos go as chunked HTTP uploads to the Go server
(5.3.14, firmware/VIDEO.txt), each with the microphone as Opus 24 kbit/s (k230_app/common/audio.c, the settings below);
measured in tests/test148. The RTMP path below stays the test program's (leakcam_stream).

- **Streaming (`leakcam_stream`).**
  - Push mode (`-p host:port -t seconds`), used by `leakcam_wake` when the server's answer asks
    for a clip (`"video":<seconds>`, on a leak or on request; at most 300 s): both cameras live
    over RTMP to the server (port 1935, `leakcam/cam<N>`), each H.265 with the microphone: video
    is always with audio. The bench watches the same push on a PC (MediaMTX or `ffplay -listen`);
    there is no RTSP server on the board.
  - Set for battery: 500 kbit/s and 15 fps per camera, an IDR every 10 s, so one per short clip (a 5 s clip is about
    0.35 MB per camera). Bytes are Wi-Fi airtime and frames are ISP and encoder work.
  - Hardware end to end: each camera's VICAP/ISP channel is bound to its H.265 encoder
    (`kd_mpi_sys_bind`), so frames never pass through the CPU; it moves only the bitstream.
- **Audio, in every stream.**
  - 16 kHz mono from the codec left input, Opus at 24 kbit/s (bundled libopus, complexity 3, a
    few percent of a core): wideband at a third of G.711's rate, and it plays on phones and in
    browsers. No DTX, so quiet leaks are never dropped as silence. Carried as Enhanced RTMP v2
    next to H.265; the server's ingest is MediaMTX, which takes both (the host test uses FFmpeg
    7.1+).
  - Quiet leaks: mic PGA 30 dB plus ALC analog +24 dB, all before the ADC; clips near 80 dB SPL.
    The gains are set after the first enable, which resets them.
  - MIC_BIAS measured 1.4 V at C96 (mic VDD) and FB4.2 (tests/test012): below the 1.5 V this note once asked for, yet
    the mic records cleanly (-42 dBFS quiet floor, speech to -7 dBFS); the microphone's datasheet minimum is not checked.

## 6. Rev 1 changes

Checked against the schematic on 2026-09-24.

**Done in the schematic:**
- PGOOD → BL616 IO03 and K230_PWR → IO30 (USB plug-in wake).
- AHT20 supply RC filter (R52, C4, C9).
- BL616 IO27 → RBT1 10k → BOOT1 (USB flash mode on command).
- TPS61161 instead of TPS61160 for both LED drivers.
- R66 3.0R and R68 1.5R.
- CT1 not fitted.
- LED polarity: all strip connectors have + on pin 2 (the main-board J1/J2 on pin 1), and the
  silkscreen marks every LED (dot = anode, stripe = cathode). The IR part's EasyEDA numbering
  (pad 1 anode, pad 3 cathode, pad 2 centre) differs from its datasheet but agrees between symbol
  and footprint.

- MIC_BIAS decoupling: CB2 100 nF 0201 behind the U3.A4 ball (0.3 mm), CB1 10 µF 0603 4 mm
  away, both before FB4.
- PR1 pad 6 on 3V3_SLEEP, so a fixture can hold AI_BOOT high.
- Fab outputs regenerated from the PCB (2026-09-24): gerber zip, BOM_ASSEMBLY and
  PickPlace_MIFA (244 placements, 56 part numbers, matched to the schematic and the ODB++ board).

**Optional, not done:** move the mic DC blocks C97/C101 toward U3 (design guide: "Place the DC
blocking capacitors for audio input close to the K230 chip"), so the long run is the mic's
low-impedance side. They sit about 15 mm from U3, at the mic. If moved, route C101's ground end
back to U13's GND pad beside MICPL; 1 µF 0402 fits better than the 0805 (footprint change).

## 7. Open firmware work

- **BL616 HBN RAM (fixed 2026-10-22, tests/test021).** HBN RAM in retention mode corrupted accesses after AON
  register writes: the product would have lost its flags, clock and event log on wakes (aon_init() set RET and then
  read; hbn_sleep() set RET and then wrote the event log). Fixed in aon_state.c / leak_wake.c, state moved into the
  linker section .hbn_noinit; verified in the test firmware, product build pending (rewrite).
- **BL616 RTC clock (fixed 2026-10-22, tests/test031).** Two causes stopped the Y3 RTC in HBN: the HBN pin pulls
  on GPIO16-19 (IO16/17 = Y3), which pm_hbn_mode_enter() leaves on, and Y3 selected before it runs. Fixed in
  leak_wake.c (HBN_Hw_Pu_Pd_Cfg(DISABLE) in hbn_sleep(); rtc_use_crystal() waits for Y3, else RC32K); verified in
  the test firmware, 5 of 5 wakes. Open: Y3 -110 ppm (load caps).
- **Full sensor resolution (decided 2026-10-21, built 2026-11-12: 5.3.14).** The cameras are to run at the OV5647's native
  2592x1944 instead of the 1280x960 binned mode the code uses now (WIDTH/HEIGHT in leakcam_wake.c and
  leakcam_stream.c; the trimmed /bin keeps the 1280x960 ISP set until then). What it touches:
  - ISP set 2592x1944 in /bin (install.sh pattern); sensor mode ~15 fps max at full resolution (2-lane MIPI).
  - DDR: NV12 frame 7.6 MB; 2 cameras x 3 VICAP buffers + encoder references ~60-75 MB of 128 MB: size the pools.
  - History keyframe ~3-5 MB per camera (quota 4 MB too small, >= 6 MB); references 2 x 2 x ~5 MB.
  - /sdcard ~40 MB of data -> 64 MiB; UFFS mount time follows used pages: ~+0.8 s per wake (tests/test022).
  - imgdiff grid and mask constants (80x80 blocks, 16x12), change-net input scaling, encoder bitrate.
  - Option noted: capture and clips at full resolution, history/references stored at 1280x960 (boot stays ~0.64 s).
- **The real server.** Replace the mock; same two requests. Add authentication and TLS.
- **Run on hardware.** The agent, `leakcam_wake` and the push mode are built and tested on the
  host only.
- **LEAKCAM dataset.**
  - Fisheye captures from both cameras, white and IR, at several LED levels.
  - Re-measure every threshold; retrain the change net as in [firmware/NN.txt](firmware/NN.txt).

## 8. Check first on the board

- **Safe states.** K230_PWR and K230_RSTN must stay safe while the BL616 resets and is flashed.
- **Rail decay.** Measure 1V8/3V3 decay after power-off, then set the minimum off time.
- **NAND boot.** The boot ROM must read the NAND on a 3.3 V bank, and DDR training must pass.
  `k230_flash` must find the W25N02KV.
- **USB flash mode.** BOOT1 = 1 must drop the ROM into USB mode.
- **Cameras.** Both OV5647 must answer on i2c0/i2c4 without MCLK.
- **Wi-Fi.** SDIO enumeration (function 1 CIS, block size), the card interrupt on DAT1, DHCP
  through the bridge.
- **Microphone.** The MIC_BIAS voltage at C96.
- **LEDs and exposure.** LED brightness at 2 m. The interaction between auto-exposure and the
  LED back-off loop.
- **Current.** HBN current with both comparators and HBN RAM retention on.
