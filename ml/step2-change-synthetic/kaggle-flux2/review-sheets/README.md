# FLUX.2 leak review sheets (ML.txt 4.18)

The 20 held-out test leaks (2 a kind), painted into the masks of the approved Nano Banana leaks. Judged by eye.

| Sheet | Columns |
|---|---|
| `lora-v1-darkening-only-{ceiling,floor}.jpg` | original, Nano Banana, klein base 4B + LoRA v1 (512 px), the same with only its darkening kept |
| `lora-v1-vs-no-lora-{ceiling,floor}.jpg` | original, Nano Banana, klein base 4B without LoRA (512), with LoRA v1 (512), the LoRA's label in red |
| `no-lora-klein4b-vs-base4b-{ceiling,floor}.jpg` | original, Nano Banana, klein 4B (4 steps, 1024), klein base 4B (28 steps, 1024), base 4B's label in red |

| Variant (512 px, same seed) | Good | Plausible | Nothing | Wrong |
|---|---|---|---|---|
| No LoRA | ~1 | 4 | 11 | 4 |
| LoRA v1 | 6 | 5 | 5 | 3 (colour casts) |
| LoRA v1, darkening only | 7 | 8 | 5 | 0 |
