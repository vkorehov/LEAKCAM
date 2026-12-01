# FLUX.2 leak review sheets (ML.txt 4.18)

The 20 held-out test leaks (2 a kind), painted into the masks of the approved Nano Banana leaks. Judged by eye.

| Sheet | Columns |
|---|---|
| `zoom-vs-v2.jpg` | rows 03 09 10 13 16 01 05 15: the mask, the dry scene, LoRA v2, v2 with the 192 px crop and up to 2 new seeds (the fix test before the batch, 2026-11-30) |
| `lora-v2-vs-v1-{ceiling,floor}.jpg` | original, Nano Banana, LoRA v1 darkening only, LoRA v2 darkening only, v2 with guidance 7 darkening only (only on the six v1 left empty) |
| `lora-v1-darkening-only-{ceiling,floor}.jpg` | original, Nano Banana, klein base 4B + LoRA v1 (512 px), the same with only its darkening kept |
| `lora-v1-vs-no-lora-{ceiling,floor}.jpg` | original, Nano Banana, klein base 4B without LoRA (512), with LoRA v1 (512), the LoRA's label in red |
| `no-lora-klein4b-vs-base4b-{ceiling,floor}.jpg` | original, Nano Banana, klein 4B (4 steps, 1024), klein base 4B (28 steps, 1024), base 4B's label in red |

| Variant (512 px, same seed) | Good | Plausible | Nothing | Wrong |
|---|---|---|---|---|
| No LoRA | ~1 | 4 | 11 | 4 |
| LoRA v1 | 6 | 5 | 5 | 3 (colour casts) |
| LoRA v1, darkening only | 7 | 8 | 5 | 0 |
| LoRA v2 (faint kinds x3, 600 steps), darkening only | 12 | 3 | 5 | 0 |

v2 with guidance 7 (on 01, 02, 03, 09, 10, 16 only): draws the faint ceiling damp spot 01 that v2 alone misses; 03,
the seam seeps 09/10 and drop 16 still empty.
