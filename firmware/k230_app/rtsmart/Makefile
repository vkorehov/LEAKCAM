# leakcam, the K230 product program, as a k230_rtos_sdk application (RT-Smart user space).
# Installed by firmware/k230_board/install.sh: this folder -> src/applications/leakcam, the sources in ./src.
# The program goes into the kernel's ROMFS as /app/leakcam (DESIGN.md 5.3.7: inside the A/B slot, updated and rolled
# back with the kernel): rom_c.py turns it into app_canmv/leakcam_rom.c, and the SDK's top Makefile (install.sh) links
# the kernel again after this build. RTT_AUTO_EXEC_CMD starts /app/leakcam; nothing goes to /sdcard.
include ../mkenv.mk
include $(SDK_RTSMART_SRC_DIR)/libs/mk/toolchain_riscv64_musl.mk

#
# Two programs from three source folders (DESIGN.md 5.3.14): common/ (the cameras, the lit shot, the encoders, the
# link to the BL616, the uploads) with main/ = the normal image's program (leak check, pictures, focus session, the
# photographer net, the image update), or with video/ = the video image's (PROGRAM=video: only the video, plain C, no
# nncase runtime, alone in its ROMFS). Each builds on its own, in its own build folder. The SDK's top Makefile
# (install.sh) builds the video one first, links and packs the kernel with it, keeps that slot image, then the normal.
PROGRAM  ?= main
SRC_ROOT ?= $(if $(wildcard $(CURDIR)/src/common/shot.c),$(CURDIR)/src,$(realpath $(CURDIR)/..))
ROM_C    := $(SDK_RTSMART_SRC_DIR)/rtsmart/kernel/bsp/maix3/app_canmv/leakcam_rom.c
ifeq ($(PROGRAM),video)
APP      := video
BUILD    := $(SDK_APPS_BUILD_DIR)/leakcam_video
ROM_MORE :=
else
APP      := main
BUILD    := $(SDK_APPS_BUILD_DIR)/leakcam
ROM_MORE := photonet.kmodel=$(SRC_ROOT)/main/photonet.kmodel
endif
SRCS     := $(wildcard $(SRC_ROOT)/common/*.c $(SRC_ROOT)/$(APP)/*.c)
CXXSRCS  := $(wildcard $(SRC_ROOT)/$(APP)/*.cc)
PROG     := $(BUILD)/leakcam
OBJS     := $(patsubst $(SRC_ROOT)/%.c,$(BUILD)/%.o,$(SRCS))
CXXOBJS  := $(patsubst $(SRC_ROOT)/%.cc,$(BUILD)/%.o,$(CXXSRCS))
# the microphone's Opus (audio.c): libopus 1.5.2 (third_party/opus, BSD), float build, from its own source lists, as
# tests/firmware/k230_apps/rtsmart/Makefile (leakcam_stream, tests/test012)
OPUS_DIR := common/third_party/opus
include $(SRC_ROOT)/$(OPUS_DIR)/celt_sources.mk $(SRC_ROOT)/$(OPUS_DIR)/silk_sources.mk \
        $(SRC_ROOT)/$(OPUS_DIR)/opus_sources.mk
OPUS_SRC := $(addprefix $(OPUS_DIR)/,$(CELT_SOURCES) $(SILK_SOURCES) $(SILK_SOURCES_FLOAT) \
            $(OPUS_SOURCES) $(OPUS_SOURCES_FLOAT))
OPUS     := -DOPUS_BUILD -DUSE_ALLOCA -DHAVE_LRINTF -DHAVE_LRINT \
            $(addprefix -I$(SRC_ROOT)/$(OPUS_DIR)/,include celt silk silk/float)
OBJS     += $(addprefix $(BUILD)/,$(OPUS_SRC:.c=.o))

# the photographer net (photonet.cc, 2026-12-20): the nncase runtime, as tests/firmware/k230_apps/rtsmart/Makefile
# (tests/test013). Its libraries are kept apart: on the link line they come before MPP's, whose allocators they call
include $(SDK_RTSMART_SRC_DIR)/libs/mk/libnncase.mk
NNCASE_LDFLAGS := $(LIB_LDFLAGS)
NNCASE_CFLAGS  := $(LIB_CFLAGS)
LIB_LDFLAGS :=
LIB_CFLAGS  :=
# the cameras (vicap_cap.c, 2026-11-12): MPP's headers and libraries, as tests/firmware/k230_apps/rtsmart/Makefile
include $(SDK_RTSMART_SRC_DIR)/libs/mk/libmpp.mk
# a program without C++ (the video image's) links as C and without the nncase runtime
ifeq ($(CXXOBJS),)
NNCASE_LDFLAGS :=
LINK     = $(CC)
else
LINK     = $(CXX)
endif

CFLAGS   := -march=rv64imafdcv -mabi=lp64d -mcmodel=medany -Os -std=gnu11 -I$(SRC_ROOT)/$(APP) -I$(SRC_ROOT)/common -I$(SRC_ROOT)
CFLAGS   += $(LIB_CFLAGS) -I$(SDK_SRC_ROOT_DIR)/include -include "generated/autoconf.h"
CFLAGS   += -Wall -Wextra -ffunction-sections -fdata-sections
CXXFLAGS := $(filter-out -std=gnu11,$(CFLAGS)) $(NNCASE_CFLAGS) -std=c++20 -Wno-multichar   # nncase model.h
LDFLAGS  := -T $(SDK_RTSMART_SRC_DIR)/libs/mk/link.lds --static -Wl,--gc-sections $(LIB_LDFLAGS)
# the raw frames packed (rawpack.c, firmware/VIDEO.txt): the ISP library's register writes through our wrappers; the
# map for reading the program's addresses
LDFLAGS  += -Wl,--wrap=CamerIcIspWbSetGains -Wl,--wrap=CamerIcIspSetCrossTalkCoefficients -Wl,--wrap=CamerIcIspSetCrossTalkOffset -Wl,--wrap=VirtualHalWriteReg -Wl,--wrap=SwitchUpdateCommonRegister -Wl,--wrap=VsiCamDeviceGetBufferSize
comma    := ,
# every allocation fails fast (alloc.c, 2026-11-19): ours, Canaan's libraries' and libc's own
LDFLAGS  += $(addprefix -Wl$(comma)--wrap=,malloc calloc realloc memalign aligned_alloc posix_memalign kd_mpi_sys_mmap kd_mpi_sys_mmap_cached kd_mpi_sys_mmz_alloc kd_mpi_sys_mmz_alloc_cached kd_mpi_vb_create_pool)
LDFLAGS  += -Wl,-Map=$(BUILD)/leakcam.map
.DEFAULT_GOAL := all
# ... and libisp's local VIHalWriteReg replaced (rawpack.c): a copy of libisp.a with it weak + global, found first
ISP_LIB  := $(firstword $(wildcard $(addsuffix /libisp.a,$(lib_mpp_lib_dir))))
PATCHED  := $(BUILD)/patched
LDFLAGS  := -L$(PATCHED) $(LDFLAGS)

$(PATCHED)/libisp.a: $(ISP_LIB) $(CURDIR)/Makefile
	@mkdir -p $(PATCHED)/obj
	cp $< $@
	cd $(PATCHED)/obj && $(AR) x $< isp_mcm.o && \
	  $(OBJCOPY) --globalize-symbol=VIHalWriteReg isp_mcm.o && \
	  $(OBJCOPY) --weaken-symbol=VIHalWriteReg isp_mcm.o && \
	  $(AR) r $@ isp_mcm.o

.PHONY: all clean distclean rom
all: rom
	@$(ECHO) [BUILD] applications leakcam \($(PROGRAM)\) done.

# written every time: the two images' programs share this one file, so its date says nothing (rom_c.py leaves files
# with the same content alone, and the kernel is linked again only when they changed)
rom: $(PROG) $(CURDIR)/rom_c.py $(foreach m,$(ROM_MORE),$(lastword $(subst =, ,$(m))))
	$(Q)python3 $(CURDIR)/rom_c.py $(PROG) $(ROM_C) $(ROM_MORE)

$(PROG): $(OBJS) $(CXXOBJS) $(PATCHED)/libisp.a
	@echo "[LD] $@"
	@mkdir -p $(dir $@)
	$(Q)$(LINK) $(CFLAGS) $(OBJS) $(CXXOBJS) $(filter-out $(LIB_LDFLAGS),$(LDFLAGS)) $(NNCASE_LDFLAGS) $(LIB_LDFLAGS) -lm -o $@
	$(Q)$(STRIP) $@

$(BUILD)/$(OPUS_DIR)/%.o: $(SRC_ROOT)/$(OPUS_DIR)/%.c
	@mkdir -p $(dir $@)
	$(Q)$(CC) $(CFLAGS) $(OPUS) -w -c $< -o $@

$(BUILD)/%.o: $(SRC_ROOT)/%.cc
	@mkdir -p $(dir $@)
	$(Q)$(CXX) $(CXXFLAGS) -c $< -o $@

$(BUILD)/%.o: $(SRC_ROOT)/%.c
	@mkdir -p $(dir $@)
	$(Q)$(CC) $(CFLAGS) -I$(SRC_ROOT)/$(OPUS_DIR)/include -c $< -o $@

clean:
	$(Q)rm -rf $(BUILD)
	$(Q)python3 $(CURDIR)/rom_c.py - $(ROM_C)
	$(Q)rm -rf $(SDK_APPS_BUILD_DIR)/leakcam_video

distclean: clean
