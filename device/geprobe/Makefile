TARGET = gebench_geprobe
OBJS = main.o
CFLAGS = -O2 -G0 -Wall -Werror
LIBS = -lpspgu -lpspge -lpspdisplay -lpspctrl -lpsppower -lpspdmac -lpspsystemctrl_user -lpspkubridge
PSP_LARGE_MEMORY = 0
EXTRA_TARGETS = EBOOT.PBP
PSP_EBOOT_TITLE = ge-bench GE probe
PSPSDK = $(shell psp-config --pspsdk-path)
include $(PSPSDK)/lib/build.mak
