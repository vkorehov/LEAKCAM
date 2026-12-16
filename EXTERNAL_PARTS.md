# External (off-board) parts

Parts that are not on the LEAKCAM PCB but are needed to build a unit, fitted by hand: battery, battery
thermistor, camera modules (the primary one: part 6, motorised focus) and the camera cable. Ordered on AliExpress (order list, Sep 2026).
Listing ids expire; the "actual hardware" column is what the listing physically is, so the
part can be re-sourced from any vendor.

| # | Ordered (AliExpress) | Variant / qty | Actual hardware | Mates with on the board |
|---|---|---|---|---|
| 1 | [1005004518439613](https://www.aliexpress.com/item/1005004518439613.html) MF52D NTC, Shenzhen Weiheng Store | 10k B3435 L10CM, 5 pcs x1, EUR 0.42 | MF52D-103F-3435 epoxy bead NTC (Cantherm / Nanjing Shiheng MF52D 103F3435-100 equivalent), 3 mm head, 100 mm leads | JT (TS pad of the BQ24072 charger) to GND |
| 2 | [1005012836237910](https://www.aliexpress.com/item/1005012836237910.html) 503450/523450 LiPo, da da xiong Authorized Store | 2 pcs x1, EUR 5.69 | 503450 lithium-polymer cell, 3.7 V 1000 mAh, with protection PCM and JST PH 2.0 2-pin plug | JB1 (and JB2 for a second cell in parallel): 0.6 mm solder-wire pads, BAT / GND |
| 3 | [1005008549434548](https://www.aliexpress.com/item/1005008549434548.html) 15-to-22 pin FPC, HONG KONG CCD LIMITED | 4 cm, x1 (20 Sep) + x3 (22 Sep, order 3077051597297163), EUR 1.49 each | Raspberry Pi Zero style camera adapter FFC: 15-pin 1.0 mm pitch (camera end) to 22-pin 0.5 mm pitch (board end), 40 mm, gold contacts | J4 (bottom) and J5 (top), 05B20L22P 22-pin 0.5 mm |
| 5 | [1005007474473512](https://www.aliexpress.com/item/1005007474473512.html) OV5647 "Pi 5 / Zero" camera, MICROBOT Store | standard lens, x1 (7 Sep), EUR 3.79 | Pi camera v1.3 form-factor OV5647 board with the standard ~70-degree lens; useful for bring-up before the fisheye units arrive | J4 / J5 through part 3 |
| 6 | [1005006279352733](https://www.aliexpress.com/item/1005006279352733.html) OV5647 camera "AF 65/120", All Great Store | AF-120 Degrees, x5 (19 Nov, order 3077933469917163), EUR 11.99 each, EUR 66.00 with shipping | Pi camera v1.3 form-factor OV5647 board with a motorised-focus (VCM) 120-degree lens, focus driver DW9714 (a seller's listing of the same module), 15-pin FFC connector. **The primary camera** (user, 2026-11-19) | J4 / J5 through part 3 |
| 4 | [1005003352074982](https://www.aliexpress.com/item/1005003352074982.html) OV5647 camera "for Raspberry Pi 3/4", Aideepen Office Store | 222 Degree, x2, EUR 8.89 each | Raspberry Pi camera v1.3 form-factor board (25 x 24 mm) with OV5647 5 MP sensor and an M12 222-degree fisheye lens, 15-pin FFC connector | J4 / J5 through part 3 |

## 1. Thermistor MF52D-103F-3435

- R25 = 10 kOhm +-1 %, B25/50 = 3435 K, operating range -40 to +125 C, dissipation
  constant 2 mW/C, thermal time constant about 7 s, max power 50 mW (MF52 series datasheet).
- The BQ24072 TS input is designed around a 10 k NTC with B = 3435 (Semitec 103AT curve);
  the resulting charge window is about 0 to 45 C. The B3950 variant sold in the same
  listing would shift both thresholds; do not substitute it.
- Wiring: one lead to JT (TS), the other to GND. Glue the bead to the battery pouch.
- Charger settings on the board for reference: R7 1 k on ISET (about 0.89 A fast charge),
  R5 1.5 k on ILIM (about 1.0 A input limit), R21 47 k on TMR (about 6.3 h safety timer).

## 2. Battery 503450, 1000 mAh

- Nominal 3.7 V, charge limit 4.20 V, discharge cut-off 3.0 V, standard charge 1 C
  (1000 mA), max continuous discharge 1 C, charge temperature 0 to 45 C, about
  5.0 x 34 x 50 mm, about 22 g (generic 503450 specification; "523450" in the title is
  the 5.2 mm thick sibling). Built-in PCM for over-charge / over-discharge / short.
- The 3.0 V cut-off is the recommended end of discharge, not the PCM's trip point: the cell
  sat at 2.9 V on 2026-10-19 without a cut (generic PCMs trip ~2.4-2.5 V, not measured).
  The board does not stop itself (no firmware cutoff since 2026-12-09, DESIGN.md 5.3.1; bugs/bug-004 accepted): it
  runs until the PCM cuts, and the BL616 with its 3.3 V regulator works down to 2.0 V on the battery plug (measured
  2026-12-13 on the cat-feeder's board, the same circuit).
- The board charges at about 0.89 A, which is 0.9 C for one cell (0.45 C with two cells in
  parallel on JB1 + JB2); within the cell's 1 C rating.
- Connection: the board has no battery connector. Cut the JST PH plug off and solder the
  leads to JB1 (pin 1 BAT, pin 2 GND, 0.6 mm holes, 1.6 mm pitch); JB2 is a second, parallel
  pad pair for the second cell. S1, S2 and S3 (the JST PH sockets) are the three leak-probe
  inputs, not battery connectors.
- **Check polarity before soldering.** Aftermarket packs do not follow one wire-colour
  convention. Measure which lead is positive and solder it to JB1 pin 1 (BAT); the PCM does
  not protect against reverse connection. With two cells, match their voltages to within
  about 0.1 V before joining them on JB1/JB2.

## 3. Camera adapter cable, 15-pin to 22-pin, 40 mm

- Standard Raspberry Pi Zero camera cable: 15-pin 1.0 mm end into the camera board,
  22-pin 0.5 mm end into J4/J5 (05B20L22P, verified compatible with the Pi Zero camera
  connector pinout).
- **Fits rev 1 since the J4/J5 rework (bugs/bug-005):** with the original bottom-contact 05B20L22P this cable landed
  the camera's 3V3 on J4 pin 1 (GND) (2026-10-24); rev 1's J4/J5 were reworked to the reference board's top-contact
  AFC07-S22ECA-00 (2026-11-11), so the standard Pi Zero cable (same-side contacts) is the right one; test030 captured
  on both connectors through it. The rotated cameras (lens out) need longer cables. Before power after any cable
  change: continuity camera pin 15 (3V3) -> J4/J5 pin 22 (bug-005). A bottom-contact connector again (rev 2's
  reversed pinout, v2.txt item 9) changes this rule.
- Four cables in total (one on 20 Sep, three more on 22 Sep), enough for two cameras plus
  spares. The 15-pin FFC usually bundled with the camera board does not fit the 22-pin
  connector.
- Cable length sets where the folded-back camera lands. With the connectors at the lower
  board edge and the cable folded 180 degrees, a 40 mm cable puts the 25 x 24 mm camera
  board at about y = 35 to 59 mm, overlapping the antenna element at y = 55.5 to 60.7 mm.
  Keep the camera board's upper edge below y = 43 mm (12 mm from the antenna, about
  lambda/10 at 2.45 GHz): loop the slack in the fold or use a shorter cable. The bottom-side
  camera sits over the ground plane and is not critical, but keep it to the same limit.

## 4. Camera module OV5647, 222-degree fisheye

- **Not in the product any more** (user, 2026-12-16: both cameras motorised, part 6); kept for bench use only.

- Board: Raspberry Pi camera v1.3 clone, 25 x 24 mm, 15-pin FFC connector on the short
  edge, four mounting holes.
- Sensor: OmniVision OV5647, 1/4 inch, 5 MP (2592 x 1944 stills), 1080p30 / 720p60 video,
  2-lane MIPI CSI-2, I2C address 0x36.
- Lens: M12 fisheye marked 222 degrees. On a 1/4 inch sensor such lenses image a circle
  smaller than the sensor, so the usable picture is a circular field with a dark border and
  the effective resolution is below the sensor's. The listing's "3.6MM" is a separate
  variant name (a 3.6 mm standard lens, roughly 65 degrees), not a property of the
  222-degree unit.
- Two ordered: CAM1 on J5 (top side, MIPI_RX2 on the K230D) and CAM2 on J4 (bottom side,
  MIPI_RX0). Both are driven from 3V3 through J4/J5 pin 22.
- Mechanical: a 222-degree lens must see past the board edge and the enclosure; nothing
  may protrude into its hemisphere, and the two cameras on opposite sides give near-full
  spherical coverage only if both lenses stand proud of the enclosure surface.

## 5. Leak probe (v1, in development)

The probe plugs into S1, S2 or S3 (JST PH, 2 pins): two electrodes that water bridges; the board sees the node fall
below 1.10 V (tests/test034). Design rules found so far:

- **At least 4-5 mm between the probe's traces everywhere** (user, 2026-10-31). A dried salt film bridged the narrow
  gap at the wire joints of the v1 probe board and held the probe wet for hours with dry tips (318 mV; 1647 mV, dry,
  once rewired to wider-gap pads).
- Only the sensing tips exposed; conformal coat or potting over the wire joints and the rest of the traces.
- Sensing tips gold plated (ENIG or hard gold) ideally (user, 2026-10-31): bare copper or HASL tin corrodes in water
  and salt, and the DC across the tips speeds it up.

## 6. Camera module OV5647, motorised focus (VCM), 120 degrees: the primary camera

- **The primary design since 2026-11-19** (user: "motorized focus is killer feature even lens are not so wide, it is
  much more usefull to end customer. so make this primary design now"): every unit gets two of these, one per side,
  both motorised (user, 2026-12-16; the earlier plan of one fisheye side as a bench comparison is dropped, the
  enclosure no longer takes part 4). DESIGN.md 5.3.31.
- Ordered: 5 x "AF-120 Degrees", All Great Store, 19 Nov 2026 (order 3077933469917163), EUR 11.99 each, EUR 66.00
  with shipping. Only the variants named "AF-..." are motorised; the plain "65 / 120 / 160 Degrees" ones on the same
  listings are fixed focus.
- Board: Raspberry Pi camera v1.3 clone, ~25 x 24 mm, module marked "P5V04A SUNNY" (listing photo), 15-pin 1.0 mm FFC
  connector on the short edge, 15 cm cable in the box (does not fit J4/J5: part 3, with bug-005's contact-side rule).
- Sensor: OV5647, as part 4 (I2C 0x36).
- Lens: a phone-type lens in a voice-coil (VCM) can, 120 degrees as sold (diagonal or horizontal not stated). No VCM
  lens wider than 120 degrees exists for the OV5647 (2026-11-19 search): a VCM moves only a small lens, not an M12.
- Focus driver: **DW9714** (10-bit current-sink DAC, I2C 0x0C 7-bit, XSD shutdown), stated for the same module by
  another seller (AliSupplier Store, 1005003660962959): confirm with an I2C scan on arrival. The K230 needs a driver
  for it (a few I2C writes) and an autofocus loop (DESIGN.md 5.3.17).
- **To measure on arrival:** the VCM can's outline and height above the board (the enclosure's lens opening and how
  far the lens must stand out of the plastic), the focus range, the field of view (diagonal / horizontal), the VCM's
  current while it holds a position (battery budget), its I2C address.
