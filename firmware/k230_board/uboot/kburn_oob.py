#!/usr/bin/env python3
"""Patch the SDK U-Boot's burn loader (kburn) so it writes SPI NAND parts that carry spare bytes.

    kburn_oob.py <u-boot source dir>

The SDK's kburn source knows only plain parts: the write command is 16 bytes (offset, size). k230_flash_cli
v0.0.8 sends 32 bytes (offset, size, the part's maximum size, the part's flag) and, for a part with the flag
"write with OOB" (type 1024 in bits 63-48, page size in bits 47-16, spare size in bits 15-0), the image as
records of page + spare bytes. Its own loader (inside libkburn.so) moves its NAND position by the bytes
received, 61 records of 2112 = 128832 per USB chunk, so the second chunk starts off a page boundary and it
answers "WRITE ERROR" (2026-12-20, tests/test005 HISTORY). This patch:

- answers the flasher's loader-version request with 1 (it sends the 32-byte command only then, 24 bytes to an
  older loader) and takes the 32-byte command (the 16-byte one still works);
- writes each record's page with the UFFS tag from its spare bytes placed where RT-Smart's UFFS reads it (the
  kernel's spare layout for the W25N02KV, not U-Boot's: see mtd_write_record), skips empty pages, and moves the
  NAND position by pages, not by bytes received;
- keeps a record that a chunk's end cuts (the flasher cuts the stream every 131072 bytes) for the next chunk;
- erases each block when the write reaches its first page (the stock code erased per chunk, by bytes received).
"""
import sys

ub = sys.argv[1]
MARK = 'LEAKCAM: spare-area parts'


def patch(path, pairs):
    s = open(path).read()
    if MARK in s:
        return
    for a, b in pairs:
        assert s.count(a) == 1, '%s changed, cannot patch: %r' % (path, a[:60])
        s = s.replace(a, b)
    assert MARK in s
    open(path, 'w').write(s)


patch(ub + '/include/kburn.h', [(
    '    void *dev_priv;\n',
    '    void *dev_priv;\n'
    '\n'
    '    /* ' + MARK + ' (firmware/k230_board/uboot/kburn_oob.py). Set by the write command, used by\n'
    '     * write_medium: the part\'s flag, the first offset past the part, and (set by write_medium) how far the\n'
    '     * medium position moved for the bytes it took. */\n'
    '    u64 wr_flag;\n'
    '    u64 wr_end;\n'
    '    u64 wr_moved;\n'
    '    u32 wr_carry; /* bytes of a record cut by the last chunk\'s end, kept by write_medium */\n'),
])

patch(ub + '/drivers/usb/gadget/f_kburn.c', [
    # the flasher asks the stage ~200 times a second: this line was 1 MB of console per flash and hid the rest
    ('\tprintf("w_index 0x%x, w_value 0x%x, w_length %d, req_type 0x%x\\n", \\\n\t\tw_index, w_value, w_length, req_type);\n\n',
     ''),
    ('\t\t\tstrncpy(req->buf, mark, w_length);\n\t\t\tvalue = strlen(mark);\n\t\t}\n',
     '\t\t\tstrncpy(req->buf, mark, w_length);\n\t\t\tvalue = strlen(mark);\n\t\t}\n'
     '\t\t/* ' + MARK + ': the loader version. k230_flash_cli v0.0.8 sends the 32-byte write\n'
     "\t\t * command (with the part's flag) only to version 1, as its own loader answers; 24 bytes otherwise */\n"
     '\t\tif ((0x00 == w_index) && (0x001 == w_value)) {\n'
     '\t\t\tput_unaligned_le32(1, req->buf);\n'
     '\t\t\tvalue = 4;\n'
     '\t\t}\n'),
    ('\tu64 xfer_size = transfer_size;\n',
     '\tu64 xfer_size = transfer_size;\n'
     '\tkburn_usb->burner->wr_moved = transfer_size;\t/* ' + MARK + ': write_medium corrects it */\n'),
    ('\tkburn_usb->offset += transfer_size;\n\n\tif (kburn_usb->dl_bytes >= kburn_usb->dl_size) {\n',
     '\tkburn_usb->offset += kburn_usb->burner->wr_moved;\n\n'
     '\tif (kburn_usb->dl_bytes >= kburn_usb->dl_size && kburn_usb->burner->wr_carry) {\n'
     '\t\tprintf("write: the part ended %u bytes into a record\\n", kburn_usb->burner->wr_carry);\n'
     '\t\tkburn_tx_string_result(KBURN_CMD_WRITE_LBA, KBURN_RESULT_ERROR_MSG, "WRITE ERROR, 0xE7");\n'
     '\t\treturn;\n'
     '\t}\n\n'
     '\tif (kburn_usb->dl_bytes >= kburn_usb->dl_size) {\n'),
    ('\tu64 offset, size;\n\n\tmemcpy((char *)cbw, req->buf, KBUNR_USB_PKT_SIZE);\n\n\tif(cbw->data_size != 16) {\n'
     '\t\tkburn_tx_string_result(KBURN_CMD_WRITE_LBA, KBURN_RESULT_ERROR_MSG, "ERROR CMD SIZE");\n',
     '\tu64 offset, size, max_size = 0, flag = 0;\n\n\tmemcpy((char *)cbw, req->buf, KBUNR_USB_PKT_SIZE);\n\n'
     '\t/* ' + MARK + ': k230_flash_cli v0.0.8 sends offset, size, max size, flag */\n'
     '\tif(cbw->data_size == 32) {\n'
     '\t\tmax_size = get_unaligned_le64(&cbw->data[16]);\n'
     '\t\tflag = get_unaligned_le64(&cbw->data[24]);\n'
     '\t} else if(cbw->data_size != 16) {\n'
     '\t\tchar msg[32];\n\n'
     '\t\tsnprintf(msg, sizeof(msg), "ERROR CMD SIZE %u", cbw->data_size);\n'
     '\t\tkburn_tx_string_result(KBURN_CMD_WRITE_LBA, KBURN_RESULT_ERROR_MSG, msg);\n'),
    ('\tkburn_usb->offset = offset;\n\tkburn_usb->dl_size = size;\n\tkburn_usb->dl_bytes = 0;\n\n'
     '\tprintf("request write 0x%llx bytes to offset 0x%llx\\n", kburn_usb->dl_size, kburn_usb->offset);\n',
     '\tkburn_usb->offset = offset;\n\tkburn_usb->dl_size = size;\n\tkburn_usb->dl_bytes = 0;\n'
     '\tkburn_usb->burner->wr_flag = flag;\n'
     '\tkburn_usb->burner->wr_carry = 0;\n'
     '\tkburn_usb->burner->wr_end = max_size ? offset + max_size : ~0ULL;\n\n'
     '\tprintf("request write 0x%llx bytes to offset 0x%llx, max 0x%llx, flag 0x%llx\\n", kburn_usb->dl_size,\n'
     '\t       kburn_usb->offset, max_size, flag);\n'),
])

mtd = ub + '/drivers/kburn/kburn_mtd.c'
s = open(mtd).read()
# the old write function's helper, unused by the new one (the build warned "defined but not used")
EMPTY = '''/* Logic taken from cmd/mtd.c:mtd_oob_write_is_empty() */
static bool mtd_page_is_empty(struct mtd_oob_ops *op)
{
	int i;

	for (i = 0; i < op->len; i++)
		if (op->datbuf[i] != 0xff)
			return false;

	/* oob is not used, with MTD_OPS_AUTO_OOB & ooblen=0 */

	return true;
}

'''
if EMPTY in s:
    s = s.replace(EMPTY, '')
    open(mtd, 'w').write(s)
if MARK not in s:
    # the erase command skips a block whose erase returns -EIO (marked bad, or the erase failed) without a word
    # (pr_info is not printed): say it
    old = '\t\t\tpr_info("Skipping bad block at 0x%08llx\\n",\n\t\t\t       erase_op.addr);\n'
    assert s.count(old) == 1, 'kburn_mtd.c erase changed, cannot patch'
    s = s.replace(old, '\t\t\tprintf("mtd erase: block at 0x%08llx not erased (%d): marked bad or failed\\n",\n'
                       '\t\t\t       erase_op.addr, ret);\n')
    a = s.index('static int mtd_write_medium(')
    b = s.index('static int mtd_destory(')
    new = r'''/* LEAKCAM: spare-area parts (firmware/k230_board/uboot/kburn_oob.py). One call = one USB chunk of the
 * part's byte stream: pages, or records of page + spare bytes for a part flagged "write with OOB". The flasher cuts
 * the stream every 131072 bytes, not at record ends, so a record cut by a chunk's end waits in mtd_carry for the
 * next chunk (burn->wr_carry bytes of it). A block is erased when the write reaches its first page; bad blocks are
 * skipped. burn->wr_moved = how far the NAND position moved. A failure's return value reaches the flasher's log
 * ("WRITE ERROR, 0x.."): 0xE1 flag, 0xE2 offset off a page, 0xE4 unlock, 0xE5 past the part's end, 0xE6 erase,
 * 0xE7 (f_kburn.c) the part ended inside a record, 0xE8 a written page read back wrong three times, else the page
 * write's -errno. On its console (UART1, the BL616's /dev/ttyACM1 in `k230 usbboot`): each part's request, the
 * blocks marked bad (read twice), every skipped bad block, failed erase or wrong read-back, and running totals. */
#define KBURN_FLAG_WRITE_WITH_OOB 1024
#define KBURN_UFFS_USER 16	/* spare bytes RT-Smart's UFFS maps per page: 12 + 4 in the second section */

static u8 mtd_carry[4096 + 256];
static u64 mtd_next = ~0ULL;		/* where the next chunk of the running part goes */
static bool mtd_scanned;
static u8 mtd_back[4096 + 256];		/* a written page read back */
static struct {
	u32 pages, blank, erased, bad, reread;
} mtd_stat;				/* since the loader started: printed with each part's first chunk */

static bool mtd_all_ff(const u8 *p, u64 n)
{
	while (n--)
		if (*p++ != 0xff)
			return false;
	return true;
}

/* one record to the NAND at *off, which moves on by its page (and first over bad blocks) */
static int mtd_write_record(struct kburn *burn, struct mtd_info *mtd, u64 *off, u8 *p, u32 page, u32 spare)
{
	struct mtd_oob_ops io_op = {};
	u8 oob[4 + 16 + KBURN_UFFS_USER - 12];
	u64 one;
	u32 k;
	int ret;

	while (mtd_is_aligned_with_block_size(mtd, *off)) {
		if (*off >= mtd->size || *off >= burn->wr_end) {
			printf("mtd write: 0x%llx is past the part's end 0x%llx\n", *off, burn->wr_end);
			return 0xE5;
		}
		if (!mtd_block_isbad(mtd, *off)) {
			one = mtd->erasesize;
			if (mtd_erase_medium(burn, *off, &one)) {
				printf("mtd write: erase failed at 0x%llx\n", *off);
				return 0xE6;
			}
			mtd_stat.erased++;
			break;
		}
		mtd_stat.bad++;
		printf("mtd write: skipping bad block at 0x%llx\n", *off);
		*off += mtd->erasesize;
	}

	if (!mtd_all_ff(p, page + spare)) {
		io_op.mode = MTD_OPS_PLACE_OOB;
		io_op.len = page;
		io_op.datbuf = p;
		if (spare && !mtd_all_ff(p + page, spare)) {
			/* The record's spare is UFFS's: the tag in its first bytes (9 with the seal). RT-Smart's UFFS
			 * (dfs_uffs.c WritePageWithLayout) puts the first KBURN_UFFS_USER of them into the chip's spare
			 * through its own "user" layout, for the W25N02KV 12 bytes from offset 4 of each 16
			 * (bsp/maix3 spinand flash/winbond.c w25n02kv_ooblayout_user), and reads them back from there.
			 * U-Boot's layout for this chip starts at offset 2, so MTD_OPS_AUTO_OOB put the tags where the
			 * kernel does not look: both file systems mounted empty, "tree: unclean page found"
			 * (2026-12-20, tests/test005 HISTORY). So: placed, in the kernel's layout. */
			memset(oob, 0xff, sizeof(oob));
			for (k = 0; k < KBURN_UFFS_USER && k < spare; k++)
				oob[4 + 16 * (k / 12) + k % 12] = p[page + k];
			io_op.oobbuf = oob;
			io_op.ooblen = sizeof(oob);
		}
		ret = mtd_write_oob(mtd, *off, &io_op);
		if (ret) {
			printf("mtd write: page at 0x%llx failed %d (spare %u bytes)\n", *off, ret, (u32)io_op.ooblen);
			return ret;
		}
		/* read back: the page (through the chip's ECC) and the placed spare bytes must be what was sent; a
		 * read that differs is tried twice more and counted, so a marginal read path shows as "reread" */
		for (k = 0; ; k++) {
			struct mtd_oob_ops rd = {};

			rd.mode = MTD_OPS_PLACE_OOB;
			rd.len = page;
			rd.datbuf = mtd_back;
			rd.oobbuf = io_op.oobbuf ? mtd_back + page : NULL;
			rd.ooblen = io_op.ooblen;
			ret = mtd_read_oob(mtd, *off, &rd);
			if (ret >= 0 && !memcmp(mtd_back, p, page) &&
			    (!io_op.oobbuf || !memcmp(mtd_back + page + 4, oob + 4, sizeof(oob) - 4)))
				break;
			mtd_stat.reread++;
			printf("mtd write: page at 0x%llx read back wrong (read %d, try %u)\n", *off, ret, k + 1);
			if (k == 2)
				return 0xE8;
		}
		mtd_stat.pages++;
	} else {
		mtd_stat.blank++;
	}
	*off += page;
	return 0;
}

static int mtd_write_medium(struct kburn *burn, u64 offset, const void *buf, u64 *len)
{
	struct kburn_mtd_priv *priv = (struct kburn_mtd_priv *)(burn->dev_priv);
	struct mtd_info *mtd = priv->mtd;
	u8 *p = (u8 *)buf;
	u64 off = offset, n = *len;
	u32 page = mtd->writesize, spare = 0, rec, take;
	int ret;

	if (((burn->wr_flag >> 48) & 0xffff) == KBURN_FLAG_WRITE_WITH_OOB) {
		spare = burn->wr_flag & 0xffff;
		if (((burn->wr_flag >> 16) & 0xffffffff) != page || !spare || spare > mtd->oobsize) {
			printf("mtd write: flag 0x%llx does not fit page %u, spare %u\n", burn->wr_flag, page, mtd->oobsize);
			return 0xE1;
		}
	}
	rec = page + spare;
	if (rec > sizeof(mtd_carry)) {
		printf("mtd write: a record of %u bytes does not fit the carry buffer\n", rec);
		return 0xE1;
	}

	if (!mtd_is_aligned_with_min_io_size(mtd, off)) {
		printf("mtd write: offset 0x%llx is not on a page (0x%x)\n", off, page);
		return 0xE2;
	}

	ret = mtd_unlock(mtd, 0, mtd->size);
	if (ret && ret != -EOPNOTSUPP) {
		printf("mtd write: unlock failed %d\n", ret);
		return 0xE4;
	}

	if (off != mtd_next) {		/* a part's first chunk: what the parts before it took */
		printf("mtd write: part at 0x%llx; so far %u pages written and read back, %u blank, %u blocks erased, "
		       "%u bad skipped, %u reread\n", off, mtd_stat.pages, mtd_stat.blank, mtd_stat.erased, mtd_stat.bad,
		       mtd_stat.reread);
		if (!mtd_scanned) {	/* once: the blocks marked bad, read twice (a marginal read path differs) */
			u64 b;
			u32 pass, n;

			mtd_scanned = true;
			for (pass = 0; pass < 2; pass++) {
				printf("mtd bad blocks, pass %u:", pass + 1);
				for (b = 0, n = 0; b < mtd->size; b += mtd->erasesize)
					if (mtd_block_isbad(mtd, b)) {
						printf(" %u", (u32)(b / mtd->erasesize));
						n++;
					}
				printf(" (%u of %u)\n", n, (u32)(mtd->size / mtd->erasesize));
			}
		}
	}

	if (burn->wr_carry) {
		take = rec - burn->wr_carry;
		if (take > n)
			take = n;
		memcpy(mtd_carry + burn->wr_carry, p, take);
		burn->wr_carry += take;
		p += take;
		n -= take;
		if (burn->wr_carry == rec) {
			ret = mtd_write_record(burn, mtd, &off, mtd_carry, page, spare);
			if (ret)
				return ret;
			burn->wr_carry = 0;
		}
	}
	while (n >= rec) {
		ret = mtd_write_record(burn, mtd, &off, p, page, spare);
		if (ret)
			return ret;
		p += rec;
		n -= rec;
	}
	if (n) {
		memcpy(mtd_carry, p, n);
		burn->wr_carry = n;
	}

	burn->wr_moved = off - offset;
	mtd_next = off;
	return 0;
}

'''
    s = s[:a] + new + s[b:]
    open(mtd, 'w').write(s)
print('kburn_oob.py: burn loader patched')
