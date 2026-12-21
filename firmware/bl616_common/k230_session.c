#include "k230_session.h"
#include "evlog.h"

#include <stdio.h>
#include <string.h>

#include "FreeRTOS.h"
#include "task.h"

#include "bflb_gpio.h"
#include "bflb_mtimer.h"
#include "bflb_uart.h"
#include "hardware/uart_reg.h"

#include "battery.h"
#include "board_pins.h"
#include "crash_rec.h"
#include "k230_power.h"
#include "mem_stat.h"
#include "metrics.h"
#include "usb_console2.h"
#include "wall_clock.h"

#define BOOT_TOGGLE_MS   400u    /* K230_ALIVE is JTAG_TCK during the K230's boot: edges before this are not ours */
#define FIRST_EDGE_MS    5000u   /* the program starts ~0.36 s after the run (test113): no heartbeat by then = failed.
                                  * The first start after a NAND flash never runs the program at all: 20 s gave no
                                  * heartbeat either (2026-11-19 06:23 UTC, tests/test157), the retry started in 788 ms;
                                  * a longer wait does not help, so 5 s (a failed start found fast). Open: why */
#define HEARTBEAT_STOP_MS 2000u  /* the program toggles every 500 ms */
#define WAKE_FIELDS      ",-1,0,-1,-1"    /* after the clock: no AHT20/probe/battery reading yet: "none" */
#define QUEUE            6

/* the K230 console and the frames arrive by interrupt (the powertest's rule, 2026-10-24: polled, the 32-byte RX FIFO
 * overflows in 160 us at 2 Mbaud); the session task drains the ring */
#define RX_RING 4096u
static uint8_t rx_ring[RX_RING];
static volatile uint32_t rx_head, rx_tail, rx_dropped, rx_fifo_err, tx_bytes, tx_fail;
static struct bflb_device_s *uart0;
static bool uart_on;
/* `k230 usbboot`: the link's receiver alone, so what the K230 prints while it is flashed (the burn loader, the SPL)
 * reaches /dev/ttyACM1; nothing is sent (2026-12-20, tests/test005: the loader's errors could not be read) */
static volatile bool listening;
static TaskHandle_t task;

enum state { OFF, BOOT, RUN, AGAIN };     /* AGAIN: off, on again at once in the video image (no other start) */
static volatile enum state state;
static char reason[16];
static void (*cmd_fn)(const struct link_msg *m);
static volatile const char *stop_why;
static volatile bool stop_asked;         /* k230_session_stop(): an end the caller wanted, not a failure */
static uint64_t t_on, t_run, t_ready, first_edge, last_edge;
static unsigned edges;
static bool level;

static char queue[QUEUE][LINK_MAX_LINE];
static unsigned q_head, q_count;
static bool q_sending;
static volatile bool battery_ask;          /* k230_session_battery(): a STATUS to ask for */
static volatile uint32_t statuses;        /* STATUS frames taken: k230_session_battery() waits for the next */

/* the video image (DESIGN.md 5.3.14): the K230's boot stage loads it in place of the normal slot when 'V' bytes wait
 * on its receive side as it picks a slot. Sent from the run until it says it took the wish, or until the next stage
 * prints (a boot stage older than the wish, no image written: the normal image boots and takes the video as before) */
#define VIDEO_WISH_MS   5000u
#define VIDEO_TAKEN     "the video image asked"   /* the boot stage's line (k230_board/install.sh) */
static volatile bool video_next;          /* k230_session_video(): the next power-on asks for the video image */
static bool video_wish, video_taken;      /* this boot: 'V' still sent; the boot stage took it */
static char check_reason[72];             /* CHECK's argument: <why>,<device>,<host>,<port>,<slot> (leak_check.c) */
static volatile bool check_ask;            /* k230_session_check(): a CHECK to send */
static char shoot_arg[LINK_MAX_LINE - 16];
static volatile bool shoot_ask;            /* k230_session_shoot(): a SHOOT to send */

static void uart_rx_isr(int irq, void *arg)
{
    (void)irq;
    (void)arg;
    if (bflb_uart_get_intstatus(uart0) & UART_INTSTS_RTO)
        bflb_uart_int_clear(uart0, UART_INTCLR_RTO);
    while (bflb_uart_rxavailable(uart0)) {
        uint8_t c = (uint8_t)bflb_uart_getchar(uart0);
        uint32_t next = (rx_head + 1) % RX_RING;
        if (next == rx_tail)
            rx_dropped++;
        else {
            rx_ring[rx_head] = c;
            rx_head = next;
        }
    }
    uint32_t f0 = getreg32(uart0->reg_base + UART_FIFO_CONFIG_0_OFFSET);
    if (f0 & UART_RX_FIFO_OVERFLOW) {
        rx_fifo_err++;
        putreg32(f0 | UART_RX_FIFO_CLR, uart0->reg_base + UART_FIFO_CONFIG_0_OFFSET);
    }
    BaseType_t woken = pdFALSE;
    vTaskNotifyGiveFromISR(task, &woken);
    portYIELD_FROM_ISR(woken);
}

static void uart_start(bool tx)
{
    struct bflb_device_s *gpio = bflb_device_get_by_name("gpio");
    struct bflb_uart_config_s cfg = {
        .baudrate = LINK_BAUD, .direction = tx ? UART_DIRECTION_TXRX : UART_DIRECTION_RX, .data_bits = UART_DATA_BITS_8,
        .stop_bits = UART_STOP_BITS_1, .parity = UART_PARITY_NONE, .bit_order = UART_LSB_FIRST,
        .flow_ctrl = UART_FLOWCTRL_NONE, .tx_fifo_threshold = 7, .rx_fifo_threshold = 7,
    };
    if (tx)
        bflb_gpio_uart_init(gpio, PIN_LINK_TX, GPIO_UART_FUNC_UART0_TX);
    bflb_gpio_uart_init(gpio, PIN_LINK_RX, GPIO_UART_FUNC_UART0_RX);
    bflb_uart_init(uart0, &cfg);
    rx_head = rx_tail = rx_dropped = rx_fifo_err = tx_bytes = tx_fail = 0;
    bflb_uart_rxint_mask(uart0, false);
    bflb_irq_attach(uart0->irq_num, uart_rx_isr, NULL);
    bflb_irq_enable(uart0->irq_num);
    uart_on = true;
}

static void uart_stop(void)
{
    if (!uart_on)
        return;
    uart_on = false;
    bflb_uart_rxint_mask(uart0, true);
    bflb_irq_disable(uart0->irq_num);
    bflb_uart_deinit(uart0);                     /* before the rails go: TX no longer drives the pad high */
    struct bflb_device_s *gpio = bflb_device_get_by_name("gpio");
    /* parked analog before the rails go: a TX pad left high back-feeds the K230's 3V3 through its RX (the 3V3 did not
     * fall in 1 s, 2026-11-05) */
    bflb_gpio_init(gpio, PIN_LINK_TX, GPIO_ANALOG | GPIO_FLOAT | GPIO_DRV_0);
    bflb_gpio_init(gpio, PIN_LINK_RX, GPIO_ANALOG | GPIO_FLOAT | GPIO_DRV_0);
}

void link_tx(const char *p, unsigned n)
{
    if (!uart_on || listening)
        return;
    if (bflb_uart_put(uart0, (uint8_t *)p, n) < 0)
        tx_fail++;
    else
        tx_bytes += n;
}

/* the K230's console: to the second USB port, and its program's "FATAL: <words>" line into the crash record (the K230
 * has no recorder of its own yet; product application standard) */
static char con_line[96];
static unsigned con_len;
static bool fatal_seen;                  /* the K230 named its failure: that record stays, not "heartbeat stopped" */

static void (*text_sink)(const char *p, unsigned n);   /* k230_session_text(): the console text's second reader */

void k230_session_text(void (*sink)(const char *p, unsigned n))
{
    text_sink = sink;
}

void link_text(const char *p, unsigned n)
{
    usb_k230_write(p, n);
    if (text_sink)
        text_sink(p, n);
    for (unsigned i = 0; i < n; i++) {
        if (p[i] != '\n' && p[i] != '\r') {
            if (con_len < sizeof(con_line) - 1)
                con_line[con_len++] = p[i];
            continue;
        }
        con_line[con_len] = 0;
        if (video_wish && strstr(con_line, VIDEO_TAKEN)) {
            video_wish = false;
            video_taken = true;
        } else if (video_wish && strstr(con_line, "OpenSBI")) {
            video_wish = false;                  /* past the boot stage: it did not take it */
        }
        const char *f = strstr(con_line, "FATAL: ");
        if (f) {
            crash_rec_k230(f + 7);
            fatal_seen = true;
        }
        con_len = 0;
    }
}

/* what the host types on the K230 console port (/dev/ttyACM1) */
void usb_k230_rx(const uint8_t *data, uint32_t len)
{
    if (uart_on && !listening)
        bflb_uart_put(uart0, (uint8_t *)data, len);
}

static uint32_t ms_since(uint64_t t)
{
    return (uint32_t)(bflb_mtimer_get_time_ms() - t);
}

static void log_mem(const char *when)
{
    struct mem_stat m;
    mem_stat(&m);
    printf("k230: %s: mem free %u min %u blocks %lu tasks %u deleted %u\r\n", when, (unsigned)m.free_bytes,
           (unsigned)m.min_free, (unsigned long)m.blocks, m.tasks, m.deleted);
}

/* the full firmware's Wi-Fi bridge (capture.c): stopped before the rails go (wifi_link.h); none in the setup firmware */
__attribute__((weak)) void k230_session_rails_going(void)
{
}

static void off(const char *why, bool again)
{
    k230_session_rails_going();
    uart_stop();
    uint32_t fall = k230_power_off();
    state = again ? AGAIN : OFF;                 /* AGAIN: nobody else starts it in between (usb_full.c's watch) */
    printf("k230: off (%s) %lu ms after power-on: READY at %ld ms, %u heartbeat edges, 3V3 fall %lu us, rx dropped %lu,"
           " fifo overflows %lu, tx %lu B, tx failed %lu\r\n", why, (unsigned long)ms_since(t_on), t_ready ? (long)(t_ready - t_run) : -1L, edges,
           (unsigned long)fall, (unsigned long)rx_dropped, (unsigned long)rx_fifo_err, (unsigned long)tx_bytes,
           (unsigned long)tx_fail);
    log_mem("session end");
}

static void on_cmd(const struct link_msg *m)
{
    if (!strcmp(m->cmd, "READY")) {
        t_ready = bflb_mtimer_get_time_ms();
        printf("k230: READY %lu ms after the run\r\n", (unsigned long)(t_ready - t_run));
        char arg[48];
        snprintf(arg, sizeof(arg), "%s,%lu%s", reason, (unsigned long)wall_clock_now(), WAKE_FIELDS);   /* 0: no clock */
        q_sending = false;                       /* a restarted program: what was in flight was for the old one */
        if (!link_send_cmd("WAKE", arg))
            printf("k230: WAKE not sent: a command in flight\r\n");
        return;
    }
    if (!strcmp(m->cmd, "STATUS")) {             /* the K230's periodic state; its battery already kept (k230_link.c) */
        metrics_k230_status(m->args);            /* its version, die, memory: for the check-in (metrics.h) */
        statuses++;
        printf("k230: STATUS %s, battery %d mV kept\r\n", m->args, battery_mv());
        return;
    }
    if (state == RUN && cmd_fn)
        cmd_fn(m);
}

static void heartbeat(void)
{
    bool l = k230_alive();
    uint64_t now = bflb_mtimer_get_time_ms();
    if (l != level) {
        level = l;
        if (now - t_run >= BOOT_TOGGLE_MS) {
            if (!edges++) {
                first_edge = now;
                printf("k230: first heartbeat edge %lu ms after the run\r\n", (unsigned long)(now - t_run));
            }
            last_edge = now;
        }
    }
    if (!edges && now - t_run > FIRST_EDGE_MS)
        stop_why = "no heartbeat: the program did not start";
    else if (edges && now - last_edge > HEARTBEAT_STOP_MS)
        stop_why = "heartbeat stopped: the program ended";
}

bool k230_session_fatal(void)
{
    return fatal_seen;
}

static void start(const char *why, void (*fn)(const struct link_msg *m));

static void session_task(void *arg)
{
    (void)arg;
    char buf[128];
    for (;;) {
        ulTaskNotifyTake(pdTRUE, state == OFF ? portMAX_DELAY : pdMS_TO_TICKS(10));
        if (state == OFF) {
            while (listening && rx_tail != rx_head) {       /* `k230 usbboot`: its console, as it comes */
                unsigned n = 0;
                for (; n < sizeof(buf) && rx_tail != rx_head; rx_tail = (rx_tail + 1) % RX_RING)
                    buf[n++] = (char)rx_ring[rx_tail];
                usb_k230_write(buf, n);
            }
            continue;
        }
        unsigned n = 0;
        while (rx_tail != rx_head) {
            buf[n++] = (char)rx_ring[rx_tail];
            rx_tail = (rx_tail + 1) % RX_RING;
            if (n == sizeof(buf)) {
                link_rx(buf, n, on_cmd);
                n = 0;
            }
        }
        if (n)
            link_rx(buf, n, on_cmd);
        const struct link_result *r = link_service(bflb_mtimer_get_time_ms());
        if (r && !strcmp(r->cmd, "WAKE")) {
            if (r->end == LINK_ACKED) {
                state = RUN;
                printf("k230: WAKE %s taken %lu ms after the run\r\n", reason, (unsigned long)ms_since(t_run));
            } else
                stop_why = "WAKE not answered";
        } else if (r && !strcmp(r->cmd, "SHOOT")) {
            /* state, not an event: an unanswered SHOOT is asked again (the capture's own time limit ends it), and the
             * console says which it was (tests/test147, 2026-12-21: a video image that never answered looked the
             * same as one that took the SHOOT and did nothing) */
            if (r->end == LINK_ACKED)
                printf("k230: SHOOT taken\r\n");
            else {
                printf("k230: SHOOT not answered: asked again\r\n");
                shoot_ask = true;
            }
        } else if (r && !strcmp(r->cmd, "USB")) {
            if (r->end != LINK_ACKED)
                stop_why = "a USB line not answered: link down";
            taskENTER_CRITICAL();
            q_head = (q_head + 1) % QUEUE;       /* sent (or the session ends anyway) */
            q_count--;
            q_sending = false;
            taskEXIT_CRITICAL();
        }
        if (state == RUN && battery_ask && link_send_cmd("STATUS", NULL))
            battery_ask = false;
        if (state == RUN && check_ask && link_send_cmd("CHECK", check_reason))
            check_ask = false;                   /* answered by the job's DONE */
        if (state == RUN && shoot_ask && !video_next && link_send_cmd("SHOOT", shoot_arg))
            shoot_ask = false;                   /* answered by the K230's SENT; a video's waits for the video image */
        if (state == BOOT && video_wish) {
            if (ms_since(t_run) > VIDEO_WISH_MS)
                video_wish = false;
            else
                link_tx("VVVVVVVV", 8);          /* every pass (10 ms at most): 4 in a row are the wish */
            if (!video_wish)
                printf("k230: the video image %s\r\n", video_taken ? "taken by the boot stage"
                       : "NOT taken (the boot stage did not answer): the normal image");
        }
        if (state == RUN && !q_sending && q_count) {
            char line[LINK_MAX_LINE];
            taskENTER_CRITICAL();
            memcpy(line, queue[q_head], sizeof(line));
            taskEXIT_CRITICAL();
            q_sending = link_send_cmd("USB", line);
        }
        heartbeat();
        if (!k230_power_is_on()) {               /* `k230 off` (flash_nand.sh): an end asked for, no failure record */
            stop_asked = true;
            stop_why = "switched off by `k230 off`";
        }
        if (stop_why) {
            const char *why = (const char *)stop_why;
            bool asked = stop_asked;
            stop_why = NULL;
            stop_asked = false;
            if (!asked && !fatal_seen)
                crash_rec_k230(why);             /* the session failed: in the record, sent once Wi-Fi is up */
            metrics_k230_session(ms_since(t_on), asked && !fatal_seen);   /* for the check-in (metrics.h) */
            bool again = video_next;             /* a video asked of a running K230: on again in the video image */
            off(why, again);
            if (again)
                start("video", cmd_fn);
        }
    }
}

void k230_session_init(void)
{
    uart0 = bflb_device_get_by_name("uart0");
    if (xTaskCreate(session_task, "k230", 2048, NULL, 12, &task) != pdPASS)
        crash_rec_fatal("k230 session task not created");
}

/* the power-on and the session's start, whatever the state (the caller owns it) */
static void start(const char *why, void (*fn)(const struct link_msg *m))
{
    evlog_add(EV_K230, 1, 0);
    if (k230_power_is_on()) {               /* `k230 usbboot`: the K230 is being flashed */
        printf("k230: on for flashing (k230 usbboot): no %s session\r\n", why);
        state = OFF;
        return;
    }
    snprintf(reason, sizeof(reason), "%s", why);
    cmd_fn = fn;
    stop_why = NULL;
    stop_asked = false;
    con_len = 0;
    fatal_seen = false;
    edges = 0;
    t_ready = 0;
    q_head = q_count = 0;
    q_sending = false;
    check_ask = false;                      /* a check only when asked (leak_check.c): never for USB or a capture alone */
    /* shoot_ask stays: a capture asked before the session started goes out once the K230 has its WAKE */
    log_mem("session start");
    t_on = bflb_mtimer_get_time_ms();
    uint32_t ramp = k230_power_on();
    if (!ramp) {
        metrics_k230_session(0, false);
        crash_rec_k230("3V3 did not come up");
        state = OFF;
        return;
    }
    uart_start(true);
    link_reset();
    level = k230_alive();
    video_wish = video_next;                /* this boot's image: asked for from the first moment of the run */
    video_next = video_taken = false;
    t_run = bflb_mtimer_get_time_ms();
    k230_power_run();
    state = BOOT;
    printf("k230: session %s: rails on (3V3 in %lu us), running%s\r\n", reason, (unsigned long)ramp,
           video_wish ? ", the video image asked for" : "");
    xTaskNotifyGive(task);
}

void k230_session_start(const char *why, void (*fn)(const struct link_msg *m))
{
    if (state != OFF)
        return;
    start(why, fn);
}

void k230_session_video(void)
{
    video_next = true;
    if (state != OFF) {                     /* a running K230: off, then on again in the video image (session_task) */
        stop_asked = true;
        stop_why = "a video: the video image";
    }
    xTaskNotifyGive(task);
}

void k230_session_listen(bool on)
{
    if (state != OFF)
        return;
    if (on && !listening) {
        uart_start(false);
        listening = true;
    } else if (!on && listening) {
        listening = false;
        uart_stop();
    }
}

void k230_session_stop(const char *why)
{
    if (state != OFF) {
        evlog_add(EV_K230, 0, 0);
        stop_asked = true;
        stop_why = why;
        xTaskNotifyGive(task);
    }
}

void k230_session_check(const char *why)
{
    snprintf(check_reason, sizeof(check_reason), "%s", why);
    check_ask = true;
    xTaskNotifyGive(task);
}

void k230_session_shoot_drop(void)
{
    shoot_ask = false;
}

void k230_session_shoot(const char *arg)
{
    snprintf(shoot_arg, sizeof(shoot_arg), "%s", arg);
    shoot_ask = true;
    xTaskNotifyGive(task);
}

bool k230_session_active(void)
{
    return state != OFF;
}

bool k230_session_battery(uint32_t ms)
{
    if (state != RUN)
        return false;
    uint32_t seen = statuses;
    battery_ask = true;
    xTaskNotifyGive(task);
    for (uint32_t t = 0; t < ms && statuses == seen; t += 20)
        vTaskDelay(pdMS_TO_TICKS(20));
    battery_ask = false;
    return statuses != seen;
}

bool k230_session_usb_line(const char *line)
{
    bool ok = false;
    taskENTER_CRITICAL();
    if (q_count < QUEUE) {
        snprintf(queue[(q_head + q_count) % QUEUE], LINK_MAX_LINE, "%s", line);
        q_count++;
        ok = true;
    }
    taskEXIT_CRITICAL();
    if (!ok)
        printf("k230: USB line queue full: a line for the phone dropped\r\n");
    xTaskNotifyGive(task);
    return ok;
}
