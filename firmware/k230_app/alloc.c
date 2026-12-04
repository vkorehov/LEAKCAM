/* Fail fast on every failed allocation (user 2026-11-19: "always fail fast on any failed allocation", "memory should
 * always crash"; DESIGN.md 5.3.3 product application standard). A memory shortage used to come out somewhere else:
 * the JPEG encoder out of pages and then a camera with "no frame" (tests/test147), the reopened cameras' kernel heap
 * worn down until the encoder found no memory and the checks had no pictures (tests/test160). Every allocation of the
 * program goes through these wraps (-Wl,--wrap=..., rtsmart/Makefile): ours, Canaan's libraries' (libvicap, libisp,
 * libmpi: linked statically, their calls are wrapped too) and libc's own. A failure prints one FATAL line naming the
 * call, the size and the caller (at most 72 characters: the BL616's crash record keeps that many), then the program ends (fatal(): the BL616 keeps the line in its crash record and
 * starts a fresh K230; a leak check under way is asked again once). No caller ever sees NULL or an invalid pool.
 *
 * Not wrapped: kd_mpi_vb_get_block. A block out of a pool already made (its memory taken at kd_mpi_vb_create_pool,
 * which is) is the ISP's flow control, not an allocation: Canaan's ISP (libvicap mpi_isp.o, kd_mpi_vicap_get_vb_buf)
 * asks one per frame and skips the frame when all are in use (the 7.5 fps of 2026-11-12: every other frame found no
 * free raw buffer). Wrapped, it ended every check (2026-11-19 20:47 UTC, tests/test161: "kd_mpi_vb_get_block(pool 3,
 * 7532544)" 3 s into each check, a fresh K230 too).
 *
 * The test token `nomem` (job.c) makes the next allocation of at least ALLOC_TEST_MIN bytes fail once
 * (alloc_fail_next): the whole path, from the wrap to the check's retry, without starving the board (tests/test161).
 */
#include <stdbool.h>
#include <stddef.h>
#include <stdlib.h>

#include "mpi_sys_api.h"
#include "mpi_vb_api.h"

#include "leakcam.h"

#define ALLOC_TEST_MIN (64u * 1024u)    /* the token's victim: a picture's buffer, not a tiny libc one */

volatile bool alloc_fail_next;          /* the test token `nomem`: the next big allocation fails, once */

void *__real_malloc(size_t n);
void *__real_calloc(size_t k, size_t n);
void *__real_realloc(void *p, size_t n);
void *__real_memalign(size_t a, size_t n);
void *__real_aligned_alloc(size_t a, size_t n);
int __real_posix_memalign(void **p, size_t a, size_t n);
void *__real_kd_mpi_sys_mmap(k_u64 phy, k_u32 n);
void *__real_kd_mpi_sys_mmap_cached(k_u64 phy, k_u32 n);
k_s32 __real_kd_mpi_sys_mmz_alloc(k_u64 *phy, void **virt, const k_char *mmb, const k_char *zone, k_u32 n);
k_s32 __real_kd_mpi_sys_mmz_alloc_cached(k_u64 *phy, void **virt, const k_char *mmb, const k_char *zone, k_u32 n);
k_s32 __real_kd_mpi_vb_create_pool(k_vb_pool_config *cfg);

static bool test_fail(size_t n)
{
    if (!alloc_fail_next || n < ALLOC_TEST_MIN)
        return false;
    alloc_fail_next = false;
    return true;
}

#define CALLER __builtin_return_address(0)

void *__wrap_malloc(size_t n)
{
    void *p = test_fail(n) ? NULL : __real_malloc(n);
    if (!p && n)
        fatal("out of memory: malloc(%zu) from %p", n, CALLER);
    return p;
}

void *__wrap_calloc(size_t k, size_t n)
{
    void *p = test_fail(k * n) ? NULL : __real_calloc(k, n);
    if (!p && k && n)
        fatal("out of memory: calloc(%zu, %zu) from %p", k, n, CALLER);
    return p;
}

void *__wrap_realloc(void *old, size_t n)
{
    void *p = test_fail(n) ? NULL : __real_realloc(old, n);
    if (!p && n)                        /* realloc(p, 0) may return NULL: not a failure */
        fatal("out of memory: realloc(%p, %zu) from %p", old, n, CALLER);
    return p;
}

void *__wrap_memalign(size_t a, size_t n)
{
    void *p = __real_memalign(a, n);
    if (!p && n)
        fatal("out of memory: memalign(%zu, %zu) from %p", a, n, CALLER);
    return p;
}

void *__wrap_aligned_alloc(size_t a, size_t n)
{
    void *p = __real_aligned_alloc(a, n);
    if (!p && n)
        fatal("out of memory: aligned_alloc(%zu, %zu) from %p", a, n, CALLER);
    return p;
}

int __wrap_posix_memalign(void **p, size_t a, size_t n)
{
    int rc = __real_posix_memalign(p, a, n);
    if (rc && n)
        fatal("out of memory: posix_memalign(%zu, %zu) = %d from %p", a, n, rc, CALLER);
    return rc;
}

void *__wrap_kd_mpi_sys_mmap(k_u64 phy, k_u32 n)
{
    void *p = __real_kd_mpi_sys_mmap(phy, n);
    if (!p && n)
        fatal("out of memory: kd_mpi_sys_mmap(%u) from %p", n, CALLER);
    return p;
}

void *__wrap_kd_mpi_sys_mmap_cached(k_u64 phy, k_u32 n)
{
    void *p = __real_kd_mpi_sys_mmap_cached(phy, n);
    if (!p && n)
        fatal("out of memory: kd_mpi_sys_mmap_cached(%u) from %p", n, CALLER);
    return p;
}

k_s32 __wrap_kd_mpi_sys_mmz_alloc(k_u64 *phy, void **virt, const k_char *mmb, const k_char *zone, k_u32 n)
{
    k_s32 rc = __real_kd_mpi_sys_mmz_alloc(phy, virt, mmb, zone, n);
    if (rc)
        fatal("out of memory: kd_mpi_sys_mmz_alloc(%u) = 0x%x from %p", n, (unsigned)rc, CALLER);
    return rc;
}

k_s32 __wrap_kd_mpi_sys_mmz_alloc_cached(k_u64 *phy, void **virt, const k_char *mmb, const k_char *zone, k_u32 n)
{
    k_s32 rc = __real_kd_mpi_sys_mmz_alloc_cached(phy, virt, mmb, zone, n);
    if (rc)
        fatal("out of memory: kd_mpi_sys_mmz_alloc_cached(%u) = 0x%x from %p", n, (unsigned)rc, CALLER);
    return rc;
}

k_s32 __wrap_kd_mpi_vb_create_pool(k_vb_pool_config *cfg)
{
    k_s32 id = __real_kd_mpi_vb_create_pool(cfg);
    if ((k_u32)id == VB_INVALID_POOLID)
        fatal("out of memory: kd_mpi_vb_create_pool(%llu x %u) from %p", (unsigned long long)cfg->blk_size,
              cfg->blk_cnt, CALLER);
    return id;
}
