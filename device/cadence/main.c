/* SPDX-License-Identifier: GPL-3.0-or-later */
/* A stock PSP output sampler. No hooks, frame retention, or changes to game settings. */
#include <pspkernel.h>
#include <pspctrl.h>
#include <pspdisplay.h>
#include <pspge.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

PSP_MODULE_INFO("GeBenchCadence", 0, 1, 0);

#define PREFIX "ms0:/seplugins/gebench-cadence."
#define LIMIT 768
static SceUID worker = -1;

struct sample {
    uint32_t us, vcount, cost;
    int changed;
};
static struct sample samples[LIMIT];

static int save(const char *file, const char *line, int flags) {
    SceUID fd = sceIoOpen(file, PSP_O_WRONLY | PSP_O_CREAT | flags, 0666);
    if (fd < 0) return 0;
    int len = strlen(line);
    int ok = sceIoWrite(fd, line, len) == len;
    return sceIoClose(fd) >= 0 && ok;
}

static int picture(uint32_t *hash) {
    void *base = NULL;
    int pitch = 0, format = -1;
    if (sceDisplayGetFrameBuf(&base, &pitch, &format, PSP_DISPLAY_SETBUF_IMMEDIATE) < 0
        || !base || pitch < 480 || pitch > 2048 || format < 0 || format > 3) return 0;
    unsigned bpp = format == PSP_DISPLAY_PIXEL_FORMAT_8888 ? 4 : 2;
    uintptr_t addr = (uintptr_t)base & 0x1fffffff;
    uintptr_t first = (uintptr_t)sceGeEdramGetAddr() & 0x1fffffff;
    unsigned size = sceGeEdramGetSize();
    unsigned span = (271 * pitch + 480) * bpp;
    if (addr < first || span > size || addr - first > size - span || addr % bpp) return 0;
    /* One stable grid: 15 x 16 reads, no alpha or framebuffer identity in the result. */
    uintptr_t uncached = addr | 0x40000000;
    uint32_t h = 2166136261u;
    for (unsigned y = 8; y < 272; y += 17) {
        for (unsigned x = 16; x < 480; x += 32) {
            unsigned i = y * pitch + x;
            uint32_t color = bpp == 4 ? ((volatile uint32_t *)uncached)[i] & 0xffffff
                : ((volatile uint16_t *)uncached)[i] & (format == 1 ? 0x7fff : format == 2 ? 0x0fff : 0xffff);
            h = (h ^ color) * 16777619u;
        }
    }
    *hash = h;
    return 1;
}

static int held(char mode) {
    SceCtrlData pad;
    if (sceCtrlPeekBufferPositive(&pad, 1) != 1) return -1;
    return mode == 'y' ? pad.Ly >= 224 : !!(pad.Buttons & PSP_CTRL_CROSS);
}

static void measure(const char *token, char mode) {
    char line[128];
    snprintf(line, sizeof(line), "pc1\tready\t%s\t%c\n", token, mode);
    if (!save(PREFIX "ready", line, PSP_O_TRUNC)) return;
    unsigned long long deadline = sceKernelGetSystemTimeWide() + 20000000;
    unsigned long long start = 0;
    unsigned n = 0, neutral = 0;
    uint32_t prev = 0, end = 0, last_v = 0;
    int reason = 1;
    for (;;) {
        if (sceDisplayWaitVblankStart() < 0) break;
        unsigned long long now = sceKernelGetSystemTimeWide();
        int down = held(mode);
        if (down < 0) break;
        if (!start) {
            if (now >= deadline) break;
            if (!down) neutral = 1;
            if (!down || !neutral) continue;
            start = now;
        }
        end = now - start;
        last_v = sceDisplayGetVcount();
        if (!down) { reason = 0; break; }
        if (n >= LIMIT || end > 11000000) break;
        struct sample *s = &samples[n];
        s->us = end;
        s->vcount = last_v;
        uint32_t current;
        if (!picture(&current)) break;
        s->changed = n == 0 ? -1 : current != prev;
        prev = current;
        s->cost = sceKernelGetSystemTimeWide() - now;
        ++n;
    }
    /* Open and export only after sampling stops. An absent trailer is incomplete. */
    SceUID fd = sceIoOpen(PREFIX "tsv", PSP_O_WRONLY | PSP_O_CREAT | PSP_O_TRUNC, 0666);
    if (fd < 0) return;
    int len = snprintf(line, sizeof(line), "pc1\tstart\t%s\t%c\n", token, mode);
    int ok = sceIoWrite(fd, line, len) == len;
    for (unsigned i = 0; ok && i < n; ++i) {
        struct sample *s = &samples[i];
        len = snprintf(line, sizeof(line), "pc1\ts\t%u\t%u\t%d\t%u\n",
                       (unsigned)s->us, (unsigned)s->vcount, s->changed, (unsigned)s->cost);
        ok = sceIoWrite(fd, line, len) == len;
    }
    if (ok) {
        len = snprintf(line, sizeof(line), "pc1\tend\t%u\t%u\t%u\t%d\n", n, (unsigned)end, (unsigned)last_v, reason);
        sceIoWrite(fd, line, len);
    }
    sceIoClose(fd);
}

/* Newer PSPDEV releases pull abort() in with snprintf, and kernel libraries bring no _exit(). Never called. */
__attribute__((weak, noreturn)) void _exit(int status) {
    for (;;) sceKernelExitDeleteThread(status);
}

static int run(SceSize args, void *arg) {
    (void)args;
    (void)arg;
    char token[17] = {0}, line[24], mode;
    for (;;) {
        SceUID fd = sceIoOpen(PREFIX "arm", PSP_O_RDONLY, 0);
        if (fd >= 0) {
            int n = sceIoRead(fd, line, sizeof(line));
            sceIoClose(fd);
            if (n == 19 && line[16] == ' ' && line[18] == '\n' &&
                (line[17] == 'y' || line[17] == 'x') && memcmp(line, token, 16)) {
                memcpy(token, line, 16);
                mode = line[17];
                measure(token, mode);
            }
        }
        if (sceKernelDelayThread(250000) < 0) return 1;
    }
}

int module_start(SceSize args, void *arg) {
    (void)args;
    (void)arg;
    worker = sceKernelCreateThread("GeBenchCadence", run, 0x38, 0x2000, PSP_THREAD_ATTR_USER, NULL);
    if (worker < 0) return 1;
    if (sceKernelStartThread(worker, 0, NULL) < 0) {
        sceKernelDeleteThread(worker);
        worker = -1;
        return 1;
    }
    return 0;
}

int module_stop(SceSize args, void *arg) {
    (void)args;
    (void)arg;
    if (worker >= 0) sceKernelTerminateDeleteThread(worker);
    return 0;
}
