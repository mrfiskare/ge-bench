TARGET = gebench_boot
OBJS = main.o
CFLAGS = -O2 -G0 -Wall -Werror
LIBS = -lpspsystemctrl_kernel
BUILD_PRX = 1
PRX_EXPORTS = exports.exp
USE_KERNEL_LIBS = 1
PSPSDK = $(shell psp-config --pspsdk-path)
include $(PSPSDK)/lib/build.mak
