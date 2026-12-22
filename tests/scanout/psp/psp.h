// SPDX-License-Identifier: GPL-3.0-or-later
// The few PSP SDK names device/scene/main.c uses, for the host model in ../scanout.c.
#ifndef SCANOUT_PSP_H
#define SCANOUT_PSP_H
#define PSP_MODULE_INFO(...)
#define PSP_MAIN_THREAD_ATTR(...)
enum { PSP_DISPLAY_SETBUF_IMMEDIATE, PSP_DISPLAY_SETBUF_NEXTFRAME };
enum { PSP_O_RDONLY = 1, PSP_O_WRONLY = 2, PSP_O_APPEND = 0x100, PSP_O_CREAT = 0x200, PSP_O_TRUNC = 0x400 };
enum { PSP_DISPLAY_PIXEL_FORMAT_8888 = 3 };
enum { GU_DIRECT, GU_PSM_8888, GU_COLOR_BUFFER_BIT, GU_DEPTH_BUFFER_BIT, GU_PROJECTION, GU_VIEW, GU_MODEL,
    GU_TFX_MODULATE, GU_TCC_RGB, GU_LINEAR, GU_TRIANGLES, GU_TEXTURE_32BITF, GU_COLOR_8888, GU_VERTEX_32BITF,
    GU_TRANSFORM_3D, GU_SCISSOR_TEST, GU_DEPTH_TEST, GU_GEQUAL, GU_TEXTURE_2D, GU_CLIP_PLANES, GU_TRUE };
#define GU_PI 3.1415926535897932384626433832795f
typedef struct { float x, y, z; } ScePspFVector3;

// Modelled in scanout.c.
int sceIoOpen(const char *, int, int);
int sceIoRead(int, void *, int);
unsigned sceDisplayGetVcount(void);
int sceDisplayWaitVblankStart(void);
int sceDisplaySetFrameBuf(void *, int, int, int);
unsigned sceKernelGetSystemTimeLow(void);
void sceGuDrawBufferList(int, void *, int);
void sceGuClear(int);
void sceGumTranslate(const ScePspFVector3 *);
void sceGumDrawArray(int, int, int, const void *, const void *);
void sceKernelExitGame(void);

// Without an effect on what is visible when.
static inline int nothing(int first, ...) { return first; }
#define sceIoWrite(...) nothing(0, __VA_ARGS__)
#define sceIoClose(...) nothing(__VA_ARGS__)
#define sceKernelDcacheWritebackAll() nothing(0)
#define scePowerGetCpuClockFrequencyInt() 222
#define scePowerGetBusClockFrequencyInt() 111
#define scePowerTick(...) nothing(__VA_ARGS__)
#define sceGuInit() nothing(0)
#define sceGuStart(...) nothing(__VA_ARGS__)
#define sceGuFinish() nothing(0)
#define sceGuSync(...) nothing(__VA_ARGS__)
#define sceGuDisplay(...) nothing(__VA_ARGS__)
#define sceGuDrawBuffer(...) nothing(__VA_ARGS__)
#define sceGuDispBuffer(...) nothing(__VA_ARGS__)
#define sceGuDepthBuffer(...) nothing(0, __VA_ARGS__)
#define sceGuOffset(...) nothing(__VA_ARGS__)
#define sceGuViewport(...) nothing(__VA_ARGS__)
#define sceGuDepthRange(...) nothing(__VA_ARGS__)
#define sceGuDepthFunc(...) nothing(__VA_ARGS__)
#define sceGuScissor(...) nothing(__VA_ARGS__)
#define sceGuEnable(...) nothing(__VA_ARGS__)
#define sceGuClearColor(...) nothing(__VA_ARGS__)
#define sceGuClearDepth(...) nothing(__VA_ARGS__)
#define sceGuTexMode(...) nothing(__VA_ARGS__)
#define sceGuTexImage(...) nothing(__VA_ARGS__)
#define sceGuTexFunc(...) nothing(__VA_ARGS__)
#define sceGuTexFilter(...) nothing(__VA_ARGS__)
#define sceGumMatrixMode(...) nothing(__VA_ARGS__)
#define sceGumLoadIdentity() nothing(0)
#define sceGumPerspective(...) nothing(0, __VA_ARGS__)
#define sceGumRotateXYZ(...) nothing(0, __VA_ARGS__)
#endif
