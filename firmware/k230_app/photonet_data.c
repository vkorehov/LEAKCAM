/* photonet.kmodel (firmware/k230_nn/compile_photographer.py) inside the program: the program lives in the kernel's
 * ROMFS and nothing goes to /sdcard (rtsmart/Makefile), so the net is updated and rolled back with it */
#include "photonet.h"

__asm__(".section .rodata.photonet_kmodel,\"a\"\n"
        ".balign 16\n"
        ".global photonet_kmodel\n"
        "photonet_kmodel:\n"
        ".incbin \"photonet.kmodel\"\n"
        ".global photonet_kmodel_end\n"
        "photonet_kmodel_end:\n"
        ".previous\n");
