# test005: history

Earlier runs, superseded findings and obstacles, newest first. Current state: README.md.

## Runs

- 2026-12-20, 9 full flashes in a row with the 300 ms loader (flash_nand.sh, then 95 s of console each): every one
  rc 0 in 30 s; the loader high-speed on the ROM's port every time (24 high-speed enumerations, 0 full-speed); each:
  9 parts, 2855 pages written and read back, 20145 blank, 362 blocks erased, 0 bad blocks skipped, 0 pages re-read,
  bad-block scan 0 of 2048 on both passes; each boot: no `not toc`, /bin 5 files, /sdcard 1 file, the app started.

### Automated run 2026-11-11 (run.py, 94 s): pass

5 NAND boots of the flashed image, /sdcard/app:

    cam_shot                                842640
    leakcam_wake                            5181000
    leakcam_stream                          1034976
    venctest                                79600
    leakcam_kputest                         4397680
    leakcam_change.kmodel                   211488
    leakcam_hist                            100376
    fdump                                   75376
    leakcam_cpubench                        75376
    memtest                                 67120
    leakcam_agent                           87552


### Automated run 2026-10-25 (run.py, 93 s): pass

5 NAND boots of the flashed image, /sdcard/app:

    leakcam_wake                            5181000
    leakcam_stream                          1030880
    leakcam_change.kmodel                   211488
    leakcam_hist                            100376
    memtest                                 67120
    leakcam_agent                           87552

### Run 2026-10-17/18: pass

Status: **pass** (2026-10-17).

| Step | Result | |
|---|---|---|
| Full image to NAND (pad check OK) | written; boot: see test006 | pass |
| Re-flash a booting board without the B1 short | `pt_boot1 high` + reset: ROM falls back to USB boot | pass |
| Re-flash over an old image | stale blocks broke UFFS until the range is erased first | fixed (`flash_nand.sh`) |

**Pass.**

#### Temperature

Not recorded (the test ran before the temperature rule, 2026-10-21). If re-run: K230 die (`chip_temp`) and board (AHT20) at start, peak and end.

## Obstacles

- **2026-12-20: the full image no longer flashed: `write failed @ 128832` / `@ 257664` on /bin, `WRITE ERROR,
  0xFFFFFFFF`; afterwards the board booted with both file systems empty or did not boot** (the product image for the
  focus motors, the first flash since 2026-11-20; `k230_flash_cli` and its files unchanged since 2026-09-24).
  **Root cause (found last, 2026-12-20 13:56 UTC): the burn loader's USB device came up at full speed.** U-Boot's
  gadget start takes the device off the bus for only 20 us; the host does not see that as a disconnect after the
  boot ROM's device, and the loader then enumerated at full speed every time (kernel log, 34 of 34 today: "K230 USB
  Boot Device" high-speed, 4 s later "USB download gadget" full-speed, "not running at top speed"; the stock loader
  and ours alike). Two things follow from full speed, and they are the failures below:
  (a) packets are 64 bytes, so the flasher's transfers of whole 2112-byte records (62 records = 130944 = 2046 x 64)
  end without a short packet, the loader's 128 KiB USB requests run across them and it gets the stream cut every
  131072 bytes, inside a record (cause 2); at high speed (512-byte packets) each transfer ends short and the stock
  loader gets whole records (not shown directly: the stock loader cannot be made high-speed here);
  (b) the VM puts a full-speed device on another virtual hub (2-3.x, the ROM on 2-4.x), and the flasher waits for the
  loader on the ROM's port path: with the ROM on hub port 1 the paths happen to match ("2-1"), with the ROM on port 2
  (after the BL616 re-enumerated on port 1) the flasher polled "No devices found" until its timeout, the erase step
  never ran and flash_nand.sh still said "flashed".
  -> `uboot/burn_board.py`: 300 ms off the bus before the loader's device appears. Result: the loader high-speed on
  the ROM's port, erase 8 s + write 20 s (was 8 + 60), 9 flashes in a row below. Why 20 us was enough until
  2026-11-20 (25 s flashes then = high speed): the bench Mac was changed to an M3 one in between (user, 2026-12-20);
  nothing on the board or in the tools changed. The old host took the 20 us glitch in a way that ended at high
  speed, the new one does not; the kernel logs do not reach back to show it.
  What it looked like, in the order found:
  1. *Not the NAND, not the speed.* A boot-parts-only image (no /bin, /sdcard) flashed and booted, the kernel mounted
     both partitions empty and wrote to them; the stock loader with its NAND clock patched to 25 and 10 MHz failed
     the same way. Test images of one spare-area part at 160M: up to 61 pages pass, 62 and more fail.
  2. *The stock burn loader cannot write a spare-area part longer than one USB chunk.* The flasher sends such a part
     (/bin, /sdcard: UFFS images, records of 2048 + 64 bytes) as a byte stream cut every 131072 bytes, so a record
     straddles each cut; the loader inside libkburn.so (U-Boot 2022.10-00049-g71769298) takes each chunk as whole
     records and moves its NAND position by the bytes received (disassembly), and the second chunk fails.
     -> our own burn loader: `firmware/k230_board/burn_loader.sh` builds the SDK U-Boot's burn tool with
     `uboot/kburn_oob.py` (the 32-byte write command, a record cut by a chunk's end kept for the next chunk, a block
     erased when the write reaches it, bad blocks skipped), `flash_nand.sh` passes it with `--custom-loader`.
  3. *The SDK's burn tool config does not start* ("read cpu info failed", "Device found, but it's not of type UBOOT"):
     its dram_init() probes the DDR at address 0, and a burn loader runs from SRAM with the DDR untrained. The stock
     loader has no such probe and takes its memory from the device tree. -> `uboot/burn_board.py` (dram_init from the
     /memory node for CONFIG_KBURN).
  4. *`ERROR CMD SIZE` (24):* the flasher asks the loader's version (vendor request, wValue 1) and sends the 32-byte
     write command with the part's flag only to version 1; ours answered nothing. -> answered with 1 (kburn_oob.py).
  5. *Files written, both file systems empty, "tree: unclean page found, block 400 page 1", "DIR 0, FILE 0":* U-Boot's
     spare layout for the W25N02KV gives "user" bytes from offset 2 of each 16, RT-Smart's from offset 4
     (flash/winbond.c w25n02kv_ooblayout_user), so tags written with MTD_OPS_AUTO_OOB sit 2 bytes off where the
     kernel's UFFS reads them. -> the loader places the tag's 16 bytes in the kernel's layout (kburn_oob.py
     mtd_write_record). Result: /bin 5 files, /sdcard revision.txt, sizes and text as the image.
  Also met on the way:
  - `k230_flash_cli -a <addr> -f <file>` ignores the address for a plain file (it went to 0x0): only kdimg parts
    carry addresses.
  - **`k230_run_system: not toc exit: -7` (the SPL finds no boot table at 0xE0000), every boot, twice.** First
    after the one-part test images written with the stock loader (each kdimg carries its own boot table, written
    over the board's without an erase of that block: likely that). Then again after the FIRST full flash with our
    loader, 3 boots in a row; the second full flash booted. Not proven after the fact (that flash's console was not
    readable). What is known now: a flash step that never found the loader passed silently (root cause (b)), so
    "all parts 100 %" on an unerased or half-written chip was possible; the chip has no block marked bad (the loader's
    scan, read twice: 0 of 2048), so a skipped table block is ruled out. Since the fix every flash step must show its
    end (flash_nand.sh), every written page is read back by the loader, and 9 flashes in a row booted (Runs, 2026-12-20).
  - After a failed write the stock loader does not answer any more: every later run needs the ROM again (off, on).
  - K230 UART0 is shorted on this board (user): the stock loader's console (UART0, 115200) cannot be read; ours
    prints on UART1 at the link's rate (dts `k230d_leakcam_burn.dts`, the UART1 clocks switched on in
    burn_board.py). Nothing of it reached /dev/ttyACM1: in `k230 usbboot` the BL616's link pins stayed parked
    (the link's UART started only with a session). -> the BL616 listens in `k230 usbboot` too
    (k230_session_listen(), receive only; both firmwares, 2026-12-20): the loader's console is on /dev/ttyACM1.
  - The loader printed one line per USB control request, and the flasher asks ~200 times a second: 1 MB of console per
    flash that hid everything else -> removed (kburn_oob.py). It now prints each part's request, the blocks marked
    bad (scanned twice), every skipped block, failed erase or wrong read-back, and running totals.
  - I edited flash_nand.sh while a run of it was going: sh reads a script as it runs, the run ended in "Syntax
    error". Never edit a running script.
  - Cutting the image into parts of under one chunk (genimage) is a dead end: the flasher pads each part to 4096
    and then to whole records, past the part's end.
  - Failures now name themselves in the flasher's log: `WRITE ERROR, 0xE1..0xE7` (kburn_oob.py's header).
  - "found bad block 384" (the first block of /bin), printed by the old system before all this: the chip has no
    block marked bad (the loader's scan of all 2048, read twice, 2026-12-20), and /bin mounts with every file. So it
    was not a worn or marked block; what made UFFS say it then is not known (if after a failed flash: a half-written
    file system).
- **`flash_nand.sh` said "flashed" after a failed write** (2026-10-21: the board lost power during the /sdcard write) ->
  `k230_flash_cli` exits 0 when a write fails -> the script now stops on `^(Write|Erase) .* failed`. The line `usb bulk
  read data failed ... LIBUSB_ERROR_TIMEOUT` during the long erase is normal (the erase still ends "done").
- **x86-only `k230_flash_cli`** -> run in the container with `--privileged -v /dev/bus/usb`.
- **"No devices found. Polling" after the loader** -> no USB hot-plug events in the container ->
  `--network host -v /run/udev:/run/udev:ro` (+ "connect to Linux" on the Mac until 2026-10-24; popups are off now).
- **Read-back fails** -> the loader can't read SPI NAND -> verify by booting.
- **Re-flash needs B1 short** -> `pt_boot1 high` + `pt_hold` + `pt_run`; flash without `--auto-reboot`.
- **Re-flash leaves stale blocks** -> the loader does not erase beyond each image -> erase first.
