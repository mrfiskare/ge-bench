// SPDX-License-Identifier: GPL-3.0-or-later
// Logs the firmware and clocks an ordinary app gets, then exits. It changes no setting.
// If RELOAD exists it also asks taiHEN to read its config again, as HENkaku Settings does,
// so that a newly listed user plugin loads without a reboot, and removes ge-bench's empty directories.
#include <psp2/kernel/sysmem.h>
#include <psp2/gxm.h>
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

// The GPU reports a far lower clock while it has nothing to do, so give it something.
static void *gpu_start(void) {
    SceGxmInitializeParams params;
    memset(&params, 0, sizeof(params));
    params.displayQueueMaxPendingCount = 1;
    params.parameterBufferSize = SCE_GXM_DEFAULT_PARAMETER_BUFFER_SIZE;
    void *memory = NULL;
    SceUID block = sceKernelAllocMemBlock("ge-bench", SCE_KERNEL_MEMBLOCK_TYPE_USER_CDRAM_RW, 4 * 1024 * 1024, NULL);
    if (sceGxmInitialize(&params) < 0 || block < 0 || sceKernelGetMemBlockBase(block, &memory) < 0 ||
        sceGxmMapMemory(memory, 4 * 1024 * 1024, SCE_GXM_MEMORY_ATTRIB_RW) < 0)
        return NULL;
    return memory;
}

int main(void) {
    char text[512];
    SceKernelFwInfo fw;
    memset(&fw, 0, sizeof(fw));
    fw.size = sizeof(fw);
    int rc = sceKernelGetSystemSwVersion(&fw);
    // The system can change clocks while an app starts.
    void *memory = gpu_start();
    int cpu = 0, gpu = 0, bus = 0, xbar = 0, stable = 1;
    for (int i = 0; i < 20; i++) {
        int c = scePowerGetArmClockFrequency(), g = scePowerGetGpuClockFrequency();
        int b = scePowerGetBusClockFrequency(), x = scePowerGetGpuXbarClockFrequency();
        if (i >= 10 && (c != cpu || g != gpu || b != bus || x != xbar)) stable = 0;
        cpu = c, gpu = g, bus = b, xbar = x;
        for (int j = 0; memory && j < 20; j++) {
            for (int k = 0; k < 4; k++)
                sceGxmTransferFill(0, SCE_GXM_TRANSFER_FORMAT_U8U8U8U8_ABGR, memory, 0, 0, 1024, 1024, 4096,
                                   NULL, 0, NULL);
            sceGxmTransferFinish();
            sceKernelDelayThread(5 * 1000);
        }
    }
    SceIoStat stat;
    int reload = 1;
    if (sceIoGetstat(RELOAD, &stat) >= 0) {
        sceIoRemove(RELOAD);
        reload = taiReloadConfig();
        // Directories a recording leaves behind. Only empty ones can be removed this way.
        sceIoRmdir("ux0:pspemu/PSP/GAME/GEBENCH");
        sceIoRmdir("ux0:data/nativeres");
        sceIoRmdir("ux0:data/ge-bench-guard");
    }
    sceIoMkdir(DIR, 0777);
    int n = snprintf(text, sizeof(text),
        "ENV firmware=%s rc=%d\nENV cpu_mhz=%d\nENV gpu_mhz=%d\nENV bus_mhz=%d\nENV xbar_mhz=%d\n"
        "ENV clocks_stable=%d\nENV gpu_busy=%d\nRELOAD rc=%s%d\nDONE\n",
        rc < 0 ? "unknown" : fw.versionString, rc, cpu, gpu, bus, xbar, stable, memory != NULL,
        reload == 1 ? "not-requested:" : "", reload);
    SceUID fd = sceIoOpen(LOG, SCE_O_WRONLY | SCE_O_CREAT | SCE_O_TRUNC, 0666);
    if (fd >= 0) {
        sceIoWrite(fd, text, n);
        sceIoClose(fd);
    }
    sceKernelExitProcess(0);
    return 0;
}
