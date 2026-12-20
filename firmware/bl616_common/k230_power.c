#include "k230_power.h"
#include "k230_session.h"

#include "FreeRTOS.h"
#include "task.h"

#include "bflb_gpio.h"
#include "bflb_mtimer.h"
#include "board_pins.h"
#include "shell.h"

#include <stdio.h>
#include <string.h>

#define RAMP_TIMEOUT_US 100000          /* 3V3 at 90 % ~3 ms after K230_PWR (firmware/sim) */
#define FALL_TIMEOUT_US 1000000
#define OFF_SETTLE_MS   300             /* let 1V8/3V3 discharge fully before the next power-on */
#define FED_FALL_US     1000            /* a 3V3 fall slower than this: something feeds the rail (a normal one: 14-30 us) */
#define FED_SETTLE_MS   2000            /* ... then this long off before the next power-on. After the K230 was on USB (a
                                         * NAND flash, the burn loader) the fall took 14.3 ms (USB back-feed) and
                                         * usb_full's "K230 on" 300 ms later gave a K230 that never started: no SPL, no
                                         * USB, no heartbeat; the next power-on after a real off booted (2026-11-19
                                         * 06:31-06:49 UTC, tests/test157). Root cause of "the first start after a flash
                                         * fails". The wait is in k230_power_on (on_after), not in the off: while
                                         * the off waited, rails_on was already false and usb_full's watch started a
                                         * session (= a power-on) in the middle of it (2026-11-19 07:00 UTC) */

static const uint8_t sense_pins[] = { PIN_SD_D0, PIN_SD_D1, PIN_SD_D2, PIN_SD_D3, PIN_SD_CMD };
#define SENSE_UP ((unsigned)sizeof(sense_pins) - 1)   /* one line may be held by the K230 pad itself */
static bool rails_on;
static TickType_t on_after;              /* no power-on before this tick (FED_SETTLE_MS after a fed off) ... */
static bool settle;                      /* ... while this is set (a bare tick compare fails after 24.8 days) */

/* analog: no output, no input buffer (a half-powered pull-up cannot cause shoot-through) */
static void park(struct bflb_device_s *gpio, uint8_t pin)
{
    bflb_gpio_init(gpio, pin, GPIO_ANALOG | GPIO_FLOAT | GPIO_DRV_0);
}

void k230_power_init(void)
{
    /* the K230 link and SDIO pins, and the leak node (1.65 V dry sits between VIL and VIH: analog only, test034) */
    static const uint8_t parked[] = { PIN_LINK_TX, PIN_LINK_RX, PIN_SD_CLK, PIN_SD_CMD, PIN_SD_D0, PIN_SD_D1,
                                      PIN_SD_D2, PIN_SD_D3, PIN_LEAK_SENS };
    struct bflb_device_s *gpio = bflb_device_get_by_name("gpio");

    bflb_gpio_init(gpio, PIN_K230_RSTN, GPIO_OUTPUT | GPIO_FLOAT | GPIO_SMT_EN | GPIO_DRV_0);
    bflb_gpio_set(gpio, PIN_K230_RSTN);         /* high = reset held (Q4 inverts) */
    bflb_gpio_init(gpio, PIN_K230_PWR, GPIO_OUTPUT | GPIO_FLOAT | GPIO_SMT_EN | GPIO_DRV_0);
    bflb_gpio_reset(gpio, PIN_K230_PWR);
    bflb_gpio_init(gpio, PIN_K230_BOOT1, GPIO_OUTPUT | GPIO_FLOAT | GPIO_SMT_EN | GPIO_DRV_0);
    bflb_gpio_reset(gpio, PIN_K230_BOOT1);       /* NAND boot; a floating BOOT1 sat at 0.5 V (test033) */
    for (unsigned i = 0; i < sizeof(parked); i++)
        park(gpio, parked[i]);
}

static struct bflb_device_s *gpio(void)
{
    return bflb_device_get_by_name("gpio");
}

static unsigned sense_high(void)
{
    unsigned n = 0;
    for (unsigned i = 0; i < sizeof(sense_pins); i++)
        n += bflb_gpio_read(gpio(), sense_pins[i]) ? 1 : 0;
    return n;
}

uint32_t k230_power_on(void)
{
    struct bflb_device_s *g = gpio();
    TickType_t now = xTaskGetTickCount();
    if (settle && (int32_t)(on_after - now) > 0)
        vTaskDelay(on_after - now);             /* the rest of a fed off's settle, whoever powers on */
    settle = false;
    k230_power_init();      /* the pins set again: after a PDS sleep K230_PWR (IO30) drove nothing, "3V3 did not come up"
                             * on the plug's wake (test113, 2026-11-06); also RSTN held, BOOT1 low */
    for (unsigned i = 0; i < sizeof(sense_pins); i++)
        bflb_gpio_init(g, sense_pins[i], GPIO_INPUT | GPIO_FLOAT | GPIO_SMT_EN);
    bflb_gpio_init(g, PIN_K230_ALIVE, GPIO_INPUT | GPIO_FLOAT | GPIO_SMT_EN);
    uint64_t t0 = bflb_mtimer_get_time_us();
    bflb_gpio_set(g, PIN_K230_PWR);
    rails_on = true;
    while (sense_high() < SENSE_UP) {
        if (bflb_mtimer_get_time_us() - t0 > RAMP_TIMEOUT_US) {
            k230_power_off();
            return 0;
        }
    }
    return (uint32_t)(bflb_mtimer_get_time_us() - t0) | 1u;
}

void k230_power_run(void)
{
    bflb_gpio_reset(gpio(), PIN_K230_RSTN);     /* Q4 inverts: low = reset released */
}

static uint64_t off_ms;                     /* the last power-off (ms since boot): the board cools from then (climate.c) */

uint32_t k230_power_off(void)
{
    struct bflb_device_s *g = gpio();
    bflb_gpio_set(g, PIN_K230_RSTN);
    uint64_t t0 = bflb_mtimer_get_time_us();
    bflb_gpio_reset(g, PIN_K230_PWR);
    off_ms = bflb_mtimer_get_time_ms();
    uint32_t t = 0;
    while (sense_high() != 0) {
        if (bflb_mtimer_get_time_us() - t0 > FALL_TIMEOUT_US)
            break;
    }
    if (sense_high() == 0)
        t = (uint32_t)(bflb_mtimer_get_time_us() - t0) | 1u;
    /* a rail still fed (slow fall) needs far longer to reach a real power-on reset than a normal one */
    if (t == 0 || t > FED_FALL_US) {            /* set only: the session's own off after `k230 off` falls at once */
        settle = true;
        on_after = xTaskGetTickCount() + pdMS_TO_TICKS(FED_SETTLE_MS);
    }
    vTaskDelay(pdMS_TO_TICKS(OFF_SETTLE_MS));
    k230_power_init();                          /* every K230-side pin parked again */
    rails_on = false;   /* only now: set at the start, usb_full's watch powered on during the settle and this
                         * k230_power_init() then parked its sense pins: "3V3 did not come up" (2026-11-19 06:58 UTC) */
    return t;
}

bool k230_power_is_on(void)
{
    return rails_on;
}

uint64_t k230_power_off_ms(void)
{
    return off_ms;
}

bool k230_alive(void)
{
    return bflb_gpio_read(gpio(), PIN_K230_ALIVE);
}

static void cmd_k230(int argc, char **argv)
{
    if (argc > 1 && !strcmp(argv[1], "usbboot")) {
        if (rails_on) {
            printf("k230: on already (a session?): k230 off first\r\n");
            return;
        }
        uint32_t ramp = k230_power_on();
        if (!ramp) {
            printf("k230: the 3V3 did not come up\r\n");
            return;
        }
        bflb_gpio_set(gpio(), PIN_K230_BOOT1);      /* the ROM: SD, then USB boot (no SD card) */
        k230_session_listen(true);                  /* the burn loader's console (UART1) to /dev/ttyACM1 */
        k230_power_run();
        printf("k230: USB boot (3V3 in %lu us): the ROM waits on USB-C 1 (29f1:0230) for flash_nand.sh\r\n",
               (unsigned long)ramp);
        return;
    }
    if (argc > 1 && !strcmp(argv[1], "off")) {
        /* a running session ends itself and powers off once (its off() prints "k230: off (...)"): cut here, its own
         * late off() came after the next `k230 usbboot` and killed the USB boot (flash_nand.sh: "no ROM in 15 s",
         * 2026-11-19 08:35 UTC, once rails_on was cleared at the off's end for bug-008) */
        if (k230_session_active()) {
            k230_session_stop("switched off by `k230 off`");
            for (int i = 0; i < 100 && k230_session_active(); i++)
                vTaskDelay(pdMS_TO_TICKS(50));
            printf("k230: off by its session, BOOT1 low%s\r\n", k230_session_active() ? ": NOT ended in 5 s" : "");
            return;
        }
        k230_session_listen(false);                 /* the receiver's pad parked before the rails go */
        uint32_t fall = k230_power_off();
        printf("k230: off, BOOT1 low (3V3 fall %lu us)\r\n", (unsigned long)fall);
        return;
    }
    printf("k230: %s; usage: k230 usbboot | off\r\n", rails_on ? "on" : "off");
}
SHELL_CMD_EXPORT_ALIAS(cmd_k230, k230, the K230: usbboot (flash over USB-C 1) | off);
