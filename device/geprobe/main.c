// SPDX-License-Identifier: GPL-3.0-or-later
// Measures the PSP graphics engine (GE) of the console this runs on: how much video memory it has, how
// fast it fills 480x272 and 960x544, and whether a 960x544 picture drawn by the GE reaches the screen of
// Adrenaline (its DRAW_NATIVE switch, as GePatch used). Results go to one log file:
// ms0:/PSP/GAME/GEPROBE/result.txt, one line per test, written after each test, so that a hang names the
// test. Nothing else is written. Every step has a time limit; the video memory size and the display switch
// are put back at the end.
#include <pspctrl.h>
#include <pspdisplay.h>
#include <pspdmac.h>
#include <pspge.h>
#include <pspgu.h>
#include <pspkernel.h>
#include <psppower.h>
#include <kubridge.h>
#include <systemctrl.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

PSP_MODULE_INFO("GeBenchGeProbe", 0, 1, 0);
PSP_MAIN_THREAD_ATTR(THREAD_ATTR_USER | THREAD_ATTR_VFPU);

#define LOG "ms0:/PSP/GAME/GEPROBE/result.txt"
// The numbers of these two exports differ between firmwares; Adrenaline knows the last of each as well.
static const unsigned set_size_ids[] = {0x5BAA5439, 0x1F226BA9, 0xD8633888}; // sceGeEdramSetSize
static const unsigned get_hw_ids[] = {0xC576E897, 0x244A3948, 0x547EC5F0};   // sceGeEdramGetHwSize
#define NATIVE_SWITCH 0xABCDEF00u // Adrenaline: draw NATIVE_PICTURE instead of the PSP's screen
#define NATIVE_PICTURE 0xAA400000u

typedef struct { unsigned short u, v; short x, y, z; } TexVertex;
typedef struct { short x, y, z; } FlatVertex;

static unsigned __attribute__((aligned(64))) list[64 * 1024];
static unsigned char __attribute__((aligned(64))) texture8[256 * 256];
static unsigned __attribute__((aligned(64))) texture32[256 * 256];
static unsigned __attribute__((aligned(64))) palette[256];
static unsigned char __attribute__((aligned(64))) copy[960 * 544 * 2];
static unsigned __attribute__((aligned(64))) words[50000];
static unsigned set_size, get_hw;

static void line(const char *format, ...) {
    char text[256];
    va_list args;
    va_start(args, format);
    int n = vsnprintf(text, sizeof(text) - 1, format, args);
    va_end(args);
    if (n > (int)sizeof(text) - 2) n = sizeof(text) - 2;
    text[n++] = '\n';
    int fd = sceIoOpen(LOG, PSP_O_WRONLY | PSP_O_CREAT | PSP_O_APPEND, 0777);
    if (fd >= 0) {
        sceIoWrite(fd, text, n);
        sceIoClose(fd);
    }
}

static int kernel(void *function, unsigned a, unsigned b, unsigned c) {
    struct KernelCallArg args;
    memset(&args, 0, sizeof(args));
    args.arg1 = a;
    args.arg2 = b;
    args.arg3 = c;
    int rc = kuKernelCall(function, &args);
    return rc < 0 ? rc : (int)args.ret1;
}

static unsigned find(const unsigned ids[3]) {
    unsigned function = 0;
    for (int i = 0; i < 3 && !function; i++)
        function = sctrlHENFindFunction("sceGE_Manager", "sceGe_driver", ids[i]);
    return function;
}

static int poke(unsigned address, unsigned value) {
    *(volatile unsigned *)address = value;
    return 0;
}

static int read_word(unsigned address) { return *(volatile unsigned *)address; }

static int copy_words(unsigned to, unsigned from, unsigned count) {
    volatile unsigned *out = (volatile unsigned *)to;
    const unsigned *in = (const unsigned *)from;
    while (count--) *out++ = *in++;
    return 0;
}

// Runs the finished list and gives its time in microseconds, or -1 after a second.
static int run(void) {
    sceKernelDcacheWritebackInvalidateAll();
    unsigned start = sceKernelGetSystemTimeLow();
    int id = sceGeListEnQueue(list, NULL, -1, NULL);
    if (id < 0) return id;
    while (sceGeListSync(id, 1) != 0)
        if (sceKernelGetSystemTimeLow() - start > 1000000) {
            sceGeBreak(1, NULL);
            return -1;
        }
    return sceKernelGetSystemTimeLow() - start;
}

static void begin(unsigned target, int format, int stride, int width, int height, unsigned depth) {
    sceGuStart(GU_SEND, list);
    sceGuDrawBufferList(format, (void *)target, stride);
    sceGuDepthBuffer((void *)depth, stride);
    sceGuOffset(0, 0);
    sceGuScissor(0, 0, width, height);
    sceGuEnable(GU_SCISSOR_TEST);
    sceGuDisable(GU_DEPTH_TEST);
    sceGuDepthMask(1);
    sceGuDisable(GU_BLEND);
    sceGuDisable(GU_TEXTURE_2D);
    sceGuDisable(GU_ALPHA_TEST);
    sceGuDisable(GU_FOG);
    sceGuDisable(GU_DITHER);
    sceGuDisable(GU_CULL_FACE);
    sceGuShadeModel(GU_SMOOTH);
    // region: the SDK sets it for the display's size only
    sceGuSendCommandi(21, 0);
    sceGuSendCommandi(22, ((height - 1) << 10) | (width - 1));
}

// One layer of the whole target in triangles of 64x64 corners (2,048 pixels).
static void layer(int width, int height, int textured, int z, int texels_shift) {
    for (int y = 0; y < height; y += 64) {
        int columns = (width + 63) / 64 + 1;
        int bottom = y + 64 < height ? y + 64 : height;
        if (textured) {
            TexVertex *v = sceGuGetMemory(columns * 2 * sizeof(TexVertex));
            for (int i = 0; i < columns; i++) {
                int x = i * 64 < width ? i * 64 : width;
                v[2 * i] = (TexVertex){x >> texels_shift, y >> texels_shift, x, y, z};
                v[2 * i + 1] = (TexVertex){x >> texels_shift, bottom >> texels_shift, x, bottom, z};
            }
            sceGuDrawArray(GU_TRIANGLE_STRIP, GU_TEXTURE_16BIT | GU_VERTEX_16BIT | GU_TRANSFORM_2D, columns * 2, 0, v);
        } else {
            FlatVertex *v = sceGuGetMemory(columns * 2 * sizeof(FlatVertex));
            for (int i = 0; i < columns; i++) {
                int x = i * 64 < width ? i * 64 : width;
                v[2 * i] = (FlatVertex){x, y, z};
                v[2 * i + 1] = (FlatVertex){x, bottom, z};
            }
            sceGuDrawArray(GU_TRIANGLE_STRIP, GU_VERTEX_16BIT | GU_TRANSFORM_2D, columns * 2, 0, v);
        }
    }
}

static void use_texture(int bits) {
    sceGuEnable(GU_TEXTURE_2D);
    if (bits == 8) {
        sceGuClutMode(GU_PSM_8888, 0, 0xff, 0);
        sceGuClutLoad(32, palette);
        sceGuTexMode(GU_PSM_T8, 0, 0, 1);
        sceGuTexImage(0, 256, 256, 256, texture8);
    } else {
        sceGuTexMode(GU_PSM_8888, 0, 0, 1);
        sceGuTexImage(0, 256, 256, 256, texture32);
    }
    sceGuTexFunc(GU_TFX_MODULATE, GU_TCC_RGBA);
    sceGuTexFilter(GU_LINEAR, GU_LINEAR);
    sceGuTexWrap(GU_REPEAT, GU_REPEAT);
}

#define LAYERS 8
static void fill(const char *name, int large, int format, int bits, int mixed) {
    int width = large ? 960 : 480, height = large ? 544 : 272, stride = large ? 960 : 512;
    unsigned depth = large ? 0x100000 : 0x110000;
    if (large && format == GU_PSM_8888) mixed = 0; // its colour alone takes 2 MB
    int best = 0x7fffffff;
    for (int turn = 0; turn < 3; turn++) {
        begin(0, format, stride, width, height, depth);
        sceGuColor(0xff80c0ff);
        if (bits) use_texture(bits);
        if (mixed) {
            sceGuEnable(GU_BLEND);
            sceGuBlendFunc(GU_ADD, GU_SRC_ALPHA, GU_ONE_MINUS_SRC_ALPHA, 0, 0);
            sceGuEnable(GU_DEPTH_TEST);
            sceGuDepthFunc(GU_ALWAYS);
            sceGuDepthMask(0);
        }
        for (int i = 0; i < LAYERS; i++) layer(width, height, bits, 1000 + i, large);
        sceGuFinish();
        int us = run();
        if (us < 0) {
            line("FILL %s %dx%d failed %d", name, width, height, us);
            return;
        }
        if (us < best) best = us;
    }
    line("FILL %s %dx%d us_per_layer=%d mpixel_s=%d", name, width, height, best / LAYERS,
         (int)((long long)width * height * LAYERS / best));
}

static void vertices(void) {
    // Outside the list: the next list is written over the memory of the last one.
    static FlatVertex __attribute__((aligned(64))) small[4];
    // 16 strips of 4,000 corners: triangles of 2 pixels
    begin(0, GU_PSM_5650, 512, 480, 272, 0x110000);
    sceGuColor(0xffffffff);
    FlatVertex *v = sceGuGetMemory(4000 * sizeof(FlatVertex));
    for (int i = 0; i < 4000; i++) v[i] = (FlatVertex){(i / 2) % 470, (i & 1) * 2 + 20, 0};
    for (int i = 0; i < 16; i++)
        sceGuDrawArray(GU_TRIANGLE_STRIP, GU_VERTEX_16BIT | GU_TRANSFORM_2D, 4000, 0, v);
    sceGuFinish();
    int us = run();
    line("VERTICES 64000 us=%d per_second=%d", us, us > 0 ? (int)(64000LL * 1000000 / us) : 0);
    for (int i = 0; i < 4; i++) small[i] = (FlatVertex){i / 2, (i & 1) * 2 + 20, 0};
    begin(0, GU_PSM_5650, 512, 480, 272, 0x110000);
    for (int i = 0; i < 4000; i++) {
        sceGuColor(0xff000000 | i);
        sceGuDrawArray(GU_TRIANGLE_STRIP, GU_VERTEX_16BIT | GU_TRANSFORM_2D, 4, 0, small);
    }
    sceGuFinish();
    line("DRAWS 4000 us=%d", run());
}

static unsigned peek(unsigned address) { return kernel(read_word, 0x44000000 | address, 0, 0); }

// Every word of the lower 2 MB holds its own address. A few other words are written at one of the four
// places where a PSP with 2 MB shows the same memory, and the whole lower 2 MB searched for changes. Two of
// the places move the words about, as the depth buffer is stored, so looking at the same offsets only would
// take a mirror for memory of its own.
#define ECHOES 4
static const unsigned echo_offsets[ECHOES] = {0, 0x40, 0x600, 0x1ffff0};
static struct { int bad, kept, changed; int at[ECHOES]; } echo;
static int find_echoes(unsigned place) {
    volatile unsigned *low = (volatile unsigned *)0x44000000, *high = (volatile unsigned *)place;
    echo.bad = echo.kept = echo.changed = 0;
    for (unsigned i = 0; i < 0x200000 / 4; i++) low[i] = 0x04000000 + i * 4;
    for (unsigned i = 0; i < 0x200000 / 4; i++) echo.bad += low[i] != 0x04000000 + i * 4;
    for (int i = 0; i < ECHOES; i++) high[echo_offsets[i] / 4] = 0x5AC30000 + i;
    for (int i = 0; i < ECHOES; i++) {
        echo.kept += high[echo_offsets[i] / 4] == 0x5AC30000u + i;
        echo.at[i] = -1;
    }
    for (unsigned i = 0; i < 0x200000 / 4; i++) {
        unsigned word = low[i];
        if (word == 0x04000000 + i * 4) continue;
        echo.changed++;
        if (word - 0x5AC30000u < ECHOES) echo.at[word - 0x5AC30000u] = i * 4;
    }
    return 0;
}

// Whether 0x04200000 is memory of its own.
static int mirrors(const char *size) {
    int own = 0;
    for (unsigned place = 0x44200000; place <= 0x44600000; place += 0x200000) {
        line("MIRROR size=%s place=%08x starting", size, place & 0x0fffffff);
        int rc = kernel(find_echoes, place, 0, 0);
        line("MIRROR size=%s place=%08x rc=%d bad=%d kept=%d changed=%d 0>%x 40>%x 600>%x 1ffff0>%x (ffffffff: nowhere)", size,
             place & 0x0fffffff, rc, echo.bad, echo.kept, echo.changed, echo.at[0], echo.at[1], echo.at[2], echo.at[3]);
        if (place == 0x44200000) own = rc == 0 && echo.bad == 0 && echo.kept == ECHOES && echo.changed == 0;
    }
    line("MIRROR size=%s own=%d", size, own);
    return own;
}

// The upper half of 4 MB: can the GE draw there without touching the lower half?
static void upper(void) {
    if (!mirrors("4MB")) return;
    for (int part = 0; part < 2; part++) {
        begin(part * 0x200000, GU_PSM_5650, 960, 960, 544, 0x300000);
        sceGuColor(part ? 0xff00ff00 : 0xff0000ff);
        if (part) {
            sceGuEnable(GU_DEPTH_TEST);
            sceGuDepthFunc(GU_ALWAYS);
            sceGuDepthMask(0);
        }
        layer(960, 544, 0, 0x1234, 1);
        sceGuFinish();
        line("DRAW at=%06x us=%d", part * 0x200000, run());
    }
    unsigned last = (543 * 960 + 958) * 2;
    line("PIXELS low=%08x,%08x high=%08x,%08x depth_raw=%08x (want 001f001f twice, 07e007e0 twice)", peek(0), peek(last),
         peek(0x200000), peek(0x200000 + last), peek(0x300000));
}

static void copies(unsigned from) {
    sceKernelDcacheWritebackInvalidateAll();
    unsigned start = sceKernelGetSystemTimeLow();
    int rc = sceDmacMemcpy(copy, (void *)from, sizeof(copy));
    line("COPY dma bytes=%d us=%d rc=%d", (int)sizeof(copy), (int)(sceKernelGetSystemTimeLow() - start), rc);
    sceGuStart(GU_SEND, list);
    // both halves, as a transfer is at most 1,023 pixels wide and has its corner in 10 bits
    sceGuCopyImage(GU_PSM_5650, 0, 0, 960, 272, 960, (void *)from, 0, 0, 960, copy);
    sceGuCopyImage(GU_PSM_5650, 0, 272, 960, 272, 960, (void *)from, 0, 272, 960, copy);
    sceGuFinish();
    line("COPY ge bytes=%d us=%d", (int)sizeof(copy), run());
}

// Reading a display list as the plugin would have to: every word, a switch on its command.
static void walk(void) {
    for (int i = 0; i < 50000; i++) words[i] = ((i * 37 & 0x7f) << 24) | i;
    for (int turn = 0; turn < 2; turn++) {
        sceKernelDcacheWritebackInvalidateAll();
        static unsigned state[256];
        unsigned found = 0, start = sceKernelGetSystemTimeLow();
        for (const unsigned *p = words, *end = words + 50000; p < end; p++) {
            unsigned word = *p;
            state[word >> 24] = word;
            switch (word >> 24) {
            case 0x04: found += word & 0xffff; break;
            case 0x08: case 0x0a: case 0x0b: case 0x0c: found ^= word; break;
            case 0x12: found += state[0x10]; break;
            case 0x9c: case 0x9d: case 0x42: case 0x43: found += 3; break;
            }
        }
        line("WALK words=50000 us=%d (%u)", (int)(sceKernelGetSystemTimeLow() - start), found & 1);
    }
}

// A pattern that only a true 960x544 picture shows: single pixel lines, drawn by the GE.
static void show(unsigned at) {
    begin(at, GU_PSM_5650, 960, 960, 544, 0x100000);
    sceGuColor(0xff402000);
    layer(960, 544, 0, 0, 1);
    sceGuColor(0xffffffff);
    for (int i = 0; i < 64; i++) {
        FlatVertex *v = sceGuGetMemory(4 * sizeof(FlatVertex));
        v[0] = (FlatVertex){100 + 2 * i, 100, 0};
        v[1] = (FlatVertex){101 + 2 * i, 228, 0};
        v[2] = (FlatVertex){300, 100 + 2 * i, 0};
        v[3] = (FlatVertex){428, 101 + 2 * i, 0};
        sceGuDrawArray(GU_SPRITES, GU_VERTEX_16BIT | GU_TRANSFORM_2D, 4, 0, v);
    }
    FlatVertex *t = sceGuGetMemory(3 * sizeof(FlatVertex));
    t[0] = (FlatVertex){480, 40, 0};
    t[1] = (FlatVertex){940, 300, 0};
    t[2] = (FlatVertex){500, 520, 0};
    sceGuColor(0xff00c0ff);
    sceGuDrawArray(GU_TRIANGLES, GU_VERTEX_16BIT | GU_TRANSFORM_2D, 3, 0, t);
    sceGuFinish();
    int us = run();
    sceKernelDcacheWritebackInvalidateAll();
    sceDmacMemcpy(copy, (void *)(0x04000000 | at), sizeof(copy));
    sceKernelDcacheWritebackInvalidateAll();
    const unsigned short *pixels = (const unsigned short *)copy;
    line("PICTURE corner=%04x,%04x line=%04x,%04x triangle=%04x (want 4100,4100 ffff,4100 061f)", pixels[0],
         pixels[543 * 960 + 959], pixels[150 * 960 + 102], pixels[150 * 960 + 103], pixels[290 * 960 + 700]);
    line("SHOW drawn us=%d, switching Adrenaline to the 960x544 picture for 10 s", us);
    int rc = kernel(copy_words, NATIVE_PICTURE, (unsigned)copy, sizeof(copy) / 4);
    if (rc == 0) rc = kernel(poke, NATIVE_SWITCH, 1, 0);
    sceKernelDelayThread(10 * 1000000);
    line("SHOW switched back rc=%d,%d", rc, kernel(poke, NATIVE_SWITCH, 0, 0));
}

int main(void) {
    sceIoRemove(LOG);
    line("GEPROBE 2 cpu=%d bus=%d model=%d edram=%x", scePowerGetCpuClockFrequencyInt(),
         scePowerGetBusClockFrequencyInt(), kuKernelGetModel(), sceGeEdramGetSize());
    for (int i = 0; i < 65536; i++) {
        texture8[i] = i * 7 ^ (i >> 8) * 13;
        texture32[i] = 0x80000000 | i * 2654435761u >> 8;
    }
    for (int i = 0; i < 256; i++) palette[i] = 0x80000000 | i * 0x010203;
    sceGuInit();
    sceGuDisplay(GU_TRUE);
    scePowerSetClockFrequency(333, 333, 166);
    line("CLOCK cpu=%d bus=%d", scePowerGetCpuClockFrequencyInt(), scePowerGetBusClockFrequencyInt());

    for (int large = 0; large < 2; large++) {
        fill("565 flat", large, GU_PSM_5650, 0, 0);
        fill("565 flat blend+depth", large, GU_PSM_5650, 0, 1);
        fill("565 t8", large, GU_PSM_5650, 8, 0);
        fill("565 t8 blend+depth", large, GU_PSM_5650, 8, 1);
        fill("565 t32", large, GU_PSM_5650, 32, 0);
        fill("8888 flat", large, GU_PSM_8888, 0, 0);
        fill("8888 t8", large, GU_PSM_8888, 8, 0);
    }
    vertices();
    walk();
    copies(0x04000000);

    mirrors("2MB");
    get_hw = find(get_hw_ids);
    set_size = find(set_size_ids);
    line("SIZE functions hw=%08x set=%08x", get_hw, set_size);
    if (get_hw) line("SIZE hardware=%x", kernel((void *)get_hw, 0, 0, 0));
    if (set_size) {
        line("SIZE asking for 4 MB");
        int rc = kernel((void *)set_size, 0x400000, 0, 0);
        line("SIZE set rc=%x now=%x", rc, sceGeEdramGetSize());
        if (sceGeEdramGetSize() == 0x400000) upper();
        rc = kernel((void *)set_size, 0x200000, 0, 0);
        line("SIZE put back rc=%x now=%x", rc, sceGeEdramGetSize());
    }
    show(0);
    line("DONE");
    sceKernelExitGame();
    return 0;
}
