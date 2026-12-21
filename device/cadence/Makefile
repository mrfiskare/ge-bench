TARGET = gebench_cadence
OBJS = main.o
CFLAGS = -O2 -G0 -Wall -Wextra -Werror
LDFLAGS = -nostartfiles
LIBS = -lpspdisplay -lpspctrl -lpspge
BUILD_PRX = 1
PRX_EXPORTS = ../exports.exp
PSPSDK = $(shell psp-config --pspsdk-path)
include $(PSPSDK)/lib/build.mak
