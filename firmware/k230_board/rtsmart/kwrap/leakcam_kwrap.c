/*
 * LEAKCAM kernel wraps (linked with -Wl,--wrap=rt_thread_create,--wrap=rt_thread_startup; install.sh puts this file
 * into app_canmv and the flags into rtconfig.py). Every kernel caller of the two functions in another object file
 * comes here first, the prebuilt MPP libraries included.
 *
 * Why (2026-11-19, tests/test160): Canaan's kernel audio driver (mpp/kernel/lib/libaudio.a, ai_dev_i2s.o,
 * disassembled: `lui a3,0x50` before each rt_thread_create) starts the microphone's two threads with 320 KB stacks
 * each and calls rt_thread_startup on the result without checking it. With the camera pipelines open the 9 MB kernel
 * heap is at 8.27 MB at its peak; after a camera close and reopen no 320 KB block was left, the create returned NULL
 * and `(thread != RT_NULL) assertion failed at rt_thread_startup` took the kernel down.
 *  - the two threads use under 1 % of 320 KB (ps on the board: max used 00 %, sp 0x4c8 / 0x528): 32 KB is ~10 times
 *    their peak and gives the heap 576 KB back; only these two measured threads are changed;
 *  - a NULL thread is refused with a log line (the feature fails, the kernel stays up), for any caller.
 */
#include <rtthread.h>
#include <string.h>

#define MIC_STACK (32 * 1024)   /* measured peak < 3.3 KB (2026-11-19) */

rt_thread_t __real_rt_thread_create(const char *name, void (*entry)(void *parameter), void *parameter,
                                    rt_uint32_t stack_size, rt_uint8_t priority, rt_uint32_t tick);
rt_err_t __real_rt_thread_startup(rt_thread_t thread);

rt_thread_t __wrap_rt_thread_create(const char *name, void (*entry)(void *parameter), void *parameter,
                                    rt_uint32_t stack_size, rt_uint8_t priority, rt_uint32_t tick)
{
    if (name && stack_size > MIC_STACK &&
        (!strcmp(name, "ai_i2s_doraw_thread") || !strcmp(name, "ai_i2s_request_thread")))
        stack_size = MIC_STACK;
    rt_thread_t t = __real_rt_thread_create(name, entry, parameter, stack_size, priority, tick);
    if (!t)
        rt_kprintf("LEAKCAM: thread %s (%u B stack) not created\n", name ? name : "?", (unsigned)stack_size);
    return t;
}

rt_err_t __wrap_rt_thread_startup(rt_thread_t thread)
{
    if (!thread) {
        rt_kprintf("LEAKCAM: rt_thread_startup(NULL) refused (a thread that was not created)\n");
        return -RT_ERROR;
    }
    return __real_rt_thread_startup(thread);
}
