---
name: cr10-printing
description: Print a part on the user's Creality CR-10 (Marlin 2.1.2.8, inductive ABL, 5015 part fan) from this Linux box - slice in OrcaSlicer through the orac-mcp server, print through OctoPrint on the Windows PC (COM4), send printer commands, cancel/park, calibrate the Z offset (paper test), check or edit EEPROM settings, rebuild and flash the firmware. Use when the user wants something printed, a slicer/printer setting changed, the printer moved or calibrated, a print cancelled or watched, or the CR-10 firmware changed.
---

# CR-10 printing

## 1. The setup

- **Printer:** Creality CR-10 with a **BTT SKR Mini E3 V3.0** (STM32G0B1, TMC2209; fitted 2026-12-07, the Melzi is gone). It is on **COM4 of the Windows PC 192.168.1.131** (USB CDC 0483:5740) at 115200 baud. OctoPrint connects on COM4 (set and saved 2026-12-10). The firmware on the board is the 2026-12-08 22:48 build (commit 0bcc3efb4, flashed over USB 2026-12-10, EEPROM kept). Opening the port does not reset this board. The box fan (FAN2) runs at 100 % while a motor or the bed heater is on (`M710 S255 I0 A1` + `M500`, user 2026-12-13: otherwise the power supply's own fan starts, which is far louder; it was off from 2026-12-08, `M710 S0 I0`). PIDs: hot end 24.43 / 2.48 / 60.11 since 2026-12-19 (new heater block, nozzle, thermistor; 29.74 / 3.68 / 60.07 from 2026-12-08), bed 150.54 / 28.51 / 529.92 (older values below are the Melzi's). Details: `tools/cr10-marlin/README.md`.
  - Firmware: Marlin 2.1.2.8, config in `~/k230d-hw/LEAKCAM/tools/cr10-marlin`.
  - Inductive probe on Z-min, inverted. Probe offset X-47 Y-3 **Z-1.85** (-1.90 tried 2026-12-20 for more squash: the first layer clogged and lost clusters of lines, user had it put back the same day - do not go lower; -1.85 from 2026-12-19: hot paper test after a new heater block, nozzle and thermistor; good drag at Z 0.1 with -1.95; an oozed drop on the 240 °C tip had made the paper stick lower down: wipe the tip first). Before: -2.15 (2026-12-18: hot paper test, 80 °C bed, nozzle 240 °C, after the hot end was cleaned and hot-tightened; drag at Z 0.2 with -2.35). Before: -2.35 (2026-11-21: the ABS first layer had holes at -2.15; paper test on the 100 °C bed with the nozzle at 240 °C (user), drag at -2.35; EEPROM + Configuration.h). Before: -2.15 (2026-10-19, 80 °C bed, nozzle 150). 5x5 bilinear mesh, stored in EEPROM. EEPROM on.
  - Bed 300 x 300 x 400. The plate reaches 7.8 mm left of X0 and 10 mm past Y300.
  - **Bed clips = keep-out zones (2026-11-14, after the diagonal lift rail print pushed the clips off):** four binder
    clips, 25 mm along the edge x 15 mm onto the plate x 2.5 mm high (user), on the LEFT and RIGHT plate edges, 40 mm from the front and
    back edges (plate X -7.8..~302, Y 0..~310). The probe (17 mm diameter, 47.5 mm left of the nozzle, 3 mm in front,
    face about level with the nozzle) and the fan duct (bottom 3 mm above the nozzle tip; reaches +-27 mm in X below
    10 mm height, +-34 below 20, +-17 front-back) hit them. Nozzle keep-out, margins included:
    X 0..66 (probe: 47.5 + 8.5 + clip 7.2 + 3) and X 262..300 (duct at clip height: 22.5 + 3), each for Y 24..82 and
    Y 229..287. Between and outside these the full width is usable. At 2.5 mm the clips only matter for the first
    ~3 mm of a print, but Orca's zones are 2D, so they hold at every height.
    Orca cannot plan toolhead or probe collisions itself (no toolhead model against fixed obstacles): widening the
    zones by the probe's reach is the way (user asked 2026-11-14).
    - Bed model: `bed_custom_model` = `C:/hw/prints/cr10_bed_clips.stl` (forward slashes: backslashes get eaten),
      the plate with the four clips, built by `tools/cr10-marlin/bed_model.py` (origin = bed centre). Picture only.
    - In Orca: printer preset `bed_exclude_area` (shown hatched on the plate; a part whose outline touches a zone makes
      the plate unsliceable: "object outside bed"). Orca reads the list twice: as rectangles of 4 points (the check)
      AND as one polygon through all points (display + plate state), so zones on both sides need zero-width
      corridors along the bed edge, else the polygon covers the middle and every plate is refused. The saved value:
      `0x24,66x24,66x82,0x82,0x229,66x229,66x287,0x287,0x300,300x300,300x300,300x300,300x287,262x287,262x229,300x229,300x82,262x82,262x24,300x24,300x300,0x300,0x300,0x300`.
      Tested 2026-11-14: a pin in each zone refused, at the left edge between the clips accepted.
    - Orca checks the part outline only, not brim/skirt and not travel moves: `check_placement` (orac-mcp) adds the
      brim + skirt ring and lists `in_exclude_area`; run it before every slice and check the G-code's X/Y extents.
      Two parts on opposite sides of a zone can still travel through it: keep a plate's parts on one side.
    - The start G-code primes at Y3 from X70 to X200 (inside the band; was X20). G29's right column (nozzle X 320)
      passes the right clips with only ~2 mm in Y: the clips must stay 40 mm from the corners.
    - A part too long for the bed is split and pinned (lift rail: two 180 mm halves, square 3 mm pins), never laid
      diagonally into the corners.
  - **Always centre the print on the bed** (user, 2026-11-12): the whole plate's layout, brims and skirt included, centred on X150 Y150, clear of the clips at the sides. Several parts: pack them as a centred group (nest small parts in another part's window or hole); if they do not fit centred, split into more plates instead of pushing parts to the edges.
  - **No part-cooling fan.** The hot end is E3D V6-style; its 40 mm heatsink fan must always run when hot. From 2026-10-11 to 2026-10-19 it had a stainless heat break with a PTFE liner (max 240 °C); since 2026-10-19 a
    **bi-metal (Ti + Cu) heat break**, no PTFE in the hot zone: up to the firmware's 300 °C (255 °C purges fine). The extruder is a Bowden; the bed is insulated and reaches 120 °C fine (user); the firmware caps it at 110 (BED_MAXTEMP 120 − 10), firmware 43bc1c1 (flashed 2026-10-12) allows bed 120 and nozzle 300; ac1099e (2026-11-01, in main; its branch cr10-bed-watch-180 was deleted 2026-11-30) WATCH_BED_TEMP_PERIOD 180 s (was 60). Marlin source is not kept: build from the 2.1.2.8 tarball + the 4 files with a pip-installed platformio (129970 / 130048 bytes); the PC fetches the hex from Gitea main (cutoff 320, custom thermistor 1000 fitted to table 1).
  - **Hot-end autotune WITH the part fan on** (user, 2026-11-20: "autotune with fan seems right"): at the print temperature
    with the fan at the print's level (`M106 S128` = 50 %, then `M303 E0 S<temp> C8 U1`, `M107` after, `M500`): the PID and
    the bias (= the power needed while printing) then match real printing. Script: `C:\hw\prints\pid_tune.ps1` (resets the
    board, OctoPrint disconnected, logs to pid_tune.log). Read the bias: over ~190/254 (75 %) the hot end has no reserve
    for the fan (thermal runaway twice on 2026-11-20 at 225/254). Say before the tune that the fan will run; it is the
    tune's fan, not a print setting.
  - **Heater 12 V 40 W since 2026-11-23** (was ~29 W). PID hot end **30.00 / 3.81 / 58.99** in EEPROM (2026-12-02, `M303 E0 S240 C8 U1` at Z 10, bed heated to 95 first, fan 50 %, saved; cycles 27.3-30.0; Configuration.h keeps 27.25 / 3.39 / 54.69 from 2026-11-23, close enough; heats ~3 C/s). M303 switches every heater off when it ends (bed too): re-set the targets after it. Over serial from ssh: launch scripts with WMI `Win32_Process Create` (C:\hw\prints\launch.ps1), ssh kills Start-Process children. Before: **39.21 / 5.20 / 73.88** (`M303 E0 S240 C8 U1` with the part fan at 50 % and the silicone sock back on, saved, 2026-11-20 20:18; holding 240 with fan 50 % takes bias ~193 of 254 = ~76 %; without the sock it was 225 = 89 % (30.60 / 3.93 / 59.54) and two prints tripped thermal runaway; heater is a 30 W cartridge, 40 W ordered; before: 35.69 / 4.36 / 73.10 at 230 on 2026-11-01; 31.66 / 3.00 / 83.64 on 2026-10-26), bed **217.48 / 42.78 / 737.03** (`M303 E-1 S100 C8 U1` at 100 °C, door closed, 2026-11-01; holding 100 takes ~68 % power, bias 172/254). Firmware 9ba596d (main, 2026-11-01) allows 60 min per autotune cycle (Marlin's 20 timed out C8). **Start a bed autotune from a bed already held at the target** (`M190 R100`, hold 3 min, then M303): from a cold bed the long first heat-up set the bias to 230/254, the "low" phase still ran 81 % and the bed crept to 106 °C without ever dropping below 100 to end the cycle. Holding 230 °C now takes ~60 % heater power (@ 74-87 of 127); with the baffle (2026-10-20, 30.30 / 2.82 / 81.29) it was ~58 %, before that ~80 %.
  - **Hot end since 2026-10-19:** bi-metal heat break (titanium + copper), silicone sock, new (quieter) heatsink fan. The user confirmed bi-metal (2026-10-26): 255 °C purges are fine.
  - **Clog 2026-10-26** halfway through a 12 h PETG print at 230 °C (zenja clamps, 6 walls, slow walls): the extruder chewed the filament. Only differences from the last good long print (cover, 10-16): overhang fan 100 % (back to 70 % now) and retraction 1.2+0.2 (was 1.5+0); "only retract when crossing perimeters" was already on. First long print on the new hot end. The user removed the baffle and tape near the block. Never insulate the heat break, only the block (sock).
  - After a nozzle or heat-break swap: purge ~50 mm at printing temperature first, then G29 + paper test, then the PID autotune.
  - **Paper test: the user decides when it is done.** Keep stepping until they say so; never end it, save, lift or turn the heaters off on my own (2026-10-19: ended at "little drag", the user wanted more).
  - **PETG retraction 2.0 mm: confirmed good** (user, 2026-12-20 after the cradle + clamps print: "stringing is
    significantly better", "so retract 2mm is good setting"; keep it, look elsewhere for the unfused passes).
    How it came about: (2026-12-20 late, user: "ok lets try 2mm retract", after a single part oozed and strung at 1.0 mm with K 1.2; 4 mm was considered and dropped: "we are risking cloag with all metal"; first print with it: minor_cradle_clamps_PETG_1220b; watch for a clog, the earlier ones came with long retractions on the old PTFE-lined heat break. 1.0 mm before that the same evening, with 230 °C; 0.8 mm for some hours that day; 1.0 mm on 2026-12-19; `filament_retraction_length` in PETG CR-10). 0.2 mm the same day strung and starved the small perimeters (thin, broken rings round the clamp screw holes): too little for a Bowden. Before: **Retraction 0.8 mm, no restart extra** (every retraction key is set EXPLICITLY in each filament preset, never inherited (user, 2026-11-02); since 2026-11-04 ABS uses the same movement values as PETG: 0.8 mm, restart extra 0, 25/25 mm/s, no wipe, z-hop 0) (user, 2026-10-26, after the clog: the 0.2 extra put ~6 % more plastic in at restarts; printer preset keys retraction_length / retract_restart_extra). Before: 1.2 mm + 0.2 mm restart extra at 25 mm/s (user, 2026-10-21: no oozing any more, gaps at
    restarts around small holes; 1.5 mm from 2026-10-15 against stringing; 1.0 from 2026-10-14, 0.5 still oozed; none before 2026-10-12 because long retractions clogged the PTFE-lined heat break). Wipe stays 0; z-hop 0 in the printer preset, 0.4 mm as a filament override where needed (user, 2026-10-31: ABS has it). Never raise it without the user.
- **OctoPrint 1.11.8** on the PC holds COM4:
  - `C:\hw\tools\octoprint`: Python 3.13 venv; the data dir has the config, user vlad and the app key "OrcaSlicer".
  - Started by `LEAKCAM/tools/octoprint/start.bat`, from the Startup folder (minimized) and a desktop shortcut.
  - API on 127.0.0.1:5000 only, with no firewall rule (reach it via the PC).
  - The key and login are in `C:\hw\tools\octoprint\orcaslicer_connection.txt`.
- **OrcaSlicer** is our build of the MaxEllis fork (latest release v2.4.2-mcp.13 + our Remote API patches: layer G-code, support blocker/enforcer boxes) at `C:\hw\build\OrcaSlicer\build\OrcaSlicer\orca-slicer.exe`, the only install, Remote API on :13130. Rebuild: patch `src/slic3r/GUI/RemoteAPI/RemoteAPIController.cpp`, then `build_api_patch.bat` and `install_api_patch.bat` in that tree (VS 2022 Build Tools); new releases: `git fetch --tags`, rebase the patch onto the newest `v*-mcp.N`.
- **The orac-mcp server** (Claude Code, HTTP) is `LEAKCAM/tools/orcaslicer-mcp`:
  - `start.bat` serves it on :8081; the firewall rule is "OrcaSlicer MCP 8081".
  - Autostart: `OrcaSlicer MCP.lnk` (minimized) in the user's Startup folder since 2026-11-03, next to OctoPrint.lnk.
  - The token is in `orca_api_token.txt` (gitignored).
  - `ORCA_MCP_ALLOW_KEYS=machine_start_gcode,machine_end_gcode` is set in start.bat.
  - **Restart it yourself** after pushing a server fix: the `restart` tool (in `serve_http.py`, since
    2026-10-28). A one-off scheduled task (`orcaslicer-mcp-restart`) ends only the server's own
    python/cmd pids after ~3 s and opens `start.bat` in a new console (pull + reinstall). OrcaSlicer and
    its plate stay; back in ~8 s, the client reconnects by itself (MCP protocol 2026-07-28). Never ask
    the user to restart it unless the server is down.
- **Presets (user):**
  - printer `CR-10 Marlin 2 ABL 0.4` (OctoPrint host set in the GUI);
  - filaments `PETG CR-10` and `ABS CR-10`;
  - process `0.20mm enclosure parts @CR-10`.
- **Getting onto the PC:** the solidworks-mcp `run_python` (scratchpad `swcall.py run_python @file.py`, a background job with `wait: False`) runs Python and PowerShell there. It is one call at a time, and a call holds the COM thread, so keep it short.

## 2. Print a part

1. **Make the STL here.** Use build123d from the STEP, already turned to its print orientation (the flat, biggest face down; check the overhang audit). Move it onto Z0 and centre it.
2. **Get it to the PC.** `push_files.py` sends it to `%TEMP%\leakcam_fit`; copy it to `C:\hw\prints\`.
3. **Load and check presets.** `load_model(path)`, then `get_status`: the printer, filament and process must be the CR-10 ones.
3b. **Check the orientation from the SIDE**: `render_plate(angle="front", frame="object")` after every rotation. An iso view of a stepped part (gear with a small gear on a big one) looks the same either way up: on 2026-11-22 the twin gear stood on its 12-tooth hub with the 48-tooth disc in the air and was started; cancelled while heating. A `bridge`/`overhang_perimeter` role in the slice stats of a part that should have none is the same warning.
3a. **Centre the plate** (section 1): after loading/arranging, move the group so its bounding box (brims included) is centred on X150 Y150; check with `render_plate(angle="top")`.
4. **Edit presets in the right order.** Edit or select the **filament before the print preset** (docs/order-of-operations.md). `edit_preset` and `select_preset` also SELECT that preset: after editing the ABS preset, ABS is active. Reselect the filament you print with, then re-slice.
5. **Slice and sanity-check.** `slice_and_wait`, then check the grams against the material (PETG 1.27 g/cm3, ABS 1.04). A wrong active filament shows up there.
6. **Start the print, either way:**
   - **The user** presses Print plate in OrcaSlicer, which uploads to OctoPrint and starts.
   - **You:** `save_gcode(filename)` writes it to `C:\Users\vlad\.orcaslicer-mcp\gcode\` on the PC. Check the file (prime line, G29, raft, temperatures), confirm `/api/job` is "Operational", then `POST /api/files/local` as multipart (`select=true`, `print=true`, `file=`) with the X-Api-Key header. A response of 201 means it is uploaded and printing.
7. **Watch it** with `GET /api/job` and `/api/printer` (temperatures, progress).

For the first layer:

- The raft is 3 layers with a 0.25 mm gap. It is in the Process **Support** tab, which only shows in **Advanced** mode; the preview legend calls it support / support interface.
- The start G-code primes along the **front edge** (Y3, X20->200), not the left.

## 3. Printer commands, cancel, park

- **Commands through OctoPrint:** `POST /api/printer/command {"commands": [...]}` with the `X-Api-Key` header. Replies are not returned, so a failed M303/G29 is invisible: run autotunes over serial (below) to see Marlin's output.
- **Purge before a print only away from the print area:** a purge at the bed centre lands where the part and the probing go. Use a thick line at the front-right edge (Y5, X210->280, Z0.8, 50 mm at F120), then wipe (Z0.3, fast 20 mm sideways). To drop commands queued in OctoPrint, disconnect + connect (on the Melzi that reset Marlin; the SKR does not reset, so also send `M410` (quick stop) and clear targets with `M104 S0`, `M140 S0`).
- **Commands that need replies** (M501/M851/M420 V/M119):
  1. `POST /api/connection {"command":"disconnect"}`.
  2. PowerShell `System.IO.Ports.SerialPort COM4 115200` with **`DtrEnable = $false`** (on the Melzi DTR reset the board; the SKR does not reset on open), waiting for `ok` after each command.
  3. `{"command":"connect"}`. Never open COM4 while OctoPrint is connected.
  - **PowerShell serial scripts:** never name a function `rd`, `ls`, `cd`, `md`, `rm`, `del`, `cat`, `gc`, `sc`, `sl`
    or any other built-in alias: aliases win over functions, so `function Rd` ran Remove-Item, which waits
    invisibly for input and the script hangs with the port open (2026-10-20, an evening lost). Use names like `ReadTemp`.
    Long serial jobs: write the .ps1 to `C:\hw\prints`, start it detached (`Popen`, no window), log every step with
    `Add-Content` to a file and read that file; bound every read loop; record the PID to stop it. A board that stops
    answering: reset it: the SKR by a power cycle (the Melzi reset when its port was opened with `DtrEnable = $true`).
  - **After a PC restart OctoPrint starts again** (Startup folder) and takes COM4: stop its processes first, by PID.
- **Cancel:** `POST /api/job {"command":"cancel"}`. OctoPrint's `afterPrintCancelled` script only lifts Z 30 and turns motors,
  heaters and fan off: **no X/Y move, the bed stays where it is** (user, 2026-10-15). The old park (X0 Y300) ran the bed into
  the glass door when a cancel came before the start G-code had homed (position unknown after the connect reset): never
  add a park or homing back to it, and never edit the user's OctoPrint scripts without asking. A stop from the printer's
  LCD leaves OctoPrint "Printing": cancel it there too.
- **Park for the user** (cleaning the bed): `G91, G1 Z30, G90, G28 X Y, G1 X0 Y300, M84 X Y E`. Home X/Y first, because after a reset the position is unknown. Only when the user asks for it; a glass door is in front of the bed.
- **Starting programs on the PC:** use `os.startfile(<.lnk or .bat>)`. Never `start Title file`: an unquoted first argument is taken as the program, and the "Windows cannot find" popup that follows blocks.

## 4. Calibrate the Z offset (paper test)

The user slides the paper; you move the nozzle.

1. `M140 S100, M104 S150, M190 S100, M109 S150` (the printing bed temperature: 100 for ABS; the user then has the nozzle heated to 240, the printing temperature, and wipes the ooze: 2026-11-21).
2. `G28, M420 S1, G1 X150 Y150, G1 Z5, M211 S0, G1 Z0`.
3. Step down 0.1, then 0.05, until the paper "goes in but the nozzle holds it a bit".
4. `M851 Z<old + step>, M211 S1, M500`, lift, park, heaters off.
5. Verify through serial (M501 + M851).
6. Update `NOZZLE_TO_PROBE_OFFSET` and the README in `tools/cr10-marlin`, and commit.

A first layer of thin, separated strands means the nozzle is too high. The inductive probe triggers differently on a hot bed, and glue adds height.

## 5. Firmware

- **Hot-end thermal protection stays 40 s / 4 °C** (Marlin example): on 2026-11-03 it tripped at 232 of 240 °C because the silicone sock had fallen off; widening it was tried and reverted (user: the trip was valid). A runaway on the hot end: check the sock first.

- **Extruder driver mode: spreadCycle** (user 2026-12-19, `M569 S0 E` + `M500`, STEALTHCHOP_E off in Configuration_adv.h). StealthChop (the SKR default, no hybrid threshold) lost steps under Bowden load on 12 V: slight under-extrusion since the board swap. Check with `M569`: `E driver mode: spreadCycle`.
- **Extruder current:** E 650 mA since 2026-12-22 (user: the motor may overheat at 800; TMC2209, `M906 T0 E650` + `M500` and Configuration_adv.h). 800 ran 2026-12-19 to 12-22; 650 = Marlin's example. In a clog the gears chew the filament (a notch in it), the motor does not skip. Short parts + a chewed notch = a blocked nozzle (e.g. black ABS left in it): purge at 240-255 °C until it runs clean.
- **Extruder steps:** the dual-gear extruder runs **E 140** steps/mm (user 2026-12-18 after short PETG parts, M92 + M500 and Configuration.h; 139.08, the measured value, from 2026-10-26; 140 before) (measured 2026-10-12 with the Bowden tube unhooked: 200 mm out of the extruder, cold, after M302 S0). The example's 95 gave a third too little plastic. To check: unhook the tube, cut flush, extrude 200 mm, measure, then new = old x 200 / measured; restore M302 S170.


1. **Build:** `~/build/Marlin-2.1.2.8` with the four files from `tools/cr10-marlin` copied into `Marlin/`, then `~/build/pio-venv/bin/pio run -e STM32G0B1RE_btt_xfer` (firmware.bin ~209 KB).
2. **Flash over USB** (OctoPrint disconnected, **an SD card in the board**, else the transfer hangs): on the PC `C:\hw\tools\octoprint\.venv\Scripts\python.exe -u C:\hw\prints\skr_upload.py COM4 C:\hw\prints\skr_firmware.bin` (`tools/cr10-marlin/skr_upload.py`, Marlin binary transfer + `M997`). A board with factory firmware: `firmware.bin` in the card's root, power on.
   - Serial helpers on the PC: `C:\hw\prints\skr_q.ps1 "M105_M119"` (6 s per command), `skr_long.ps1`, `skr_vlong.ps1`, `skr_bed.ps1`. An ssh that stalls during a long run does not mean the printer stopped: read the result back (`M503`).
3. **After a change to probe or endstop logic:** check `M119` with the probe far from the bed **before any homing**; it must show `z_min: open`. The first flash had it inverted, and homing would have crashed.
4. **EEPROM:** it survives a reflash of the same version. `M502` + `M500` resets it to the config values.

## 6. Slicer settings that matter

The full, current slicer settings, where each key lives and symptom -> setting: skill **orca-slicer-config** (keep it updated there).

- **PETG:**
  - since 2026-12-20 21:20 UTC (user: "lets rise temp to 240 and maybe lower part fan?", after the cradle + clamps print
    came out with passes not fused and gaps): nozzle 240 °C, first layer 245 °C, fan 15-40 %, overhang fan 60 % (user: "overhang can be 60 maybe"). That
    print's log: the nozzle held 230.0 °C (min 229.4, heater 49 %), the G-code carried the full volume, the fan ran at
    30 % for 56 of 66 m and at 70 % only on 0.6 m of overhang walls, 964 retractions of 2 mm, 77-96 % of the moves
    under 2 mm. Not yet proven by a print. Before it:
  - nozzle 230 °C, first layer 235 °C, retraction 2.0 mm (user; 1.0 until the cradle print of 2026-12-20 oozed), flow ratio 1.0 (user, 2026-12-20 evening, with pressure advance on; 230 because K was read at 230). The same day before: 240/245 with 0.8 mm (a test of six separate bars strung at every travel), then 230/235 with 1.0 mm and flow 0.95 for the K line test; 240/245 first after a jam at 9.5 mm ("probably not melting well"); 230/235 on 2026-12-19; 240/245 for one day 2026-12-18; 230/240 from 2026-10-12; bed 80 °C;
  - pressure advance K 1.2 (`enable_pressure_advance`, `pressure_advance` in the preset; Orca writes `M900 K1.2` after the prime line): line test of 2026-12-20, the user read lines 13 and 14 from the front as the evenest (K 1.1-1.3, step 0.1; a finer pass not done; read at 230 °C);
  - all fans 0, max 6 mm3/s;
  - **no slowdown for layer cooling** (`slow_down_for_layer_cooling` 0 in both filament presets, user 2026-11-04: useless with the part fan; before: slow down below 30 s per layer, minimum 10 mm/s). Short layers get the fan instead.
  - Orca warns "bed temperature too high for the filament" (PETG softening point 70 °C); that is fine.
- **Thin features with air between two beads (2026-12-20, open until K is calibrated):** 1.2 mm walls of the battery holder printed as two separate beads. Not a wall setting: the G-code is closed (two 0.60 mm beads 0.60 mm apart), gap fill / classic walls / 4 walls change nothing there. Cause: plastic arrives late on a short run after a retraction (Bowden pressure lag; the holder has 187 retractions, 10 mm of print between two at the median). Fix: pressure advance in the firmware (LIN_ADVANCE, on since 2026-12-20, `M900 K`), K per filament in the preset. **Analyse the G-code before spending a print** (user): which paths a setting change added and where, the bead widths and centre distances at the bad spot, retractions and run lengths.
- **Pressure advance calibration = Marlin's line test** (user 2026-12-20: "i tought you ganna use series of lines only on first layer"): 21 lines on the first layer, K 0 at the front to 2.0 at the back, each 20 mm at 20 mm/s, 40 mm at 70 mm/s, 20 mm at 20 mm/s, every fifth line 10 mm longer; the evenest line's K goes into the filament preset. Generated by script with the printer's start and end G-code from a slice (`pa_lines_k0_to_2.gcode` in the PC's G-code folder; Orca's Calibration > Pressure advance > PA Line is the same test from the GUI). A settling line lies in front of line 1: say so when asking which line. **Not** a tower of separate bars with K by height (tried first: strings between the bars at every travel, unreadable; user: "crappy test"). Send `M900 K0` after a test: K stays in RAM.
- **ABS:** skill **cr10-abs-printing** (filament `ABS CR-10` + process `0.20mm ABS parts @CR-10`: brim 5 mm, no raft, bed 100, enclosure closed (open, the bed heats too slowly near 95 °C for Marlin's heating watch; 180 s since 2026-11-01), no fan, z-hop 0.4; nozzle 240, max 7 mm3/s).
- **Process:**
  - 3 walls, 5 top / 4 bottom layers, 20 % gyroid infill;
  - top surface at 20 mm/s, monotonic, **no ironing** (user, 2026-10-12: textured look wanted instead). Visible tops: per-object `top_surface_pattern: hilbertcurve`; ironing values if ever needed: flow 15 %, spacing 0.1, 15 mm/s;
  - no raft; supports ON (tree auto), threshold 45° (Orca supports slopes < threshold+1° from horizontal; 30 left 39° outer faces bad), bridges supported (bridge_no_support 0), small overhangs kept. PETG fan: off on the first layer, then always at least 30 % (`reduce_fan_stop_start_freq` 1, user 2026-12-18: the 5-part plate's ~140 s layers got no fan at all), up to 80 % under 45 s layers; overhang/bridge fan 70 % (2026-10-15).
- **Cleaning:** blue ABS residue from earlier prints partly clogged the nozzle; it caused the uneven PETG extrusion. Fix with cold pulls: 255 °C, push through, cool to about 115 °C (130 °C tears PETG), pull.
- **Supports outside spoil the look** (user, 2026-10-14): inside supports are fine; keep them off outer faces with `add_support_volume` blocker boxes.
- **Small features melting:** solved by the part fan on short layers (section 6), not by copies or towers.

- **Part fan (5015, since 2026-10-14):** firmware FAN_MIN_PWM 51 + 100 ms kickstart, so any M106 above 0 spins (20-100 %).
  PETG (user 2026-12-18): first layer off (`close_fan_the_first_x_layers` 1), then never below 30 % (`fan_min_speed` 30,
  `reduce_fan_stop_start_freq` 1 = keep the fan on), rising to 80 % on layers under 45 s (`fan_cooling_layer_time`),
  overhang/bridge fan 70 %, slow_down_layer_time 10 s. Before: fan only on layers under 45 s, first 3 off; ABS: no fan at all since 2026-10-31 (skill cr10-abs-printing).
  Result: the battery holder's posts no longer melt; no copies or cooling tower needed.

- **Check every sliced file for stretched wall lines before printing it** (user, 2026-12-20: "add to skill checking
  this sittuations again", "this is just luck 0.42mm helps here"):
  `python3 ~/k230d-hw/LEAKCAM/tools/gcode-check/thin_walls.py <file.gcode>` on the saved G-code (copy it here with
  `scp home:C:/Users/vlad/.orcaslicer-mcp/gcode/<file> .`). It lists wall lines wider than 1.25 x the nozzle by
  place, and narrow places without plastic; exit 1 = do not print, change the slicing (or the feature) and check
  again. Part of the pre-print checks, like the temperatures and `M900`.
  - Why: Arachne splits a wall into a whole number of lines and stretches them to fill it. Just under the thickness
    where one more line fits they are widest: at 0.45 mm line width and the default minimum wall width (85 %) a
    1.2 mm wall (our minimum printed edge) came out as TWO 0.6 mm lines with nothing between; a middle line came
    only from about 1.24 mm. Two such lines only just meet, and the smallest shortfall (the start after a travel on
    the Bowden) leaves air between them: the "two passes with air in between" on the cradle's bar and on
    round-to-rect transitions (three prints, 2026-12-20; temperature, flow 1.0 and pressure advance did not cure it).
  - The setting that bounds it for every thickness: **`min_bead_width` 50 %** (both process presets, with wall line
    width 0.42): one more line is added as soon as 0.2 mm of it fits, so no line is stretched past about 0.52 mm.
    Measured on the cradle + 4 clamps: wall line wider than 0.50 mm 704 mm at 0.45 / 85 %, 377 mm at 0.42 / 85 %
    (the bar fixed, six other places not), 38 mm at 0.42 / 50 % (no place failing). The price: 114 mm of 23.7 m of
    wall line thinner than 0.30 mm (centre lines between two walls).
  - 0.42 alone was luck for the 1.2 mm bar; never judge a line width by one feature, run the check.

## 7. Orca MCP guard

- **Refused:** the MCP refuses printer connection keys (`print_host`, `printhost_apikey`, ...) and custom G-code by default.
- **Connection keys:** the user sets these in the GUI (the physical printer / Wi-Fi icon).
- **G-code keys:** allowed through `ORCA_MCP_ALLOW_KEYS` in `tools/orcaslicer-mcp/start.bat`.
- **After changing start.bat:** push it, then call `restart`: it ends the old console with the server, so no old console re-runs an edited .bat. Check afterwards that exactly one `serve_http.py` console runs (its parent process and start time).

## 8. Lessons from 2026-10-11/12 (getting the first good PETG prints)

- **Underextrusion on every layer** was the extruder steps: the example's E 95 instead of the dual-gear extruder's 140 (the old firmware's backup has 142; measured 139.08).
  - Check the firmware's own values first (M503) before blaming the nozzle, the temperature or the flow.
  - In an old firmware backup, the default steps table is the float sequence 80,80,400,E.
- **Uneven thread in free air** came from blue ABS residue in the nozzle. Cold pulls cleared it (255 °C, push through, about 115 °C, pull; 130 °C tears PETG).
- **Checking the nozzle size:** extrude slowly and measure the hanging thread with calipers. A 0.4 nozzle gave 0.43 mm.
- **Test before a long print:** slice the whole part, save it, cut the G-code before the 5th `;LAYER_CHANGE`, and append the finish: `G91, G1 Z10, G90, G1 X0 Y300, M104 S0, M140 S0, M84 X Y E`. Upload and judge the first layers.
- **Raft:** its upper layers are open lines by design, and the part's first layer over it looks sparse (it bridges the 0.25 gap). Since the first layer prints well on the glued bed, the user dropped the raft, and also the brim (it already sticks very well). The skirt stays.
- **Speeds the user wants:** the whole model at first-layer pace: walls 20, infill 30, top and gap 20, bridges 20 mm/s; the raft (if any) 20-25. 80 mm/s on the raft interface (the Creality base value) ruined the layer.
- **Cancel during a heat-up wait (M190/M109):** OctoPrint stays "Cancelling" until Marlin finishes the wait (the bed reaches its target), then runs the cancel script. Wait for "Operational" before uploading.
- **Before starting any print, ask whether the bed is clear** (an old test piece ruins the probing and the first layer) and whether there is glue on it.
- **Opening the port from OctoPrint (connect) reset the Melzi** (DTR); the SKR (since 2026-12-07) does not reset on connect. The EEPROM keeps everything either way.
- **Small features melted without a fan** (battery holder posts, 2026-10-12). The fan on short layers fixed it (2026-10-14). **No G-code post-edits or custom G-code markers** (user, 2026-10-12): everything must be a slicer setting the user can see in Orca and reproduce with Print plate.
- **Fuzzy skin: ON by default, ONLY on the outer visible surfaces** (user, 2026-10-15). Box-like, rectangular parts
  get none (the battery holder test, 2026-10-12, looked noisy); faceted parts like the LEAKCAM enclosure get it.
  Never as an object setting alone: Orca's `external` fuzzes the outer contour of EVERY island in a layer, so inner
  posts, pockets and ribs came out imprecise on the first cover. Instead: the object `fuzzy_skin: disabled_fuzzy`, and
  a modifier `add_modifier(object_id, mesh_path, {"fuzzy_skin": "external", "fuzzy_skin_thickness": 0.25,
  "fuzzy_skin_point_distance": 0.4})` whose mesh is a ~1 mm shell just inside the outer visible skin, minus every face
  that mates or fits (fuzz grows walls about +-0.1 mm; fits are 0.2). For the LEAKCAM base and cover:
  `mechanical/enclosure/print/fuzz_regions.py` makes `<part>_fuzz_on.stl` (the skin faces thickened 1 mm in, 0.5 out)
  and `<part>_fuzz_off.stl` (seam band +-1.2 and every opening through the skin, grown 1.2: LED windows, camera can,
  leg bores, USB mouths, mic slot); `print/orient.py PART DIR down_x down_y down_z OUT` turns the part and both into
  plate coordinates; add fuzz_on, then fuzz_off `{"fuzzy_skin": "disabled_fuzzy"}`. (OpenCascade's solid offset fails
  on the form pieces: faces are thickened one by one.) Check in the G-code: outer-wall moves inside the shell short
  (~0.4 mm), elsewhere plain. Modifiers work since the Remote API fix 1ceafed (before, the slicer ignored them).
- **Orientation for visible parts:** outer visible surfaces face up and print last; supports inside are fine.
  LEAKCAM enclosure: cover down = model (0.185, -0.976, -0.116) (2026-10-16 print), base the same mirrored across the
  seam (0.185, 0.976, -0.116) (2026-12-18 print). Tilted like this, the sloped seam faces get tree supports outside
  (round the bed edge of the part).
- **ABS zenja clamps failed (2026-10-31):** organic tree supports (layers 1-90, 18 mm tall, outside the part's ends) broke off the bed: small feet, no brim, the ABS part warped and the nozzle (z-hop 0) knocked them over. ABS with tall trees on the bed needs anchoring (raft, or a support style that gets a brim), no part fan and/or z-hop; PETG got away with the same setup.
- **Brim with tree supports:** Orca's organic tree supports (support_style default) get no brim on their feet, whatever tree_support_brim_width says; Tree Strong slices far heavier (fan duct: 22 h, 87 g support vs 13.5 h, 39 g). A brim only works where the part itself touches the bed, so for a tall part pick an orientation with real bed contact. Supports "on build plate only" keep them out of enclosed air channels (FANG duct).
