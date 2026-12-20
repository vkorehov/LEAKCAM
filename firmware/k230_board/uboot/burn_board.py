#!/usr/bin/env python3
"""Patch the SDK U-Boot's board code so its burn loader (CONFIG_KBURN, burn_loader.sh) starts and prints on this
board: memory from the device tree (1), the UART1 clocks on (2), USB at high speed (3).

    burn_board.py <u-boot source dir>

1. No DDR:

The burn loader is started by the boot ROM over USB and runs in the chip's SRAM: the DDR is not trained. The
SDK's dram_init() (board/kendryte/common/board_common.c) probes the DDR's size by writing to address 0, for every
build, so the SDK's own k230_burntool_spi_nand_defconfig never reaches its USB device: the flasher reports
"read cpu info failed" and "Device found, but it's not of type UBOOT" (2026-12-20, tests/test005 HISTORY). The
loader inside k230_flash_cli has no such probe (its binary lacks the probe's patterns) and takes its memory from
the device tree's /memory node (0x80200000, 0x160000: the SRAM below the load address 0x80360000). This patch does
the same for CONFIG_KBURN builds only; SPL and U-Boot proper are unchanged.

2. The console: the boot ROM leaves the low-speed peripheral clocks gated but UART0's (tests/test004 HISTORY "No
output"); our console is UART1 (the BL616 shows it on /dev/ttyACM1). board_early_init_f() of the burn tool board
switches on the low-speed bus clock, UART1's bus clock and UART1's baud clock (ls_clken_cfg0 0x91100024, bits 0, 2
and 17, as RT-Smart's sysctl_clk.c) before the serial driver starts.

3. USB at high speed: U-Boot's dwc2 gadget start (drivers/usb/gadget/dwc2_udc_otg.c) takes the device off the bus
for 20 us before its own device appears. The host does not see so short a disconnect after the boot ROM's device, and
on the bench host the loader then came up at FULL speed, every time (kernel log 2026-12-20: "K230 USB Boot Device"
high-speed, 4 s later "USB download gadget" full-speed, "not running at top speed"; 34 of 34). Full speed is what
broke flashing (tests/test005 HISTORY 2026-12-20): 64-byte packets, so the flasher's transfers of whole 2112-byte
records carry no short packet and the loader gets the stream cut every 131072 bytes, in the middle of a record; and
the VM puts a full-speed device on another virtual hub, so the flasher, which waits for the loader on the ROM's port
path, sometimes never finds it. With 300 ms off the bus the loader enumerates at high speed on the ROM's port
(CONFIG_KBURN builds only): the whole flash 30 s instead of 75 s.
"""
import sys

path = sys.argv[1] + '/board/kendryte/common/board_common.c'
MARK = 'LEAKCAM: burn loader has no DDR'
s = open(path).read()
if MARK not in s:
    a = 'int dram_init(void)\n{\n    detect_ddr_size();\n\n    return 0;\n}\n'
    assert s.count(a) == 1, 'board_common.c changed, cannot patch dram_init'
    s = s.replace(a, 'int dram_init(void)\n{\n'
                     '#ifdef CONFIG_KBURN\n'
                     '    /* ' + MARK + ' (firmware/k230_board/uboot/burn_board.py): memory = the device\n'
                     '     * tree\'s /memory node, the SRAM */\n'
                     '    return fdtdec_setup_mem_size_base();\n'
                     '#else\n'
                     '    detect_ddr_size();\n\n    return 0;\n'
                     '#endif\n}\n')
    assert s.count('#include <env_internal.h>\n') == 1
    s = s.replace('#include <env_internal.h>\n', '#include <env_internal.h>\n#include <fdtdec.h>\n')
    open(path, 'w').write(s)

path = sys.argv[1] + '/board/kendryte/k230_burntool/board.c'
MARK = 'LEAKCAM: UART1 clocks'
s = open(path).read()
if MARK not in s:
    a = 'int board_early_init_f(void) {\n  return 0;\n}\n'
    assert s.count(a) == 1, 'k230_burntool/board.c changed, cannot patch board_early_init_f'
    s = s.replace(a, 'int board_early_init_f(void) {\n'
                     '  /* ' + MARK + ' on (firmware/k230_board/uboot/burn_board.py): the boot ROM leaves them gated;\n'
                     '   * ls_clken_cfg0: bit 0 the low-speed bus clock, bit 2 UART1 pclk, bit 17 UART1 clk */\n'
                     '  writel(readl((void *)0x91100024) | (1u << 0) | (1u << 2) | (1u << 17), (void *)0x91100024);\n'
                     '  return 0;\n}\n')
    open(path, 'w').write(s)

# 3. USB: a real disconnect before the loader's own device appears (see the docstring)
path = sys.argv[1] + '/drivers/usb/gadget/dwc2_udc_otg.c'
MARK = 'LEAKCAM: a disconnect the host sees'
s = open(path).read()
if MARK not in s:
    a = '\twritel(uTemp, &reg->dctl);\n\n\tudelay(20);\n'
    assert s.count(a) == 1, 'dwc2_udc_otg.c changed, cannot patch the soft disconnect'
    s = s.replace(a, '\twritel(uTemp, &reg->dctl);\n\n'
                     '#ifdef CONFIG_KBURN\n'
                     '\tmdelay(DISCONNECT_MS);\t/* ' + MARK + ' (firmware/k230_board/uboot/burn_board.py) */\n'
                     '#else\n'
                     '\tudelay(20);\n'
                     '#endif\n')
    s = s.replace('static void set_max_pktsize(struct dwc2_udc *dev, enum usb_device_speed speed);\n',
                  'static void set_max_pktsize(struct dwc2_udc *dev, enum usb_device_speed speed);\n'
                  '#define DISCONNECT_MS 300\n', 1)
    assert 'DISCONNECT_MS 300' in s
    open(path, 'w').write(s)

