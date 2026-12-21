/*
 * The cameras' focus motors: a DW9714 per camera (vcm.h). Its whole protocol is one 2-byte word, written or read:
 *   byte 0: PD (bit 7, power down), FLAG (bit 6), D9..D4      byte 1: D3..D0, S3..S0 (the slew mode, 0: direct)
 * The buses are the sensors' (vicap_cap.c: CSI0 on i2c0, CSI2 on i2c4); the kernel's bus lock keeps our words apart
 * from the sensor driver's.
 */
#include "vcm.h"

#include <fcntl.h>
#include <stddef.h>
#include <stdint.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include "job.h"
#include "leakcam.h"

#define VCM_ADDR           0x0C
#define RT_I2C_DEV_CTRL_RW (8 * 0x100 + 0x04)   /* the kernel's i2c_dev.h */
#define RT_I2C_RD          1

struct msg {                            /* the kernel's rt_i2c_msg */
    uint16_t addr, flags, len;
    uint8_t *buf;
};

static const char *const bus[JOB_CAMS] = { "/dev/i2c0", "/dev/i2c4" };
static int fd[JOB_CAMS] = { -1, -1 };
static unsigned found;
static int opened;
#define VCM_REST_MS 60                  /* the lens back on its rest after the current is cut (a few periods of its
                                        * ~10 ms ringing) */
static int at[JOB_CAMS] = { -1, -1 };   /* the code each lens was last sent to; -1: not known */
static long good[JOB_CAMS];           /* what a transfer that was answered returns on this bus (the sensor's) */

static long word(unsigned slot, unsigned addr, int rd, uint8_t *b)
{
    struct msg m = { (uint16_t)addr, rd ? RT_I2C_RD : 0, 2, b };
    struct {
        struct msg *msgs;
        size_t number;
    } priv = { &m, 1 };
    return ioctl(fd[slot], RT_I2C_DEV_CTRL_RW, &priv);
}

unsigned vcm_open(void)
{
    if (opened)
        return found;
    opened = 1;
    for (unsigned s = 0; s < JOB_CAMS; s++) {
        fd[s] = open(bus[s], O_RDWR);
        if (fd[s] < 0) {
            logmsg("vcm: cam%u: %s does not open", s, bus[s]);
            continue;
        }
        uint8_t b[2] = { 0, 0 };
        long rc = word(s, VCM_ADDR, 1, b);
        /* the sensor on the same bus answers for sure: its result is what an answer looks like on this driver */
        uint8_t o[2] = { 0, 0 }, n[2] = { 0, 0 };
        long rc_sensor = word(s, 0x36, 1, o), rc_none = word(s, 0x55, 1, n);
        logmsg("vcm: cam%u %s: 0x%02X read rc %ld (%02x %02x); sensor 0x36 rc %ld, empty 0x55 rc %ld", s, bus[s],
               VCM_ADDR, rc, b[0], b[1], rc_sensor, rc_none);
        good[s] = rc_sensor;
        if (rc == rc_sensor && rc != rc_none)
            found |= 1u << s;
    }
    logmsg("vcm: focus motors on cameras %s%s%s", found & 1 ? "0 " : "", found & 2 ? "1" : "", found ? "" : "none");
    return found;
}

int vcm_set(unsigned slot, unsigned code)
{
    if (slot >= JOB_CAMS || !(vcm_open() & 1u << slot))
        return -1;
    if (code > VCM_CODE_MAX)
        code = VCM_CODE_MAX;
    /* always from below: a voice coil does not stand at the same place for one code coming down as going up
     * (hysteresis; the usual practice, its size on these modules not measured yet: tests/test162 Open), and a long
     * jump down rings longest. A move down (or the first one, the place unknown) drops the lens to its rest, waits
     * for it to land, then goes up to the code: one code, one place, and one known wait (job.c AF_REST) */
    int by_rest = 0;
    if (at[slot] < 0 || (int)code < at[slot]) {
        by_rest = 1;
        uint8_t z[2] = { 0, 0 };
        long rz = word(slot, VCM_ADDR, 0, z);
        if (rz != good[slot]) {
            logmsg("vcm: cam%u to rest not written (rc %ld)", slot, rz);
            return -1;
        }
        at[slot] = 0;
        usleep(VCM_REST_MS * 1000);
    }
    if ((int)code == at[slot])
        return by_rest;
    uint8_t b[2] = { (uint8_t)(code >> 4), (uint8_t)(code << 4) };
    long rc = word(slot, VCM_ADDR, 0, b);
    if (rc != good[slot]) {
        logmsg("vcm: cam%u code %u not written (rc %ld)", slot, code, rc);
        at[slot] = -1;
        return -1;
    }
    at[slot] = (int)code;
    return by_rest;
}
