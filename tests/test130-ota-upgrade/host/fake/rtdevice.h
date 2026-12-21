/* The RT-Thread names the slot writer (firmware/k230_board/rtsmart/drivers/ota_nand/ota_nand.c) uses, for its host
 * test slot_cases.c: a NAND in memory with the board's layout (spinand_parts.h). Test code only. */
#ifndef FAKE_RTDEVICE_H
#define FAKE_RTDEVICE_H

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint8_t rt_uint8_t;
typedef uint16_t rt_uint16_t;
typedef uint32_t rt_uint32_t;
typedef long rt_err_t;
typedef int rt_bool_t;
typedef unsigned long rt_size_t;
typedef long rt_off_t;
typedef uint32_t rt_tick_t;
#define RT_NULL 0
#define RT_TRUE 1
#define RT_FALSE 0
#define RT_EOK 0
#define RT_ERROR 1
#define RT_EFULL 3
#define RT_ENOMEM 5
#define RT_ENOSYS 6
#define RT_EBUSY 7
#define RT_EIO 8
#define RT_EINVAL 10
#define RT_TICK_PER_SECOND 1000
#define RT_DEVICE_FLAG_RDWR 3
#define RT_USING_DEVICE_OPS
enum { RT_Device_Class_Char };

struct rt_device;
typedef struct rt_device *rt_device_t;
struct rt_device_ops {
    void *init, *open, *close;
    rt_size_t (*read)(rt_device_t dev, rt_off_t pos, void *buf, rt_size_t size);
    rt_size_t (*write)(rt_device_t dev, rt_off_t pos, const void *buf, rt_size_t size);
    rt_err_t (*control)(rt_device_t dev, int cmd, void *args);
};
struct rt_device {
    int type;
    const struct rt_device_ops *ops;
};
struct rt_mtd_nand_device {
    struct rt_device parent;
    rt_uint16_t page_size;
    rt_uint32_t pages_per_block;
    rt_uint16_t block_total;
    rt_uint32_t block_start, block_end;
};

#define rt_kprintf printf
#define rt_malloc malloc
#define rt_set_errno(e) ((void)(e))
#define rt_tick_get() 0u
#define MSH_CMD_EXPORT(fn, text) extern int fake_unused_##fn
#define INIT_APP_EXPORT(fn) extern int fake_unused_##fn

rt_device_t rt_device_find(const char *name);
rt_err_t rt_device_register(rt_device_t dev, const char *name, int flags);
rt_err_t rt_mtd_nand_check_block(struct rt_mtd_nand_device *d, rt_uint32_t block);
rt_err_t rt_mtd_nand_erase_block(struct rt_mtd_nand_device *d, rt_uint32_t block);
rt_err_t rt_mtd_nand_mark_badblock(struct rt_mtd_nand_device *d, rt_uint32_t block);
rt_err_t rt_mtd_nand_read(struct rt_mtd_nand_device *d, rt_uint32_t page, rt_uint8_t *data, rt_uint32_t len,
                          rt_uint8_t *spare, rt_uint32_t spare_len);
rt_err_t rt_mtd_nand_write(struct rt_mtd_nand_device *d, rt_uint32_t page, const rt_uint8_t *data, rt_uint32_t len,
                           const rt_uint8_t *spare, rt_uint32_t spare_len);

#endif
