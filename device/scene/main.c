// SPDX-License-Identifier: GPL-3.0-or-later
// Deterministic PSP scenes for NativeRes recordings. SCENE names one of:
//   fps60 fps30 fps20  16 spinning textured cubes at a fixed rate
//   mixed              5 seconds each at 60, 30 and 20 fps, repeating
//   fallback           5 seconds drawn by the GE, then 5 by the CPU, repeating
//   heavy              64 cubes, one draw each, as fast as the limit of 60 fps allows
// With " observe" after the name the scene times itself from second 31 to 51 and reports that, so
// builds without a recorder can be compared: frames, vblanks and the mean time to draw one frame.
// Every frame depends only on its number. No storage access while a recording can run.
#include <pspdisplay.h>
#include <pspge.h>
#include <pspgu.h>
#include <pspgum.h>
#include <pspkernel.h>
#include <psppower.h>
#include <stdio.h>
#include <string.h>

int sceKernelPowerTick(int type); // in libpspuser, but not in the SDK headers

PSP_MODULE_INFO("GeBenchScene", 0, 1, 0);
PSP_MAIN_THREAD_ATTR(THREAD_ATTR_USER | THREAD_ATTR_VFPU);

#define DIR "ms0:/PSP/GAME/GEBENCH/"
#define FRAME_BYTES (512 * 272 * 4)

typedef struct { float u, v; unsigned color; float x, y, z; } Vertex;

static unsigned __attribute__((aligned(16))) list[256 * 1024];
static unsigned __attribute__((aligned(16))) texture[64 * 64];
static Vertex __attribute__((aligned(16))) cube[36];

static void write_log(const char *text, int flags) {
    int fd = sceIoOpen(DIR "scene.log", PSP_O_WRONLY | PSP_O_CREAT | flags, 0777);
    if (fd >= 0) {
        sceIoWrite(fd, text, strlen(text));
        sceIoClose(fd);
    }
}

static void build(void) {
    static const signed char corner[6][2] = {{0, 0}, {1, 0}, {1, 1}, {0, 0}, {1, 1}, {0, 1}};
    static const unsigned shade[6] = {0xffffffff, 0xffc0c0c0, 0xff80c0ff, 0xffc080ff, 0xff80ffc0, 0xffffc080};
    for (int i = 0; i < 64 * 64; i++)
        texture[i] = ((i ^ (i >> 6)) & 8) ? 0xffffffff : 0xff404040;
    for (int face = 0; face < 6; face++)
        for (int i = 0; i < 6; i++) {
            float a = corner[i][0] * 2 - 1, b = corner[i][1] * 2 - 1, c = face & 1 ? 1 : -1;
            float p[3];
            p[face / 2] = c;
            p[(face / 2 + 1) % 3] = a;
            p[(face / 2 + 2) % 3] = b;
            cube[face * 6 + i] = (Vertex){corner[i][0], corner[i][1], shade[face], p[0], p[1], p[2]};
        }
    sceKernelDcacheWritebackAll();
}

static void draw_ge(unsigned frame, unsigned target, int cubes) {
    sceGuStart(GU_DIRECT, list);
    sceGuDrawBufferList(GU_PSM_8888, (void *)target, 512);
    sceGuClearColor(0xff302010);
    sceGuClearDepth(0);
    sceGuClear(GU_COLOR_BUFFER_BIT | GU_DEPTH_BUFFER_BIT);
    sceGumMatrixMode(GU_PROJECTION);
    sceGumLoadIdentity();
    sceGumPerspective(60, 16.0f / 9, 1, 200);
    sceGumMatrixMode(GU_VIEW);
    sceGumLoadIdentity();
    sceGuTexMode(GU_PSM_8888, 0, 0, 0);
    sceGuTexImage(0, 64, 64, 64, texture);
    sceGuTexFunc(GU_TFX_MODULATE, GU_TCC_RGB);
    sceGuTexFilter(GU_LINEAR, GU_LINEAR);
    int columns = cubes > 16 ? 16 : 8, rows = cubes / columns;
    float spacing = 4;
    for (int i = 0; i < cubes; i++) {
        ScePspFVector3 at = {(i % columns - (columns - 1) / 2.0f) * spacing,
                             (i / columns - (rows - 1) / 2.0f) * spacing, cubes > 16 ? -35 : -18};
        float angle = (frame % 360 + i * 7) * (GU_PI / 180);
        ScePspFVector3 turn = {angle, angle * 2, 0};
        sceGumMatrixMode(GU_MODEL);
        sceGumLoadIdentity();
        sceGumTranslate(&at);
        sceGumRotateXYZ(&turn);
        sceGumDrawArray(GU_TRIANGLES, GU_TEXTURE_32BITF | GU_COLOR_8888 | GU_VERTEX_32BITF | GU_TRANSFORM_3D,
                        36, NULL, cube);
    }
    sceGuFinish();
    sceGuSync(0, 0);
}

static void draw_cpu(unsigned frame, unsigned target) {
    unsigned *pixels = (unsigned *)(0x44000000 + target);
    for (int y = 0; y < 272; y++)
        for (int x = 0; x < 480; x++)
            pixels[y * 512 + x] = 0xff000000 | (((x + frame) & 255) << 8) | (y & 255);
}

int main(void) {
    char scene[32] = "fps60", text[96];
    int fd = sceIoOpen(DIR "scene.txt", PSP_O_RDONLY, 0);
    if (fd >= 0) {
        int n = sceIoRead(fd, scene, sizeof(scene) - 1);
        sceIoClose(fd);
        while (n > 0 && scene[n - 1] <= ' ') n--;
        scene[n > 0 ? n : 0] = 0;
    }
    char *option = strchr(scene, ' ');
    int observe = option && !strcmp(option, " observe");
    if (observe) *option = 0;
    int rate = !strcmp(scene, "fps30") ? 2 : !strcmp(scene, "fps20") ? 3 : 1;
    int mixed = !strcmp(scene, "mixed"), fallback = !strcmp(scene, "fallback"), heavy = !strcmp(scene, "heavy");
    int known = rate > 1 || mixed || fallback || heavy || !strcmp(scene, "fps60");
    snprintf(text, sizeof(text), "%s %s psp_cpu=%d psp_bus=%d\n", known ? "SCENE" : "UNKNOWN", scene,
             scePowerGetCpuClockFrequencyInt(), scePowerGetBusClockFrequencyInt());
    write_log(text, PSP_O_TRUNC);
    if (!known) {
        sceKernelExitGame();
        return 1;
    }
    build();
    sceGuInit();
    sceGuStart(GU_DIRECT, list);
    sceGuDrawBuffer(GU_PSM_8888, (void *)0, 512);
    sceGuDispBuffer(480, 272, (void *)FRAME_BYTES, 512);
    sceGuDepthBuffer((void *)(2 * FRAME_BYTES), 512);
    sceGuOffset(2048 - 240, 2048 - 136);
    sceGuViewport(2048, 2048, 480, 272);
    sceGuDepthRange(65535, 0);
    sceGuScissor(0, 0, 480, 272);
    sceGuEnable(GU_SCISSOR_TEST);
    sceGuEnable(GU_DEPTH_TEST);
    sceGuDepthFunc(GU_GEQUAL);
    sceGuEnable(GU_TEXTURE_2D);
    sceGuEnable(GU_CLIP_PLANES);
    sceGuFinish();
    sceGuSync(0, 0);
    sceDisplayWaitVblankStart();
    sceGuDisplay(GU_TRUE);

    unsigned start = sceDisplayGetVcount(), last = start, reported = 0;
    unsigned first_frame = 0, first_vblank = 0, busy = 0;
    for (unsigned frame = 0;; frame++) {
        unsigned target = frame & 1 ? FRAME_BYTES : 0;
        unsigned period = (last - start) / 300; // 5 seconds
        if (mixed) rate = period % 3 + 1;
        unsigned begin = sceKernelGetSystemTimeLow();
        if (fallback && period % 2) draw_cpu(frame, target);
        else draw_ge(frame, target, heavy ? 64 : 16);
        busy += sceKernelGetSystemTimeLow() - begin;
        // The Vita locks and suspends an idle game. Adrenaline passes on only this tick, not
        // scePowerTick. The recorder keeps recordings awake; here it is the same in every setup.
        if (observe && frame % 30 == 0) sceKernelPowerTick(0);
        while (sceDisplayGetVcount() - last < (unsigned)rate) sceDisplayWaitVblankStart();
        last = sceDisplayGetVcount();
        // At once, not NEXTFRAME: the next frame is drawn straight away into the other buffer, which
        // NEXTFRAME would leave on the screen for one more refresh (tests/scanout).
        sceDisplaySetFrameBuf((void *)(0x44000000 + target), 512, PSP_DISPLAY_PIXEL_FORMAT_8888,
                              PSP_DISPLAY_SETBUF_IMMEDIATE);
        scePowerTick(0);
        if (observe) {
            if (!first_vblank && last - start >= 31 * 60) {
                first_vblank = last;
                first_frame = frame;
                busy = 0;
            } else if (!reported && first_vblank && last - first_vblank >= 20 * 60) {
                reported = 1;
                snprintf(text, sizeof(text), "OBSERVED frames=%u vblanks=%u draw_us=%u\n", frame - first_frame,
                         last - first_vblank, busy / (frame - first_frame));
                write_log(text, PSP_O_APPEND);
            }
        } else if (!reported && last - start > 70 * 60) { // after the 61-second recording
            reported = 1;
            snprintf(text, sizeof(text), "DONE frames=%u vblanks=%u\n", frame + 1, last - start);
            write_log(text, PSP_O_APPEND);
        }
    }
}
