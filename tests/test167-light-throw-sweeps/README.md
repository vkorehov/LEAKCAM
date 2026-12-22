# test167: the best shot settings for every light and distance (whole product flow, product firmware)

Status: **planned: waits for the assembled unit (base printed 2026-12-22, cover next); only the procedure is rehearsed.**

User 2026-12-22: "we need to have sweeps of perfect settings for each conditions. dark, side lights profiling, fill
lights from side, fill uniform, daylight from side, dayliight uniform"; "various throw distances ... 20cm, 50cm, 1m, 1.5m,
2m, 2.5m"; "lets try getting this conditions by my hands"; "but first we need to have mechanical assembly done
successfully". The results are the photographer net's real labels (leakcam-ml `photographer-net-ml-plan.md` 4.3).

## Before the first case

1. **The unit assembled:** base and cover fitted, both cameras and all LED strips in their final places and angles, nothing
   in front of the LEDs, the cables behind the unit. Check: one lit picture of a plain wall at 1 m, no dark bands on it.
   A bare board gives other shadows and another LED pattern: its pictures are a rehearsal, never a sample.
2. Power without the PC: a USB charger or power bank, so the unit can move; everything goes over Wi-Fi.
3. A plain light wall with a strip of tape marks on the floor at 0.2, 0.5, 1, 1.5, 2 and 2.5 m, measured from the lens.
   On the wall: a sheet of printed text (sharpness), a white and a grey sheet (colour, burnt parts), and a small box standing
   out about 5 cm (it shows how hard the shadows are). Facing a wall gives every distance without a ladder; the ceiling,
   2 m up, is the check at the end.
4. One lamp on a stand or chair, warm; a white cloth or baking paper as the diffuser.

## The 36 cases

A case is `<light>-<distance in cm>`: `dark-020` to `day-even-250`.

| Light | How to set it by hand | The look passes when |
|---|---|---|
| `dark` | all lamps off, curtains shut | without LEDs brightness under 20 |
| `side-hard` | one bare lamp level with the unit, beside the view, 1-2 m from the wall: the box throws a sharp shadow | one side at least 2 x the other |
| `side-soft` | the same lamp through the cloth, or bounced off a side wall: the box's shadow is soft | one side at least 2 x the other |
| `even-soft` | the lamp bounced off the wall behind the unit, or two soft lamps left and right alike | sides within 1.4 x |
| `day-side` | lamps off, one window beside the view | one side at least 2 x the other |
| `day-even` | lamps off, the window behind the unit, or an overcast sky | sides within 1.4 x |

each at 20, 50, 100, 150, 200 and 250 cm. Soft or hard cannot be measured by the look: judge it by the box's shadow.
Close up the unit itself may shade the wall: at 20 cm an even light may not be possible. Then `--anyway`, and it is noted.

**Order: fewest moves.** The distance is the slow change, the light the fast one:

| Session | When | Cases | Time |
|---|---|---|---|
| A | evening, dark outside | `dark`, `side-hard`, `side-soft`, `even-soft` at each distance: 24 | 24 x 6-7 min = about 2.6 h of sweeps, plus moving the lamp and the unit |
| B | midday, 10:00-14:00 | `day-side`, `day-even` at each distance: 12 | 12 x 6-7 min = about 1.3 h, plus moving the unit |
| C | evening | the ceiling 2 m up: `dark`, `even-soft`, compared with the wall's | 2 x 6-7 min |

## Steps (each case)

1. Set the light, put the unit at the mark, step out of the view. `run.py --case <case> --look` says whether the light is
   what the case asks (repeat until ok).
2. `run.py --case <case>`: the look again, then the sweep: LEDs at 0, 50, 75 and 100 %, each with the longest exposure
   66 and 264 ms (dark without LEDs: only the look), then at the best LED power 132 ms, then the best setting with
   the target at 90 and 120. 11 settings at most, both cameras.
3. The best setting (`best.txt`): the least fault (noise over 0.15, edge under 90 % of the case's sharpest, over 1 %
   burnt, brightness outside 90-125); among equals (faults within 0.1) the least LED light, because the LEDs throw shadows and cost
   battery; then the least noise. The limits are provisional, from the dark room (test166).
4. Look at the pictures: nobody in view, the choice looks right. `run.py --list` shows what is left.

## Pass

The unit assembled as above; the look ok (or `--anyway` with a note in HISTORY.md); both pictures for every setting; a best setting whose fault is
under 0.5, or the reason why this light and distance have none (then it is a finding about the LEDs or the lens).

## Needs

K230: job.c, shot.c (`lit=`, `ledpct=`, `tmax=`, `target=`), vicap_cap.c, led_rtsmart.c. Server: check.go (mocked answers). Runner:
pictures.py (`shoot`, `sim_tokens`, `measure`), phone.py `check_answer`.

## Result

No case yet. Rehearsal (`--rehearsal`, not the assembled unit), dark, about 2 m, 2026-12-22 20:25 UTC: 10 settings in 359 s; the
best: LEDs 75 %, 264 ms, target 105 (fault 0.16; 100 % LEDs 0.12, equal, with a third more LED light).

## Metrics

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Case time (look + sweep) | 359 s (10 settings, dark) | - | rehearsal 2026-12-22; about 36 s per setting |
| Best setting per case (36) | not run | fault < 0.5 | best.txt |
| Boot, power-on -> READY (median / max of 5) | n/a: not run yet; the leak check's own are in test166 | | |
| This part's boot share | n/a: not run yet; the leak check's own are in test166 | | |
| Test run time | n/a: not run yet; the leak check's own are in test166 | | |
| Current idle / during (min / avg / peak) | n/a: not run yet; the leak check's own are in test166 | | |
| Voltage under load (min) | n/a: not run yet; the leak check's own are in test166 | | |
| Power, energy per operation | n/a: not run yet; the leak check's own are in test166 | | |
| Per day | n/a: not run yet; the leak check's own are in test166 | | |
| Temperature die / board (start / peak / end) | n/a: not run yet; the leak check's own are in test166 | | |
| Memory BL616 / K230 (start / min / end), leak | n/a: not run yet; the leak check's own are in test166 | | |
| Image (sizes) | n/a: not run yet; the leak check's own are in test166 | | |
| Compile flags | n/a: not run yet; the leak check's own are in test166 | | |
| Features over the minimal image | n/a: not run yet; the leak check's own are in test166 | | |
| Optimised build (-O3, LTO, -march) | n/a: not run yet; the leak check's own are in test166 | | |
