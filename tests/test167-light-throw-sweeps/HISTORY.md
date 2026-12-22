# test167 history

## Runs

- 2026-12-22 20:25 UTC, rehearsal of `dark-200` (unit not assembled): the whole procedure ran, 10 settings, 359 s.

## Obstacles

- 2026-12-22 the rehearsal chose 100 % LEDs though 75 % was as good -> faults were compared rounded to 0.1, so 0.12 and 0.16
  fell on two sides of a step -> faults within `EQUAL` (0.1) of the least are equal, then the least LED light wins
  (run.py `judge`); the same pictures judged again: 75 %.
