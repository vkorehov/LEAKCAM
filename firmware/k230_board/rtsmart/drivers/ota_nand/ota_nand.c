/*
 * /dev/otaslot: the K230 image's A/B update on SPI NAND (DESIGN.md 5.3.7, tests/test130); the interface in ota_nand.h.
 *
 * The SPL (U-Boot board/kendryte/common/k230_boot.c, + the LEAKCAM NAND patch in install.sh) boots the slot whose
 * ota_meta record is valid with the higher version (A on a tie or with none), checks the slot image's SHA-256 (its
 * K230 firmware header) and boots the other slot when it fails. It loads a slot page by page and skips a bad block
 * whole: this writer fills the slot the same way. The record goes last: until it is written, the old slot boots.
 *
 * The video image (DESIGN.md 5.3.14) has one slot of its own, rtt_v, and no record: the SPL loads it only when the
 * BL616 asks for it at the K230's start and boots the normal slot when its SHA-256 check fails. It is written from
 * the normal image, which never runs from it; whether it is whole is always found by reading it (video_sum), so a
 * write cut by the power is found and repeated at the next look.
 *
 * The NAND partitions rtt_a, rtt_b, rtt_v and ota_meta come from spinand_parts.h (raw MTD devices, never mounted);
 * pages and blocks are numbered across the chip.
 */
#include <rtthread.h>
#include <rtdevice.h>
#include <string.h>

#include <dfs_posix.h>

#ifdef RT_USING_USERSPACE
#include <lwp_user_mm.h>
#endif

#include "ota_nand.h"
#include "ota_sha256.h"

#define REC_LEN 512                     /* struct ota_slot_meta of the SPL */
#define HDR_LEN 0x210                   /* the K230 firmware header (firmware_head_s): magic, length, crypto, verify */

static struct rt_device ota;
static struct rt_mtd_nand_device *slot_dev, *meta_dev;
static char slot;                       /* the slot being written ('A', 'B', 'V' the video image's), 0 = none begun */
static rt_uint8_t *page_buf;            /* one page: the write's partial page, the read's current page */
static rt_uint8_t *meta_buf;            /* one page for the records (never the write's page) */
static rt_uint32_t page_fill;           /* bytes in page_buf waiting to be written */
static rt_uint32_t wr_block, wr_page;   /* the next page to write: its block (chip-wide) and page in the block */
static rt_uint32_t rd_block, rd_page, rd_off;   /* the read-back position; rd_off = bytes used of page_buf */
static rt_bool_t rd_loaded;
static rt_uint8_t wr_hdr[44];           /* the written image's first bytes: magic, length, the SHA-256 the SPL checks */
static char boot_slot;                  /* the slot the records named at this kernel's start: the running image */
static rt_uint32_t wr_total;            /* bytes written since the begin */

static rt_uint32_t crc32_ieee(const rt_uint8_t *p, rt_uint32_t n)
{
    rt_uint32_t c = 0xffffffffu;
    while (n--) {
        c ^= *p++;
        for (int k = 0; k < 8; k++)
            c = (c >> 1) ^ (0xedb88320u & (0u - (c & 1)));
    }
    return ~c;
}

static struct rt_mtd_nand_device *mtd(const char *name)
{
    return (struct rt_mtd_nand_device *)rt_device_find(name);
}

/* slot 'A' or 'B''s record: its version if valid (magic + CRC as the SPL checks them) */
static rt_bool_t record(char s, rt_uint32_t *version)
{
    rt_uint8_t *r = meta_buf;
    rt_uint32_t block = meta_dev->block_start + (s == 'B' ? meta_dev->block_total / 2 : 0);
    if (rt_mtd_nand_check_block(meta_dev, block) != 0 ||
        rt_mtd_nand_read(meta_dev, block * meta_dev->pages_per_block, r, meta_dev->page_size, RT_NULL, 0) != RT_EOK)
        return RT_FALSE;
    rt_uint32_t magic, crc, zero = 0;
    memcpy(&magic, r, 4);
    memcpy(version, r + 4, 4);
    memcpy(&crc, r + 8, 4);
    memcpy(r + 8, &zero, 4);
    return magic == OTA_META_MAGIC && crc32_ieee(r, REC_LEN) == crc;
}

/* the SPL's choice (k230_select_boot_slot) */
static char booting(rt_uint32_t *version)
{
    rt_uint32_t va = 0, vb = 0;
    rt_bool_t a = record('A', &va), b = record('B', &vb);
    char s = (b && (!a || vb > va)) ? 'B' : 'A';
    *version = s == 'B' ? vb : (a ? va : 0);
    return s;
}

/* no block. Never 0: the SPL's part starts at the chip's block 0, and with 0 for "none" its begin erased that block
 * and then refused the write, leaving the board's first SPL copy half erased (2026-12-21, the bench board, over the
 * air; tests/test130 HISTORY) */
#define NO_BLOCK 0xffffffffu

/* the next good block of the slot from block (erased when erase), or NO_BLOCK past its end */
static rt_uint32_t good_block(rt_uint32_t block, rt_bool_t erase)
{
    if (block == NO_BLOCK)
        return NO_BLOCK;
    for (; block <= slot_dev->block_end; block++) {
        if (rt_mtd_nand_check_block(slot_dev, block) != 0)
            continue;                   /* bad: the SPL skips it too */
        if (!erase || rt_mtd_nand_erase_block(slot_dev, block) == RT_EOK)
            return block;
        rt_kprintf("ota: erase of block %u failed: marked bad\n", block);
        rt_mtd_nand_mark_badblock(slot_dev, block);
    }
    return NO_BLOCK;
}

static rt_err_t write_page(void)
{
    if (wr_page == slot_dev->pages_per_block) {
        wr_block = wr_block == NO_BLOCK ? NO_BLOCK : good_block(wr_block + 1, RT_TRUE);
        wr_page = 0;
        if (wr_block == NO_BLOCK)
            return -RT_EFULL;           /* the image does not fit the slot's good blocks */
    }
    memset(page_buf + page_fill, 0xff, slot_dev->page_size - page_fill);
    rt_err_t r = rt_mtd_nand_write(slot_dev, wr_block * slot_dev->pages_per_block + wr_page, page_buf,
                                   slot_dev->page_size, RT_NULL, 0);
    wr_page++;
    page_fill = 0;
    return r;
}

static rt_size_t ota_write(rt_device_t dev, rt_off_t pos, const void *buf, rt_size_t size)
{
    (void)dev;
    (void)pos;                          /* appended: the image is written in order */
    if (!slot) {
        rt_set_errno(-RT_ERROR);
        return 0;
    }
    const rt_uint8_t *p = buf;
    rt_size_t done = 0;
    while (done < size) {
        rt_uint32_t n = slot_dev->page_size - page_fill;
        if (n > size - done)
            n = size - done;
        memcpy(page_buf + page_fill, p + done, n);
        for (rt_uint32_t i = 0; i < n && wr_total + i < sizeof(wr_hdr); i++)
            wr_hdr[wr_total + i] = p[done + i];
        wr_total += n;
        page_fill += n;
        done += n;
        if (page_fill == slot_dev->page_size && write_page() != RT_EOK) {
            rt_kprintf("ota: write failed at block %u page %u\n", wr_block, wr_page);
            rt_set_errno(-RT_EIO);
            return 0;
        }
    }
    return done;
}

static rt_size_t ota_read(rt_device_t dev, rt_off_t pos, void *buf, rt_size_t size)
{
    (void)dev;
    (void)pos;                          /* from the slot's start after the flush, in order */
    if (!slot)
        return 0;
    rt_uint8_t *p = buf;
    rt_size_t done = 0;
    while (done < size) {
        if (!rd_loaded || rd_off == slot_dev->page_size) {
            if (rd_loaded && ++rd_page == slot_dev->pages_per_block) {
                rd_block = rd_block == NO_BLOCK ? NO_BLOCK : good_block(rd_block + 1, RT_FALSE);
                rd_page = 0;
            }
            if (rd_block == NO_BLOCK || rt_mtd_nand_read(slot_dev, rd_block * slot_dev->pages_per_block + rd_page, page_buf,
                                              slot_dev->page_size, RT_NULL, 0) != RT_EOK)
                break;
            rd_loaded = RT_TRUE;
            rd_off = 0;
        }
        rt_uint32_t n = slot_dev->page_size - rd_off;
        if (n > size - done)
            n = size - done;
        memcpy(p + done, page_buf + rd_off, n);
        rd_off += n;
        done += n;
    }
    return done;
}

static rt_err_t flush(void);

/* the written slot against its own K230 header: the length it names, and its payload read back with the SHA-256 the
 * SPL will check. Every commit goes through it: no caller can make a slot boot that the SPL would refuse */
static rt_err_t verify(void)
{
    static rt_uint8_t buf[4096];
    rt_uint8_t sum[32];
    struct ota_sha256 s;
    rt_uint32_t len = 0;
    memcpy(&len, wr_hdr + 4, 4);
    if (wr_total < sizeof(wr_hdr) || memcmp(wr_hdr, "K230", 4) != 0 || wr_total != HDR_LEN + len) {
        rt_kprintf("ota: %u B written, not a K230 slot image of its header's length (%u)\n", wr_total, HDR_LEN + len);
        return -RT_ERROR;
    }
    if (flush() != RT_EOK)
        return -RT_EIO;
    ota_sha256_init(&s);
    for (rt_uint32_t done = 0; done < wr_total;) {   /* the header first (skipped by the sum), then the payload */
        rt_uint32_t n = wr_total - done < sizeof(buf) ? wr_total - done : sizeof(buf);
        if (ota_read(&ota, 0, buf, n) != n)
            return -RT_EIO;
        rt_uint32_t from = done < HDR_LEN ? (HDR_LEN - done < n ? HDR_LEN - done : n) : 0;
        ota_sha256_update(&s, buf + from, n - from);
        done += n;
    }
    ota_sha256_final(&s, sum);
    if (memcmp(sum, wr_hdr + 12, 32) != 0) {
        rt_kprintf("ota: slot %c read back does not match its header's SHA-256\n", slot);
        return -RT_ERROR;
    }
    return RT_EOK;
}

/* the SHA-256 in slot c's K230 header */
static rt_err_t header_sum(char c, rt_uint8_t sum[32])
{
    struct rt_mtd_nand_device *d = mtd(c == 'A' ? "rtt_a" : "rtt_b");
    if (!d)
        return -RT_EIO;
    for (rt_uint32_t block = d->block_start; block <= d->block_end; block++) {
        if (rt_mtd_nand_check_block(d, block) != 0)
            continue;                   /* bad: the SPL skips it too */
        if (rt_mtd_nand_read(d, block * d->pages_per_block, meta_buf, d->page_size, RT_NULL, 0) != RT_EOK ||
            memcmp(meta_buf, "K230", 4) != 0)
            return -RT_EIO;
        memcpy(sum, meta_buf + 12, 32);
        return RT_EOK;
    }
    return -RT_EIO;
}

/* the image that runs (the slot the records named when this kernel started) and the one the next power-up boots */
static rt_err_t running(struct ota_running *r)
{
    rt_uint32_t v;
    r->slot = boot_slot;
    r->boots = booting(&v);
    if (header_sum(r->slot, r->sum) != RT_EOK)
        return -RT_EIO;
    if (r->boots == r->slot)
        memcpy(r->next, r->sum, sizeof(r->next));
    else if (header_sum(r->boots, r->next) != RT_EOK)
        return -RT_EIO;
    return RT_EOK;
}

static rt_err_t commit(rt_uint32_t version)
{
    rt_uint32_t block = meta_dev->block_start + (slot == 'B' ? meta_dev->block_total / 2 : 0);
    rt_uint32_t magic = OTA_META_MAGIC, crc, zero = 0;
    rt_uint8_t *r = meta_buf;
    memset(r, 0, REC_LEN);
    memset(r + REC_LEN, 0xff, meta_dev->page_size - REC_LEN);
    memcpy(r, &magic, 4);
    memcpy(r + 4, &version, 4);
    memcpy(r + 8, &zero, 4);
    crc = crc32_ieee(r, REC_LEN);
    memcpy(r + 8, &crc, 4);
    if (rt_mtd_nand_check_block(meta_dev, block) != 0 || rt_mtd_nand_erase_block(meta_dev, block) != RT_EOK ||
        rt_mtd_nand_write(meta_dev, block * meta_dev->pages_per_block, r, meta_dev->page_size, RT_NULL, 0) !=
            RT_EOK)
        return -RT_EIO;
    rt_uint32_t back;
    return record(slot, &back) && back == version ? RT_EOK : -RT_EIO;
}

/* slot c on d from its start: the write position (its first good block erased when erase) and the read-back's */
static rt_err_t slot_open(struct rt_mtd_nand_device *d, char c, rt_bool_t erase)
{
    slot_dev = d;
    wr_block = d ? good_block(d->block_start, erase) : NO_BLOCK;
    if (wr_block == NO_BLOCK)
        return -RT_EIO;
    slot = c;
    wr_page = page_fill = wr_total = 0;
    rd_block = good_block(d->block_start, RT_FALSE);
    rd_page = rd_off = 0;
    rd_loaded = RT_FALSE;
    return RT_EOK;
}

/* the inactive slot, positions at its start; b: the slot, the one that boots, the version to commit */
static rt_err_t begin(struct ota_begin *b)
{
    rt_uint32_t v;
    b->boots = booting(&v);
    b->slot = b->boots == 'A' ? 'B' : 'A';
    if (b->slot == boot_slot) {         /* an update written and not booted yet: its slot boots first */
        rt_kprintf("ota: slot %c runs and slot %c boots next: no write before that power-up\n", boot_slot, b->boots);
        return -RT_EBUSY;
    }
    b->version = v + 1;
    if (slot_open(mtd(b->slot == 'A' ? "rtt_a" : "rtt_b"), b->slot, RT_TRUE) != RT_EOK)
        return -RT_EIO;
    rt_kprintf("ota: writing slot %c (slot %c boots, version %u -> %u)\n", b->slot, b->boots, v, b->version);
    return RT_EOK;
}

static rt_err_t flush(void)
{
    return slot && (page_fill == 0 || write_page() == RT_EOK) ? RT_EOK : -RT_EIO;
}

/* a part with one image of its own (the video image's slot rtt_v, 'V'; the SPL spl_a, 'S') as it is now: read whole
 * against its own K230 header (the length, the SHA-256 its loader checks); its SHA-256 when it is whole. Read, not
 * remembered: a write the power cut leaves a header and half an image */
static rt_err_t part_sum(const char *name, char c, rt_uint8_t sum[32])
{
    struct rt_mtd_nand_device *d = mtd(name);
    rt_err_t r = -RT_EIO;
    rt_uint32_t len = 0;
    if (slot)
        return -RT_EBUSY;               /* a slot is being written */
    if (slot_open(d, c, RT_FALSE) != RT_EOK)
        return -RT_EIO;
    if (ota_read(&ota, 0, wr_hdr, sizeof(wr_hdr)) == sizeof(wr_hdr) && memcmp(wr_hdr, "K230", 4) == 0) {
        memcpy(&len, wr_hdr + 4, 4);
        if (len <= d->block_total * d->pages_per_block * d->page_size - HDR_LEN && slot_open(d, c, RT_FALSE) == RT_EOK) {
            wr_total = HDR_LEN + len;
            r = verify();
        }
    }
    if (r == RT_EOK)
        memcpy(sum, wr_hdr + 12, 32);
    slot = 0;
    return r;
}

/* the video image written: checked as every slot (verify); one that fails loses its first block, so the SPL finds no
 * image there (the normal one boots for a video, which then fails and says so) and the next look writes it again */
static rt_err_t video_commit(void)
{
    rt_err_t r = slot == 'V' ? verify() : -RT_ERROR;
    if (slot == 'V' && r != RT_EOK && good_block(slot_dev->block_start, RT_TRUE) == NO_BLOCK)
        rt_kprintf("ota: the video slot's first block not erased\n");
    rt_kprintf("ota: the video image %s\n", r == RT_EOK ? "written and checked" : "NOT written");
    slot = 0;
    return r;
}

/* The SPL over the air (DESIGN.md 5.3.14 "The SPL over the air", 2026-12-21: the bench board has no cable). The ROM
 * reads it from the chip's start and skips no bad block, so it is written only when every block of its part is
 * good; from the begin (its first block erased) to a commit that passes, the board has no SPL the ROM can boot from
 * this copy: the writer (the program) writes it again at once when the check fails. The second copy at 512K is
 * never touched. */
static rt_err_t spl_begin(void)
{
    struct rt_mtd_nand_device *d = mtd("spl_a");
    if (slot)
        return -RT_EBUSY;
    if (!d)
        return -RT_EIO;
    for (rt_uint32_t b = d->block_start; b < d->block_start + d->block_total; b++)
        if (rt_mtd_nand_check_block(d, b) != 0) {
            rt_kprintf("ota: SPL block %u is bad: not written\n", b);
            return -RT_EIO;
        }
    if (slot_open(d, 'S', RT_TRUE) != RT_EOK)
        return -RT_EIO;
    rt_kprintf("ota: writing the SPL\n");
    return RT_EOK;
}

static rt_err_t spl_commit(void)
{
    rt_err_t r = slot == 'S' ? verify() : -RT_ERROR;
    rt_kprintf("ota: the SPL %s\n", r == RT_EOK ? "written and checked" : "NOT WRITTEN: no power cycle before it is");
    slot = 0;
    return r;
}

/* a part's sum to the caller */
static rt_err_t sum_out(const char *name, char c, void *args)
{
    rt_uint8_t sum[32];
    if (part_sum(name, c, sum) != RT_EOK)
        return -RT_EIO;
#ifdef RT_USING_USERSPACE
    return lwp_put_to_user(args, sum, sizeof(sum)) == sizeof(sum) ? RT_EOK : -RT_EINVAL;
#else
    memcpy(args, sum, sizeof(sum));
    return RT_EOK;
#endif
}

static rt_err_t ota_control(rt_device_t dev, int cmd, void *args)
{
    (void)dev;
    switch (cmd) {
    case OTA_IOC_BEGIN: {
        struct ota_begin b;
        if (begin(&b) != RT_EOK)
            return -RT_EIO;
#ifdef RT_USING_USERSPACE
        return lwp_put_to_user(args, &b, sizeof(b)) == sizeof(b) ? RT_EOK : -RT_EINVAL;
#else
        memcpy(args, &b, sizeof(b));
        return RT_EOK;
#endif
    }
    case OTA_IOC_FLUSH:
        return flush();
    case OTA_IOC_COMMIT: {
        rt_uint32_t v;
#ifdef RT_USING_USERSPACE
        if (lwp_get_from_user(&v, args, sizeof(v)) != sizeof(v))
            return -RT_EINVAL;
#else
        memcpy(&v, args, sizeof(v));
#endif
        if (slot != 'A' && slot != 'B')
            return -RT_ERROR;
        rt_err_t r = verify();
        if (r == RT_EOK)
            r = commit(v);
        rt_kprintf("ota: slot %c record version %u %s\n", slot, v, r == RT_EOK ? "written" : "NOT written");
        slot = 0;
        return r;
    }
    case OTA_IOC_RUNNING: {
        struct ota_running r;
        if (running(&r) != RT_EOK)
            return -RT_EIO;
#ifdef RT_USING_USERSPACE
        return lwp_put_to_user(args, &r, sizeof(r)) == sizeof(r) ? RT_EOK : -RT_EINVAL;
#else
        memcpy(args, &r, sizeof(r));
        return RT_EOK;
#endif
    }
    case OTA_IOC_VIDEO_BEGIN:
        if (slot)
            return -RT_EBUSY;
        if (slot_open(mtd("rtt_v"), 'V', RT_TRUE) != RT_EOK)
            return -RT_EIO;
        rt_kprintf("ota: writing the video image's slot\n");
        return RT_EOK;
    case OTA_IOC_VIDEO_COMMIT:
        return video_commit();
    case OTA_IOC_VIDEO_SUM:
        return sum_out("rtt_v", 'V', args);
    case OTA_IOC_SPL_SUM:
        return sum_out("spl_a", 'S', args);
    case OTA_IOC_SPL_BEGIN:
        return spl_begin();
    case OTA_IOC_SPL_COMMIT:
        return spl_commit();
    case OTA_IOC_RECORDS: {
        struct ota_records r;
        r.valid_a = record('A', &r.version_a);
        r.valid_b = record('B', &r.version_b);
#ifdef RT_USING_USERSPACE
        return lwp_put_to_user(args, &r, sizeof(r)) == sizeof(r) ? RT_EOK : -RT_EINVAL;
#else
        memcpy(args, &r, sizeof(r));
        return RT_EOK;
#endif
    }
    }
    return -RT_ENOSYS;
}

#ifdef RT_USING_DEVICE_OPS
static const struct rt_device_ops ota_ops = { RT_NULL, RT_NULL, RT_NULL, ota_read, ota_write, ota_control };
#endif

static int ota_nand_init(void)
{
    meta_dev = mtd("ota_meta");
    struct rt_mtd_nand_device *a = mtd("rtt_a");
    if (!meta_dev || !a) {
        rt_kprintf("ota: no rtt_a / ota_meta MTD partition (spinand_parts.h): no /dev/otaslot\n");
        return -RT_ERROR;
    }
    page_buf = rt_malloc(a->page_size);
    meta_buf = rt_malloc(meta_dev->page_size);
    if (!page_buf || !meta_buf)
        return -RT_ENOMEM;
    rt_uint32_t v;
    boot_slot = booting(&v);
    ota.type = RT_Device_Class_Char;
#ifdef RT_USING_DEVICE_OPS
    ota.ops = &ota_ops;
#else
    ota.read = ota_read;
    ota.write = ota_write;
    ota.control = ota_control;
#endif
    /* not "ota": Canaan's own components/ota registers that name, and a program opening /dev/ota got ITS device
     * ("ota: NOR boot mode not implemented yet", the first run of this writer, 2026-12-20 tests/test130) */
    rt_err_t r = rt_device_register(&ota, "otaslot", RT_DEVICE_FLAG_RDWR);
    if (r != RT_EOK)
        rt_kprintf("ota: /dev/otaslot not registered (%d)\n", (int)r);
    return r;
}
INIT_APP_EXPORT(ota_nand_init);         /* after the SPI NAND (its partitions are registered at device init) */

/* msh: both slot records as the SPL reads them, and the slot it boots */
static int ota_records(void)
{
    rt_uint32_t va = 0, vb = 0, v;
    if (!meta_dev || !meta_buf) {
        rt_kprintf("ota_records: no /dev/otaslot\n");
        return -1;
    }
    rt_bool_t a = record('A', &va), b = record('B', &vb);
    rt_kprintf("ota_records: A %s %u, B %s %u: slot %c boots\n", a ? "valid" : "none", va, b ? "valid" : "none", vb,
               booting(&v));
    return 0;
}
MSH_CMD_EXPORT(ota_records, the A/B slot records and the slot that boots);

/* msh: a slot image from a file into the inactive slot, as an update does (tests/test130): written, read back, its
 * SHA-256 against the one in its own K230 header (what the SPL checks), then the record. No network needed. */
static int ota_file(int argc, char **argv)
{
    static rt_uint8_t buf[4096];
    rt_uint8_t hdr[4];
    struct ota_begin b;
    rt_uint32_t total = 0;
    if (argc != 2) {
        rt_kprintf("usage: ota_file <slot image, e.g. /sdcard/opensbi_rtt_system.bin>\n");
        return -1;
    }
    int fd = open(argv[1], O_RDONLY);
    if (fd < 0 || read(fd, hdr, sizeof(hdr)) != sizeof(hdr) || memcmp(hdr, "K230", 4) != 0) {
        rt_kprintf("ota_file: %s: not a K230 slot image\n", argv[1]);
        if (fd >= 0)
            close(fd);
        return -1;
    }
    lseek(fd, 0, SEEK_SET);
    rt_tick_t t0 = rt_tick_get();
    if (begin(&b) != RT_EOK) {
        close(fd);
        return -1;
    }
    for (int n; (n = read(fd, buf, sizeof(buf))) > 0; total += n)
        if (ota_write(&ota, 0, buf, n) != (rt_size_t)n) {
            rt_kprintf("ota_file: write failed at %u B\n", total);
            close(fd);
            slot = 0;
            return -1;
        }
    close(fd);
    rt_tick_t t1 = rt_tick_get();
    if (verify() != RT_EOK) {
        rt_kprintf("ota_file: not committed\n");
        slot = 0;
        return -1;
    }
    rt_uint32_t v = b.version;
    rt_err_t r = commit(v);
    slot = 0;
    rt_kprintf("ota_file: %u B into slot %c in %u ms, read back and SHA-256 ok in %u ms; record %u %s: slot %c boots "
               "next\n", total, b.slot, (unsigned)((t1 - t0) * 1000 / RT_TICK_PER_SECOND),
               (unsigned)((rt_tick_get() - t1) * 1000 / RT_TICK_PER_SECOND), v, r == RT_EOK ? "written" : "FAILED",
               r == RT_EOK ? b.slot : b.boots);
    return r == RT_EOK ? 0 : -1;
}
MSH_CMD_EXPORT(ota_file, a slot image from a file into the inactive slot and its record: ota_file <path>);
