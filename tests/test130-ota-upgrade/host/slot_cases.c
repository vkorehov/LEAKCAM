/*
 * The slot writer (firmware/k230_board/rtsmart/drivers/ota_nand/ota_nand.c) on a NAND in memory: every part it
 * writes, the SPL's at the chip's block 0 among them. Written after the bench board lost its first SPL copy over
 * the air (2026-12-21, HISTORY.md): "no block" was 0, so the part that starts at block 0 was erased and then refused.
 *   run.py builds and runs it; a line per case, "ok" or "FAIL", the count at the end.
 */
#include "rtdevice.h"

#define PAGE 2048u
#define PPB 64u
#define BLOCK (PAGE * PPB)
#define BLOCKS 832u                     /* the chip's first 104 MiB: every part of spinand_parts.h */

static rt_uint8_t *nand;                /* BLOCKS blocks, erased = 0xff */
static rt_uint8_t bad[BLOCKS];
static unsigned erases[BLOCKS], fail_write_at = ~0u;   /* a page whose program fails */

static struct rt_mtd_nand_device parts[5];
static const struct { const char *name; rt_uint32_t start, size; } layout[5] = {
    { "spl_a", 0, 512 * 1024 },          { "ota_meta", 1 << 20, 256 * 1024 },   { "rtt_a", 5 << 20, 20 << 20 },
    { "rtt_b", 25 << 20, 20 << 20 },     { "rtt_v", 56 << 20, 12 << 20 },
};

rt_device_t rt_device_find(const char *name)
{
    for (unsigned i = 0; i < 5; i++)
        if (!strcmp(name, layout[i].name))
            return &parts[i].parent;
    return RT_NULL;
}

rt_err_t rt_device_register(rt_device_t dev, const char *name, int flags)
{
    (void)dev, (void)name, (void)flags;
    return RT_EOK;
}

/* as the kernel's (spinand_port.c): a block past the part's end is refused */
rt_err_t rt_mtd_nand_check_block(struct rt_mtd_nand_device *d, rt_uint32_t block)
{
    return block > d->block_end || block >= BLOCKS ? -1 : bad[block];
}

rt_err_t rt_mtd_nand_erase_block(struct rt_mtd_nand_device *d, rt_uint32_t block)
{
    if (block > d->block_end || block < d->block_start)
        return -1;
    memset(nand + (size_t)block * BLOCK, 0xff, BLOCK);
    erases[block]++;
    return RT_EOK;
}

rt_err_t rt_mtd_nand_mark_badblock(struct rt_mtd_nand_device *d, rt_uint32_t block)
{
    (void)d;
    bad[block] = 1;
    return RT_EOK;
}

rt_err_t rt_mtd_nand_read(struct rt_mtd_nand_device *d, rt_uint32_t page, rt_uint8_t *data, rt_uint32_t len,
                          rt_uint8_t *spare, rt_uint32_t spare_len)
{
    (void)spare, (void)spare_len;
    if (page / PPB > d->block_end || page / PPB < d->block_start)
        return -1;
    memcpy(data, nand + (size_t)page * PAGE, len);
    return RT_EOK;
}

rt_err_t rt_mtd_nand_write(struct rt_mtd_nand_device *d, rt_uint32_t page, const rt_uint8_t *data, rt_uint32_t len,
                           const rt_uint8_t *spare, rt_uint32_t spare_len)
{
    (void)spare, (void)spare_len;
    if (page / PPB > d->block_end || page / PPB < d->block_start || page == fail_write_at)
        return -1;
    for (rt_uint32_t i = 0; i < len; i++)
        nand[(size_t)page * PAGE + i] &= data[i];   /* a NAND only clears bits: a page not erased shows */
    return RT_EOK;
}

#include "ota_nand.c"

static int fails;

static void check(const char *what, int ok)
{
    printf("%s  %s\n", ok ? "ok  " : "FAIL", what);
    fails += !ok;
}

/* a K230 image of n payload bytes (its header: magic, length, the payload's SHA-256), seeded */
static rt_uint8_t *image(rt_uint32_t n, unsigned seed, rt_uint32_t *total)
{
    rt_uint8_t *m = calloc(1, HDR_LEN + n);
    struct ota_sha256 h;
    memcpy(m, "K230", 4);
    memcpy(m + 4, &n, 4);
    for (rt_uint32_t i = 0; i < n; i++)
        m[HDR_LEN + i] = (rt_uint8_t)(i * 31 + seed + (i >> 9));
    ota_sha256_init(&h);
    ota_sha256_update(&h, m + HDR_LEN, n);
    ota_sha256_final(&h, m + 12);
    *total = HDR_LEN + n;
    return m;
}

/* what the SPL or the ROM reads: the part's bytes from its first block, bad blocks skipped */
static int holds(unsigned part, const rt_uint8_t *m, rt_uint32_t n)
{
    rt_uint32_t b = parts[part].block_start;
    for (rt_uint32_t done = 0; done < n; b++) {
        if (bad[b])
            continue;
        rt_uint32_t k = n - done < BLOCK ? n - done : BLOCK;
        if (b > parts[part].block_end || memcmp(nand + (size_t)b * BLOCK, m + done, k))
            return 0;
        done += k;
    }
    return 1;
}

static long put(const rt_uint8_t *m, rt_uint32_t n)
{
    rt_uint32_t done = 0;
    while (done < n) {                  /* in odd pieces, as a download comes */
        rt_uint32_t k = n - done < 1460 ? n - done : 1460;
        if (ota_write(&ota, 0, m + done, k) != k)
            return -1;
        done += k;
    }
    return 0;
}

int main(void)
{
    rt_uint32_t n, n2, v;
    rt_uint8_t sum[32];
    nand = malloc((size_t)BLOCKS * BLOCK);
    memset(nand, 0xff, (size_t)BLOCKS * BLOCK);
    for (unsigned i = 0; i < 5; i++) {
        parts[i].page_size = PAGE;
        parts[i].pages_per_block = PPB;
        parts[i].block_start = layout[i].start / BLOCK;
        parts[i].block_end = (layout[i].start + layout[i].size - 1) / BLOCK;
        parts[i].block_total = (rt_uint16_t)(layout[i].size / BLOCK);
    }
    check("the writer starts", ota_nand_init() == RT_EOK);

    /* --- the A/B slots --- */
    rt_uint8_t *rtt = image(3 * BLOCK + 777, 1, &n);
    struct ota_begin b;
    check("no record: slot A boots, an update goes to B", ota_control(&ota, OTA_IOC_BEGIN, &b) == RT_EOK &&
          b.slot == 'B' && b.boots == 'A' && b.version == 1);
    v = b.version;
    check("a cut image gets no record", put(rtt, n - 5) == 0 && ota_control(&ota, OTA_IOC_COMMIT, &v) != RT_EOK &&
          booting(&v) == 'A' && v == 0);
    bad[parts[3].block_start + 1] = 1;
    check("the whole one over a bad block: checked, its record written", ota_control(&ota, OTA_IOC_BEGIN, &b) == RT_EOK &&
          b.slot == 'B' && put(rtt, n) == 0 && (v = b.version, ota_control(&ota, OTA_IOC_COMMIT, &v)) == RT_EOK &&
          holds(3, rtt, n) && booting(&v) == 'B' && v == 1);
    check("no write while that update waits for its power-up", ota_control(&ota, OTA_IOC_BEGIN, &b) != RT_EOK &&
          erases[parts[2].block_start] == 0);

    /* --- the video image's slot --- */
    rt_uint8_t *vid = image(2 * BLOCK + 99, 2, &n);
    check("an empty video slot has no sum", ota_control(&ota, OTA_IOC_VIDEO_SUM, sum) != RT_EOK);
    check("the video image written and checked", ota_control(&ota, OTA_IOC_VIDEO_BEGIN, RT_NULL) == RT_EOK &&
          put(vid, n) == 0 && ota_control(&ota, OTA_IOC_VIDEO_COMMIT, RT_NULL) == RT_EOK && holds(4, vid, n));
    check("its sum is its header's", ota_control(&ota, OTA_IOC_VIDEO_SUM, sum) == RT_EOK && !memcmp(sum, vid + 12, 32));
    vid[HDR_LEN + 5] ^= 1;
    check("a damaged one fails its check and leaves no image", ota_control(&ota, OTA_IOC_VIDEO_BEGIN, RT_NULL) == RT_EOK &&
          put(vid, n) == 0 && ota_control(&ota, OTA_IOC_VIDEO_COMMIT, RT_NULL) != RT_EOK &&
          ota_control(&ota, OTA_IOC_VIDEO_SUM, sum) != RT_EOK);

    /* --- the SPL, at the chip's block 0 --- */
    rt_uint8_t *spl = image(256231 - HDR_LEN, 3, &n), *spl2 = image(250000, 4, &n2);
    check("an empty SPL part has no sum", ota_control(&ota, OTA_IOC_SPL_SUM, sum) != RT_EOK);
    memcpy(nand, spl, n);               /* as the factory's flash left it */
    memcpy(nand + 512 * 1024, spl, n);  /* and the second copy */
    check("the SPL on the chip is read from block 0: its sum", ota_control(&ota, OTA_IOC_SPL_SUM, sum) == RT_EOK &&
          !memcmp(sum, spl + 12, 32) && erases[0] == 0);
    check("a new SPL written into blocks 0 and 1 and checked", ota_control(&ota, OTA_IOC_SPL_BEGIN, RT_NULL) == RT_EOK &&
          put(spl2, n2) == 0 && ota_control(&ota, OTA_IOC_SPL_COMMIT, RT_NULL) == RT_EOK && holds(0, spl2, n2) &&
          erases[0] == 1 && erases[1] == 1);
    check("its sum is the new one's", ota_control(&ota, OTA_IOC_SPL_SUM, sum) == RT_EOK && !memcmp(sum, spl2 + 12, 32));
    check("the second copy at 512K is as it was", !memcmp(nand + 512 * 1024, spl, n) && erases[4] == 0);
    bad[1] = 1;
    check("a bad block in the SPL's part: refused, nothing erased", ota_control(&ota, OTA_IOC_SPL_BEGIN, RT_NULL) != RT_EOK &&
          erases[0] == 1 && !memcmp(nand, spl2, BLOCK));
    bad[1] = 0;
    fail_write_at = 70;
    check("a page that does not program: the commit fails", ota_control(&ota, OTA_IOC_SPL_BEGIN, RT_NULL) == RT_EOK &&
          put(spl, n) != 0 && ota_control(&ota, OTA_IOC_SPL_COMMIT, RT_NULL) != RT_EOK);
    fail_write_at = ~0u;
    check("written again at once: whole", ota_control(&ota, OTA_IOC_SPL_BEGIN, RT_NULL) == RT_EOK &&
          put(spl, n) == 0 && ota_control(&ota, OTA_IOC_SPL_COMMIT, RT_NULL) == RT_EOK && holds(0, spl, n));
    check("the slot and its record survived it all", booting(&v) == 'B' && v == 1 && holds(3, rtt, 3 * BLOCK + 777 + HDR_LEN));

    printf("%d FAILED\n", fails);
    return fails != 0;
}
