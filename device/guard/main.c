// SPDX-License-Identifier: GPL-3.0-or-later
// Lets a PC see and rescue Adrenaline during an unattended game test. It loads next to Adrenaline, with or
// without a renderer plugin, hooks nothing and only acts on request files:
//   request  "TOKEN small|full\n"   saves the displayed picture
//   request  "TOKEN sample\n"       counts picture changes from WARMUP_US to WARMUP_US + SAMPLE_US
//   request  "TOKEN film\n"         keeps every new picture, small, until FILMED are kept or FILM_US are over
//   request  "TOKEN save90\n"      has Adrenaline save or load that slot, as its own menu does
//   arm      "TOKEN SECONDS\n"      restarts the Vita unless it is renewed in time; 0 disarms
// Files that are already there when Adrenaline starts are stale: they are removed, never obeyed.
#include <psp2/compat.h>
#include <psp2/display.h>
#include <psp2/io/fcntl.h>
#include <psp2/io/stat.h>
#include <psp2/kernel/clib.h>
#include <psp2/kernel/dmac.h>
#include <psp2/kernel/modulemgr.h>
#include <psp2/kernel/processmgr.h>
#include <psp2/kernel/sysmem.h>
#include <psp2/kernel/threadmgr.h>
#include <psp2/power.h>
#include <stdint.h>
#include <taihen.h>

#define DIR "ux0:data/ge-bench-guard"
#define WARMUP_US 4000000u
#define SAMPLE_US 5000000u
#define SAMPLES 512
#define POLL_US 300000
#define HEADER 64
#define SMALL_W 240
#define SMALL_H 136
#define COPIES 6
#define FILM_W 160
#define FILM_H 90
#define FILMED 70
#define FILM_US 8000000u

static uint64_t deadline; // 0: not armed
static uint32_t line[1920]; // as wide as displayed() lets a picture be
static uint8_t small[HEADER + SMALL_W * SMALL_H * 3];
#define ROWS 17
static struct { uint32_t us, changed, base; } samples[SAMPLES];

static int save(const char *path, const void *data, unsigned size) {
    SceUID fd = sceIoOpen(path, SCE_O_WRONLY | SCE_O_CREAT | SCE_O_TRUNC, 0666);
    if (fd < 0) return fd;
    int done = sceIoWrite(fd, data, size);
    int closed = sceIoClose(fd);
    return done == (int)size && closed >= 0 ? 0 : -1;
}

// A whole line "0123456789abcdef WORD\n", or nothing: an upload can still be in progress.
static int command(const char *path, char token[17], char word[12]) {
    char text[32];
    SceUID fd = sceIoOpen(path, SCE_O_RDONLY, 0);
    if (fd < 0) return 0;
    int n = sceIoRead(fd, text, sizeof(text));
    sceIoClose(fd);
    if (n < 19 || n > 28 || text[n - 1] != '\n' || text[16] != ' ') return 0;
    sceClibMemcpy(token, text, 16);
    token[16] = 0;
    sceClibMemcpy(word, text + 17, n - 18);
    word[n - 18] = 0;
    return 1;
}

static int displayed(SceDisplayFrameBuf *frame) {
    sceClibMemset(frame, 0, sizeof(*frame));
    frame->size = sizeof(*frame);
    return sceDisplayGetFrameBuf(frame, SCE_DISPLAY_SETBUF_IMMEDIATE) >= 0 && frame->base &&
           frame->pixelformat == SCE_DISPLAY_PIXELFORMAT_A8B8G8R8 && frame->width >= SMALL_W &&
           frame->height >= SMALL_H && frame->width <= 1920 && frame->height <= 1088 &&
           frame->pitch >= frame->width;
}

static void copy_rows(uint8_t *to, const uint32_t *from, const SceDisplayFrameBuf *frame, unsigned w, unsigned h) {
    for (unsigned y = 0; y < h; y++) {
        sceClibMemcpy(line, from + (y * frame->height / h) * frame->pitch, frame->width * 4);
        for (unsigned x = 0; x < w; x++) {
            uint32_t color = line[x * frame->width / w];
            *to++ = color, *to++ = color >> 8, *to++ = color >> 16;
        }
    }
}

static int picture(const char *token, int full) {
    SceDisplayFrameBuf frame;
    SceUID block = -1;
    uint8_t *out = small;
    uint32_t *whole = NULL;
    unsigned held = 0; // bytes at whole
    if (!displayed(&frame)) return -1;
    unsigned w = full ? frame.width : SMALL_W, h = full ? frame.height : SMALL_H;
    unsigned size = HEADER + w * h * 3;
    if (full) {
        // The DMA's copy ends the block and the picture starts it: a row is read before the picture reaches it.
        unsigned need = frame.pitch * frame.height * 4, start = (HEADER + 63) & ~63u;
        block = sceKernelAllocMemBlock("ge-bench-picture", SCE_KERNEL_MEMBLOCK_TYPE_USER_RW,
                                       (start + need + 0xfff) & ~0xfffu, NULL);
        if (block >= 0) held = need;
        else block = sceKernelAllocMemBlock("ge-bench-picture", SCE_KERNEL_MEMBLOCK_TYPE_USER_RW,
                                            (size + 0xfff) & ~0xfffu, NULL);
        if (block < 0) return block;
        sceKernelGetMemBlockBase(block, (void **)&out);
        whole = (uint32_t *)(out + start);
    }
    // The renderer draws into a buffer again soon after it left the screen, and shows it again a few vblanks
    // later. So a full picture is first copied whole by DMA, which takes less than a vblank, and only counts if
    // the same buffer is shown afterwards and no more than one vblank passed: it can't have gone and come back.
    int copies = 0;
    unsigned raw = frame.pitch * frame.height * 4;
    for (int i = 1; i <= COPIES && !copies; i++) {
        SceDisplayFrameBuf after;
        const uint32_t *from = (const uint32_t *)frame.base;
        int vcount = sceDisplayGetVcount(), fast = 0;
        if (full && raw <= held) fast = sceDmacMemcpy(whole, from, raw) >= 0;
        if (fast) from = whole;
        else copy_rows(out + HEADER, from, &frame, w, h);
        int vblanks = (sceDisplayGetVcount() - vcount) & 0xffff;
        int same = displayed(&after);
        if (!same || after.width != frame.width || after.height != frame.height || after.pitch != frame.pitch) {
            if (fast) copy_rows(out + HEADER, from, &frame, w, h);
            break;
        }
        if (after.base == frame.base && (vblanks <= 1 || !fast)) copies = i;
        if (fast && (copies || i == COPIES)) copy_rows(out + HEADER, from, &frame, w, h);
        if (!copies && i < COPIES) frame = after;
    }
    sceClibMemset(out, ' ', HEADER);
    int n = sceClibSnprintf((char *)out, HEADER, "gg1\t%s\t%u\t%u\t%d", token, w, h, copies);
    out[n] = '\t';
    out[HEADER - 1] = '\n';
    // The PC checks token and size, so it never takes an unfinished file for a picture.
    int result = save(DIR "/picture", out, size);
    if (block >= 0) sceKernelFreeMemBlock(block);
    return result;
}

// 32 points in each of 17 rows of the displayed picture. The rows are kept apart, because a picture can be
// replaced while it is read: some rows then change one vblank later than others, but each only once.
static int look(uint32_t hashes[ROWS], uint32_t *base) {
    SceDisplayFrameBuf frame;
    if (!displayed(&frame)) return 0;
    for (unsigned y = 0; y < ROWS; y++) {
        const volatile uint32_t *row = (const volatile uint32_t *)frame.base +
                                       ((2 * y + 1) * frame.height / (2 * ROWS)) * frame.pitch;
        uint32_t h = 2166136261u;
        for (unsigned x = 0; x < 32; x++) h = (h ^ (row[(2 * x + 1) * frame.width / 64] & 0xffffff)) * 16777619u;
        hashes[y] = h;
    }
    *base = (uint32_t)(uintptr_t)frame.base;
    return 1;
}

static void sample(const char *token) {
    static char text[SAMPLES * 32 + 128];
    uint32_t now_rows[ROWS], old_rows[ROWS];
    int n = sceClibSnprintf(text, sizeof(text), "gg1\tready\t%s\n", token);
    uint64_t start = sceKernelGetSystemTimeWide();
    if (save(DIR "/sample.tsv", text, n) < 0) return;
    // No file access from here until the window is over.
    sceKernelDelayThread(WARMUP_US - 200000);
    unsigned count = 0;
    int bad = 0;
    for (;;) {
        sceDisplayWaitVblankStart();
        uint64_t now = sceKernelGetSystemTimeWide() - start;
        if (now < WARMUP_US) continue;
        if (now >= WARMUP_US + SAMPLE_US || count == SAMPLES) break;
        samples[count].us = (uint32_t)now;
        if (!look(now_rows, &samples[count].base)) { bad = 1; break; }
        samples[count].changed = 0;
        for (unsigned y = 0; y < ROWS; y++) {
            if (count && now_rows[y] != old_rows[y]) samples[count].changed |= 1u << y;
            old_rows[y] = now_rows[y];
        }
        count++;
    }
    n = sceClibSnprintf(text, sizeof(text), "gg1\tstart\t%s\n", token);
    for (unsigned i = 0; i < count; i++)
        n += sceClibSnprintf(text + n, sizeof(text) - n, "s\t%u\t%05x\t%08x\n", (unsigned)samples[i].us,
                             (unsigned)samples[i].changed, (unsigned)samples[i].base);
    n += sceClibSnprintf(text + n, sizeof(text) - n, "%s\t%u\n", bad ? "error" : "end", count);
    save(DIR "/sample.tsv", text, n);
}

// Finds pictures that are shown for a frame or two only. The file is a HEADER, then for each of FILMED pictures
// its time in us and its buffer's address (another address range means another renderer), then the pictures in
// RGB565, red in the high bits. All of it takes no more memory than a full picture.
static int film(const char *token) {
    enum { FRAME = FILM_W * FILM_H * 2, TABLE = FILMED * 8 };
    uint8_t *out;
    char text[64];
    uint32_t now_rows[ROWS], old_rows[ROWS], base;
    unsigned count = 0;
    SceUID block = sceKernelAllocMemBlock("ge-bench-film", SCE_KERNEL_MEMBLOCK_TYPE_USER_RW,
                                          (HEADER + TABLE + FILMED * FRAME + 0xfff) & ~0xfffu, NULL);
    if (block < 0) return block;
    sceKernelGetMemBlockBase(block, (void **)&out);
    uint32_t *table = (uint32_t *)(out + HEADER);
    int result = save(DIR "/state", text, sceClibSnprintf(text, sizeof(text), "gg1\tfilming\t%s\n", token));
    uint64_t start = sceKernelGetSystemTimeWide(), now = 0;
    while (result >= 0 && count < FILMED && now < FILM_US) {
        sceDisplayWaitVblankStart();
        now = sceKernelGetSystemTimeWide() - start;
        SceDisplayFrameBuf frame;
        if (!look(now_rows, &base) || !displayed(&frame)) continue;
        if (count && !sceClibMemcmp(now_rows, old_rows, sizeof(now_rows))) continue;
        sceClibMemcpy(old_rows, now_rows, sizeof(now_rows));
        uint16_t *to = (uint16_t *)(out + HEADER + TABLE + count * FRAME);
        for (unsigned y = 0; y < FILM_H; y++) {
            const volatile uint32_t *row = (const volatile uint32_t *)frame.base +
                                           ((2 * y + 1) * frame.height / (2 * FILM_H)) * frame.pitch;
            for (unsigned x = 0; x < FILM_W; x++) {
                uint32_t c = row[(2 * x + 1) * frame.width / (2 * FILM_W)];
                *to++ = (c & 0xf8) << 8 | (c >> 5 & 0x7e0) | (c >> 19 & 0x1f);
            }
        }
        table[2 * count] = (uint32_t)now;
        table[2 * count + 1] = (uint32_t)(uintptr_t)frame.base;
        count++;
    }
    sceClibMemset(table + 2 * count, 0, (FILMED - count) * 8);
    sceClibMemset(out, ' ', HEADER);
    int n = sceClibSnprintf((char *)out, HEADER, "gg1\t%s\t%u\t%u\t%u", token, FILM_W, FILM_H, count);
    out[n] = '\t';
    out[HEADER - 1] = '\n';
    if (result >= 0) result = save(DIR "/film", out, HEADER + TABLE + count * FRAME);
    if (result >= 0)
        result = save(DIR "/state", text, sceClibSnprintf(text, sizeof(text), "gg1\tdone\t%s\n", token));
    sceKernelFreeMemBlock(block);
    return result;
}

// Adrenaline's area in PSP memory (SceAdrenaline), and two functions of the emulator at the same offsets in
// every firmware. NativeRes finds and uses them in the same way (vita/src/adrenaline.rs).
#define AREA 0xABCDE000u
#define AREA_SIZE 0x2000
#define AREA_STATE_MODE 0
#define AREA_SLOT 4
#define AREA_COMMAND 420
#define COMMAND_SAVE 2
#define COMMAND_LOAD 3
#define TO_READ 1
#define TO_WRITE 2
typedef int (*Convert)(uint32_t address, int mode, uint32_t size);
typedef int (*Writeback)(void *address, int size);

static int savestate(const char *token, int load, int slot) {
    tai_module_info_t module;
    SceKernelModuleInfo info;
    sceClibMemset(&module, 0, sizeof(module));
    module.size = sizeof(module);
    sceClibMemset(&info, 0, sizeof(info));
    info.size = sizeof(info);
    int result = taiGetModuleInfo("ScePspemu", &module);
    if (result >= 0) result = sceKernelGetModuleInfo(module.modid, &info);
    if (result < 0) return result;
    uintptr_t code = (uintptr_t)info.segments[0].vaddr;
    Convert convert = (Convert)((code + 0x6364) | 1);
    Writeback writeback = (Writeback)((code + 0x6490) | 1);

    char path[64], text[64];
    SceIoStat stat;
    sceClibSnprintf(path, sizeof(path), "ux0:pspemu/PSP/SAVESTATE/STATE%02d.BIN", slot);
    int exists = sceIoGetstat(path, &stat) >= 0;
    if (load != exists) return -2; // never over a state that is already there
    if (!load) {
        // Adrenaline's PSP side opens the file but does not create it: an empty header and thumbnail.
        sceIoMkdir("ux0:pspemu/PSP/SAVESTATE", 0777);
        SceUID fd = sceIoOpen(path, SCE_O_WRONLY | SCE_O_CREAT | SCE_O_EXCL, 0777);
        if (fd < 0) return fd;
        sceClibMemset(small, 0, sizeof(small));
        int left = 0x100 + 240 * 136 * 4;
        while (left > 0) {
            int part = left < (int)sizeof(small) ? left : (int)sizeof(small);
            if (sceIoWrite(fd, small, part) != part) break;
            left -= part;
        }
        sceIoClose(fd);
        if (left) return -3;
    }
    uint8_t *area = (uint8_t *)(uintptr_t)convert(AREA, TO_WRITE, AREA_SIZE);
    if (!area) return -4;
    *(volatile int *)(area + AREA_SLOT) = slot;
    *(volatile int *)(area + AREA_COMMAND) = load ? COMMAND_LOAD : COMMAND_SAVE;
    writeback(area, AREA_SIZE);
    result = sceCompatInterrupt(9);
    if (result < 0) return result;
    // The mode is set while the PSP side works, and cleared when the game goes on.
    int started = 0;
    for (int i = 0; i < 600; i++) {
        sceKernelDelayThread(50000);
        area = (uint8_t *)(uintptr_t)convert(AREA, TO_READ, AREA_SIZE);
        int busy = area && *(volatile int *)(area + AREA_STATE_MODE) != 0;
        if (busy) started = 1;
        else if (started)
            return save(DIR "/state", text, sceClibSnprintf(text, sizeof(text), "gg1\tdone\t%s\n", token));
    }
    return started ? -5 : -6;
}

static int requests(SceSize size, void *arg) {
    (void)size, (void)arg;
    char token[17], word[12], last[17] = "", armed[17] = "";
    sceIoMkdir("ux0:data", 0777);
    sceIoMkdir(DIR, 0777);
    sceIoRemove(DIR "/arm");
    sceIoRemove(DIR "/request");
    save(DIR "/state", "gg1\tstarted\n", 12);
    for (;;) {
        // The PC sends a new token with every arm and request, so nothing has to be deleted here.
        if (command(DIR "/arm", token, word) && sceClibStrncmp(token, armed, 16)) {
            unsigned seconds = 0;
            for (const char *c = word; *c >= '0' && *c <= '9' && seconds < 1000; c++) seconds = seconds * 10 + *c - '0';
            sceClibMemcpy(armed, token, 17);
            __atomic_store_n(&deadline, seconds ? sceKernelGetSystemTimeWide() + seconds * 1000000ull : 0,
                             __ATOMIC_SEQ_CST);
        }
        if (command(DIR "/request", token, word) && sceClibStrncmp(token, last, 16)) {
            sceClibMemcpy(last, token, 17);
            int result = 0;
            if (!sceClibStrcmp(word, "sample")) sample(token);
            else if (!sceClibStrcmp(word, "film")) result = film(token);
            else if (!sceClibStrcmp(word, "small") || !sceClibStrcmp(word, "full")) result = picture(token, word[0] == 'f');
            else if (word[4] >= '0' && word[4] <= '9' && word[5] >= '0' && word[5] <= '9' && !word[6] &&
                     (!sceClibStrncmp(word, "save", 4) || !sceClibStrncmp(word, "load", 4)))
                result = savestate(token, word[0] == 'l', (word[4] - '0') * 10 + word[5] - '0');
            if (result < 0) {
                char text[64];
                save(DIR "/state", text, sceClibSnprintf(text, sizeof(text), "gg1\tfailed\t%s\t0x%08x\n", token, result));
            }
        }
        sceKernelDelayThread(POLL_US);
    }
    return 0;
}

// Apart from the request thread, so that stuck storage cannot stop it.
static int rescue(SceSize size, void *arg) {
    (void)size, (void)arg;
    for (;;) {
        sceKernelDelayThread(500000);
        uint64_t limit = __atomic_load_n(&deadline, __ATOMIC_SEQ_CST);
        if (limit && (uint64_t)sceKernelGetSystemTimeWide() >= limit) scePowerRequestColdReset();
    }
    return 0;
}

static int spawn(const char *name, SceKernelThreadEntry entry, int priority) {
    SceUID thread = sceKernelCreateThread(name, entry, priority, 0x2000, 0, 0, NULL);
    return thread < 0 ? thread : sceKernelStartThread(thread, 0, NULL);
}

void _start() __attribute__((weak, alias("module_start")));
int module_start(SceSize size, const void *arg) {
    (void)size, (void)arg;
    spawn("GeBenchRescue", rescue, 0x40);
    spawn("GeBenchGuard", requests, 0x50);
    return SCE_KERNEL_START_SUCCESS;
}

int module_stop(SceSize size, const void *arg) {
    (void)size, (void)arg;
    return SCE_KERNEL_STOP_CANCEL; // the threads run until Adrenaline closes
}
