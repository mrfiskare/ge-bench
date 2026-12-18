// SPDX-License-Identifier: GPL-3.0-or-later
// Logs the firmware and clocks an ordinary app gets, then exits. It changes no setting.
// If RELOAD exists it also asks taiHEN to read its config again, as HENkaku Settings does,
// so that a newly listed user plugin loads without a reboot, and removes ge-bench's empty directories.
#include <psp2/io/fcntl.h>
#include <psp2/io/stat.h>
#include <psp2/kernel/modulemgr.h>
#include <psp2/kernel/processmgr.h>
#include <psp2/kernel/threadmgr.h>
#include <psp2/power.h>
#include <stdio.h>
#include <string.h>
#include <taihen.h>

// Exported to applications by taiHEN (library taihenUnsafe); the SDK header omits it.
int taiReloadConfig(void);

#define DIR "ux0:data/agent-test"
#define LOG DIR "/ge-bench-env.log"
#define RELOAD DIR "/ge-bench-env.reload"

int main(void) {
    char text[512];
    SceKernelFwInfo fw;
    memset(&fw, 0, sizeof(fw));
    fw.size = sizeof(fw);
    int rc = sceKernelGetSystemSwVersion(&fw);
    // The system can change clocks while an app starts.
    int cpu = 0, gpu = 0, bus = 0, xbar = 0, stable = 1;
    for (int i = 0; i < 20; i++) {
        int c = scePowerGetArmClockFrequency(), g = scePowerGetGpuClockFrequency();
        int b = scePowerGetBusClockFrequency(), x = scePowerGetGpuXbarClockFrequency();
        if (i >= 10 && (c != cpu || g != gpu || b != bus || x != xbar)) stable = 0;
        cpu = c, gpu = g, bus = b, xbar = x;
        sceKernelDelayThread(100 * 1000);
    }
    SceIoStat stat;
    int reload = 1;
    if (sceIoGetstat(RELOAD, &stat) >= 0) {
        sceIoRemove(RELOAD);
        reload = taiReloadConfig();
        // Directories a recording leaves behind. Only empty ones can be removed this way.
        sceIoRmdir("ux0:pspemu/PSP/GAME/GEBENCH");
        sceIoRmdir("ux0:data/nativeres");
    }
    sceIoMkdir(DIR, 0777);
    int n = snprintf(text, sizeof(text),
        "ENV firmware=%s rc=%d\nENV cpu_mhz=%d\nENV gpu_mhz=%d\nENV bus_mhz=%d\nENV xbar_mhz=%d\n"
        "ENV clocks_stable=%d\nRELOAD rc=%s%d\nDONE\n",
        rc < 0 ? "unknown" : fw.versionString, rc, cpu, gpu, bus, xbar, stable,
        reload == 1 ? "not-requested:" : "", reload);
    SceUID fd = sceIoOpen(LOG, SCE_O_WRONLY | SCE_O_CREAT | SCE_O_TRUNC, 0666);
    if (fd >= 0) {
        sceIoWrite(fd, text, n);
        sceIoClose(fd);
    }
    sceKernelExitProcess(0);
    return 0;
}
