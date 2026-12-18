TARGET = gebench_scene
OBJS = main.o
CFLAGS = -O2 -G0 -Wall -Werror
LIBS = -lpspgum_vfpu -lpspgu -lpspvfpu -lpsppower -lm
EXTRA_TARGETS = EBOOT.PBP
PSP_EBOOT_TITLE = ge-bench scene
PSPSDK = $(shell psp-config --pspsdk-path)
include $(PSPSDK)/lib/build.mak
