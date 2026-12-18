// SPDX-License-Identifier: GPL-3.0-or-later
// XMB plugin for Adrenaline: boots the EBOOT named in TRIGGER, once. The trigger is deleted
// before the boot, so without a new one Adrenaline starts normally.
#include <pspiofilemgr.h>
#include <pspkernel.h>
#include <psploadexec_kernel.h>
#include <string.h>
#include <systemctrl.h>

PSP_MODULE_INFO("GeBenchBoot", 0x1000, 1, 0);
PSP_NO_CREATE_MAIN_THREAD();

#define TRIGGER "ms0:/seplugins/gebench.boot"

static char path[128];

static int boot(SceSize size, void *arg) {
    int fd = sceIoOpen(TRIGGER, PSP_O_RDONLY, 0);
    if (fd >= 0) {
        int n = sceIoRead(fd, path, sizeof(path) - 1);
        sceIoClose(fd);
        while (n > 0 && path[n - 1] <= ' ') n--;
        path[n > 0 ? n : 0] = 0;
        if (sceIoRemove(TRIGGER) >= 0 && strncmp(path, "ms0:/PSP/GAME/", 14) == 0) {
            while (!sceKernelFindModuleByName("vsh_module")) sceKernelDelayThread(100 * 1000);
            sceKernelDelayThread(1000 * 1000);
            SceKernelLoadExecVSHParam param;
            memset(&param, 0, sizeof(param));
            param.size = sizeof(param);
            param.args = strlen(path) + 1;
            param.argp = path;
            param.key = "game";
            sctrlKernelLoadExecVSHMs2(path, &param);
        }
    }
    return sceKernelExitDeleteThread(0);
}

int module_start(SceSize size, void *arg) {
    int thread = sceKernelCreateThread("GeBenchBoot", boot, 0x18, 0x1000, 0, NULL);
    if (thread >= 0) sceKernelStartThread(thread, 0, NULL);
    return 0;
}

int module_stop(SceSize size, void *arg) { return 0; }
