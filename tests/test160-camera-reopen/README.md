# test160: the cameras closed and opened again in one program run: the K230 crashes and failures after it (whole product flow, product firmware)

Status: **root causes found; the kernel crash fixed (kernel wraps); the heap wear DECIDED away: no reopen inside one program run, a failed grab ends the program and the check runs again on a fresh K230 (DESIGN.md 5.3.3, tests/test161; the token `reopen` removed)** (2026-11-19).

User 2026-11-19: "need to find rootcauses for all crashes". After a failed grab job.c closes the cameras (and the
microphone) and opens them again at the next check. That path crashed the K230 kernel or left it without cameras.
The K230 test token `reopen` (job.c) makes every check take it, so it is tested without a broken grab.

## Setup

Product BL616 pair + product K230 image with the token `reopen`, full firmware, USB power, the server's answer mocked.

## Needs (build features and dependencies)

K230: job.c (`cams_close`, `open_cams`, `mic_first`, the token `reopen`), vicap_cap.c (`cap_vb_up`, `cap_close_all`),
audio.c, jpeg_hw.c, wb.c (`wb_cams_closed`). Runner: scratch probes (reopenprobe.py: kernel heap and threads per
check; multicheck.py: both consoles through N checks).

## Steps

1. Fresh K230 (`k230 off`, READY), the sim file reset (`rm`, then `cp /sdcard/revision.txt`: msh's cp does not
   truncate), `echo reopen /sdcard/leakcam/sim`.
2. N leak checks (6, 7, 12), each closing and opening the cameras, the microphone and the JPEG encoder; after each
   msh `free` (the kernel heap), `ps`, `list_page`; both consoles recorded.

## Pass

Every check sends both pictures, no K230 crash, the kernel heap back to the same value after every cycle.

## Result

Three causes, in the order they showed:
1. **The VB exit failed** ("Blk in this pool(8) occupied by someone"): the JPEG encoder's pool stayed open across
   checks; the reopen's VB init then failed ("VB is initialized!") and no camera opened again; and job.c's `ncams` stuck
   at 0 never tried again. Fixed: `cams_close()` closes the microphone, the JPEG encoder, then the cameras; 0 cameras
   is tried again at the next check.
2. **The kernel crash** `(thread != RT_NULL) assertion failed at rt_thread_startup`: Canaan's kernel audio driver
   (libaudio.a, ai_dev_i2s.o, disassembled) starts two threads with **320 KB stacks** each (`lui a3,0x50`) and never
   checks the create. With the camera pipelines open (the 9 MB kernel heap 8.27 MB at its peak) a reopened microphone
   found no 320 KB block. Not the cause (measured): thread IDs (41 of 64), pages (9427 free), the user thread create
   (logged around it), the kernel's late thread release (a 2 s wait changed nothing); the microphone alone reopens
   fine. **Fixed with kernel wraps** (firmware/k230_board/rtsmart/kwrap/leakcam_kwrap.c, `-Wl,--wrap=` in
   rtconfig.py by install.sh): the two threads get 32 KB (measured: 1-1.6 KB used, 3-5 %), and rt_thread_startup(NULL)
   is refused with a log line instead of the assertion. The cameras open: 1 845 440 B of the kernel heap free instead
   of 1 254 720 (peak 7.68 MB instead of 8.27). 12 reopens: no kernel crash. Also the microphone opens right after the
   VB init, before the camera pipelines (cap.h cap_vb_up).
3. **A user-space page fault** in CamerIcIspWbSetGains: wb.c kept the ISP contexts of the first open and wrote the
   preset gains through them after the reopen. Fixed: `wb_cams_closed()` forgets them at every close.

**Why the kernel heap shrinks (found 2026-11-19 11:00-11:15 UTC, a kernel heap tracer: `--wrap=rt_malloc/rt_free/
rt_realloc/rt_calloc` recording each block's caller, an SDK-copy experiment):** of the 1810 blocks one reopen
allocated, 69 outlive the next close, 4040 B: `futex_create` 13 (936 B), `rt_object_allocate` 27 (1784 B),
`lwp_user_object_add` 20 (800 B), `_pthread_mutex_init` 7 (448 B), `lwp_map_area_insert` 2 (72 B). All of them are
RT-Smart's kernel side of **user-space** sync objects, and user space is clean: a tracer on our program
(`--wrap=pthread_mutex_init/destroy`, cond, sem: our code and Canaan's libvicap/libisp) found 0 objects of an open
alive after its close. The kernel keeps them anyway:
- **futexes** (rt-thread/components/lwp/lwp_futex.c): a kernel futex object is made the first time a thread waits on
  a new user address and has **no delete path** (only the process's exit frees it); Canaan's libraries allocate their
  mutexes and conditions afresh on every open, so every open leaves its waited-on addresses behind (13);
- **pmutexes** (lwp_pmutex.c): made by `pthread_mutex_init` or **lazily at the first contended lock** of a mutex never
  initialised (a zeroed mutex in a calloc'd struct is valid in musl), deleted only by an explicit destroy: the
  implicitly made ones are never destroyed (7).
The VPU's later "no memory" with ~1.8 MB still free is not the 4 KB a cycle alone (9 cycles: ~36 KB): the heap is
also broken up (inferred, not measured: the largest free block is not reported).

**Open: the kernel heap wears down.** Each close and reopen loses ~4.3 KB of the kernel heap (1 254 720 -> 1 241 088
-> 1 236 800 -> 1 232 256 -> 1 228 416 B free after checks 1-5; 1 221 312 after 7 more) and breaks it up: after ~7-12
cycles the JPEG encoder's VPU finds no memory (`mvx_mmu_alloc_pages>malloc failed`, `Could not find pages for RPC
resize`: a check without pictures) and the audio driver's unchecked create crashes the kernel again (12-check run,
check 3 of the second series). 6 reopens in a row passed twice (checks 2-7), 12 did not. With the wraps (10:10 UTC
image): no crash in 12, but from check 9 the VPU found no memory (3 checks without pictures) and at the end the
program's own threads were not created (`thread leakcam (131072 B stack) not created`): the wear stays. Proposed (the
user's decision): no reopen inside one program run; a failed grab ends the program and the BL616 restarts the K230 (a
fresh kernel heap, ~1 s). **Decided 2026-11-19** ("lets just exit program"): built as proposed, tested by test161.

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> READY (median / max of 5) | n/a: not a boot test | target (test022) | |
| This part's boot share | n/a | - | |
| Test run time | 7 checks 210 s, 12 checks 360 s (2026-11-19) | - | |
| Kernel heap per close and reopen | -4.3 KB (Canaan's camera stack) | no leak | the open item |
| Speed / rate against the top | n/a: not a link test | SPEEDS.txt | |
| Current idle / during (min / avg / peak) | n/a: on USB | floor (test031) | |
| Voltage under load (min) | n/a: on USB | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | n/a: a robustness test | - | |
| Per day | n/a | ENERGY.txt | |
| Temperature die / board (start / peak / end) | n/a: not a thermal test | K230 limit | |
| Memory BL616 / K230 (start / min / end), leak | K230 kernel heap 7 621 888 fresh, 1 254 720 open, -4.3 KB a cycle | no leak | |
| Image (sizes) | the K230 image with `reopen` (2026-11-19 09:34 UTC) | minimal image (rule) | |
| Compile flags | as test153 | smallest code (rule) | |
| Features over the minimal image | the token `reopen` (test only, a few lines) | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

n/a: not a boot test.

## Battery energy

n/a: on USB.
