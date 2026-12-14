// 散热面板的采集器，不需要 root。每个周期往标准输出写一行 JSON，由 server.py 启动并读取。
//
//   clang -O2 -o thermal_helper thermal_helper.c -framework CoreFoundation -framework IOKit -lIOReport
//   ./thermal_helper 5          # 每 5 秒一行，Ctrl-C 停止
//
// 三个来源：
//   1. 热压力等级：notify 键 com.apple.system.thermalpressurelevel，powermetrics 的
//      “Current pressure level” 读的也是它（0 Nominal、1 Moderate、2 Heavy、3 Trapping、4 Sleeping）。
//   2. 各簇、各核和 GPU 在每个调频档位上停留的时间：私有库 IOReport 的 “CPU Stats” 组和 “GPU Stats” 组的 GPUPH。
//   3. 温度和功率：AppleSMC 里的一部分 T* 键和 PSTR。
//
// IOReport 的 “Energy Model” 组（各簇的能耗）在本机不带 root 读到的是冻结的旧值，所以这里不读它。
#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOKitLib.h>
#include <notify.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include <unistd.h>

typedef struct IOReportSubscription *IOReportSubscriptionRef;
extern CFDictionaryRef IOReportCopyChannelsInGroup(CFStringRef, CFStringRef, uint64_t, uint64_t, uint64_t);
extern void IOReportMergeChannels(CFDictionaryRef, CFDictionaryRef, CFTypeRef);
extern IOReportSubscriptionRef IOReportCreateSubscription(void *, CFMutableDictionaryRef, CFMutableDictionaryRef *, uint64_t, CFTypeRef);
extern CFDictionaryRef IOReportCreateSamples(IOReportSubscriptionRef, CFMutableDictionaryRef, CFTypeRef);
extern CFDictionaryRef IOReportCreateSamplesDelta(CFDictionaryRef, CFDictionaryRef, CFTypeRef);
extern CFStringRef IOReportChannelGetChannelName(CFDictionaryRef);
extern int32_t IOReportStateGetCount(CFDictionaryRef);
extern CFStringRef IOReportStateGetNameForIndex(CFDictionaryRef, int32_t);
extern int64_t IOReportStateGetResidency(CFDictionaryRef, int32_t);

// 私有 IOHIDEventSystem 接口：M1 上 SMC 的 Tg1b/Tg4b 恒为 0，GPU 管芯温度只能通过 HID 传感器（GPU MTR Temp Sensor*）读，不需要 root
typedef void *IOHIDEventSystemClientRef;
typedef void *IOHIDServiceClientRef;
typedef void *IOHIDEventRef;
extern IOHIDEventSystemClientRef IOHIDEventSystemClientCreate(CFAllocatorRef);
extern int IOHIDEventSystemClientSetMatching(IOHIDEventSystemClientRef, CFDictionaryRef);
extern CFArrayRef IOHIDEventSystemClientCopyServices(IOHIDEventSystemClientRef);
extern CFTypeRef IOHIDServiceClientCopyProperty(IOHIDServiceClientRef, CFStringRef);
extern IOHIDEventRef IOHIDServiceClientCopyEvent(IOHIDServiceClientRef, int64_t, int32_t, int64_t);
extern double IOHIDEventGetFloatValue(IOHIDEventRef, int32_t);

static IOHIDEventSystemClientRef hid_client;
static IOHIDServiceClientRef hid_gpu_svcs[16];
static int n_hid_gpu;

static void hid_gpu_init(void) {
    int page = 0xff00, usage = 5;
    CFNumberRef pn = CFNumberCreate(NULL, kCFNumberIntType, &page);
    CFNumberRef un = CFNumberCreate(NULL, kCFNumberIntType, &usage);
    const void *ks[2] = {CFSTR("PrimaryUsagePage"), CFSTR("PrimaryUsage")};
    const void *vs[2] = {pn, un};
    CFDictionaryRef match = CFDictionaryCreate(NULL, ks, vs, 2, &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    hid_client = IOHIDEventSystemClientCreate(kCFAllocatorDefault);
    if (hid_client) {
        IOHIDEventSystemClientSetMatching(hid_client, match);
        CFArrayRef svcs = IOHIDEventSystemClientCopyServices(hid_client);
        if (svcs) {
            for (CFIndex i = 0; i < CFArrayGetCount(svcs) && n_hid_gpu < 16; i++) {
                IOHIDServiceClientRef s = (IOHIDServiceClientRef)CFArrayGetValueAtIndex(svcs, i);
                CFStringRef prod = IOHIDServiceClientCopyProperty(s, CFSTR("Product"));
                char buf[96] = "";
                if (prod && CFGetTypeID(prod) == CFStringGetTypeID())
                    CFStringGetCString(prod, buf, sizeof buf, kCFStringEncodingUTF8);
                if (prod) CFRelease(prod);
                if (strncmp(buf, "GPU MTR Temp Sensor", 19) == 0) {
                    CFRetain(s);
                    hid_gpu_svcs[n_hid_gpu++] = s;
                }
            }
            CFRelease(svcs);
        }
    }
    CFRelease(match); CFRelease(pn); CFRelease(un);
}

static double hid_gpu_temp(void) {
    double best = -1;
    for (int i = 0; i < n_hid_gpu; i++) {
        IOHIDEventRef ev = IOHIDServiceClientCopyEvent(hid_gpu_svcs[i], 15, 0, 0);
        if (!ev) continue;
        double v = IOHIDEventGetFloatValue(ev, 15 << 16);
        CFRelease(ev);
        if (v > 1 && v < 150 && v > best) best = v;
    }
    return best;
}

// ---- SMC -------------------------------------------------------------------
typedef struct { char major, minor, build, reserved[1]; uint16_t release; } smc_vers_t;
typedef struct { uint16_t version, length; uint32_t cpuPLimit, gpuPLimit, memPLimit; } smc_plimit_t;
typedef struct { uint32_t dataSize, dataType; char dataAttributes; } smc_keyinfo_t;
typedef struct {
    uint32_t key; smc_vers_t vers; smc_plimit_t pLimitData; smc_keyinfo_t keyInfo;
    char result, status, data8; uint32_t data32; unsigned char bytes[32];
} smc_t;
enum { SMC_READ_BYTES = 5, SMC_READ_INDEX = 8, SMC_READ_KEYINFO = 9 };
#define FOURCC(a, b, c, d) (((uint32_t)(a) << 24) | ((b) << 16) | ((c) << 8) | (d))
#define MAX_KEYS 128

static io_connect_t smc_conn;
static struct { uint32_t key; smc_keyinfo_t info; } smc_keys[MAX_KEYS];
static int n_smc_keys;

static int smc_call(smc_t *in, smc_t *out) {
    size_t n = sizeof(*out);
    return IOConnectCallStructMethod(smc_conn, 2, in, sizeof(*in), out, &n) || out->result;
}

static int smc_read(uint32_t key, smc_keyinfo_t *info, unsigned char *bytes) {
    smc_t in = {0}, out = {0};
    in.key = key;
    if (info->dataSize == 0) {
        in.data8 = SMC_READ_KEYINFO;
        if (smc_call(&in, &out)) return -1;
        *info = out.keyInfo;
    }
    in.keyInfo = *info;
    in.data8 = SMC_READ_BYTES;
    if (smc_call(&in, &out)) return -1;
    memcpy(bytes, out.bytes, 32);
    return 0;
}

// 启动时把要用的键（类型都是 flt：温度 ℃、功率 W）找出来，之后每个周期只读这些。
static void smc_init(void) {
    io_service_t svc = IOServiceGetMatchingService(0, IOServiceMatching("AppleSMC"));
    if (!svc || IOServiceOpen(svc, mach_task_self(), 0, &smc_conn)) { smc_conn = 0; return; }
    smc_keyinfo_t ki = {0};
    unsigned char b[32];
    if (smc_read(FOURCC('#', 'K', 'E', 'Y'), &ki, b)) return;
    uint32_t total = ((uint32_t)b[0] << 24) | (b[1] << 16) | (b[2] << 8) | b[3];
    for (uint32_t i = 0; i < total && n_smc_keys < MAX_KEYS; i++) {
        smc_t in = {0}, out = {0};
        in.data8 = SMC_READ_INDEX;
        in.data32 = i;
        if (smc_call(&in, &out)) continue;
        // 只留面板用得到的：Tp*/Te* 管芯、Tg* GPU、Ta* ANE、TVS* 和 Ts* 机身、TPSP/TCHP/TIOP（M1 主板/机身邻近）、TB* 电池，整机功率 PPBR / PSTR 和适配器输入 PDTR。
        // 全部 T*、P* 键有两百多个，每个周期都读一遍没有必要
        static const char *KEEP[] = {"Tp", "Te", "Tg", "Ta", "TVS", "Ts", "TPSP", "TCHP", "TIOP", "TB", "PSTR", "PPBR", "PDTR"};
        char name[5] = {(char)(out.key >> 24), (char)(out.key >> 16), (char)(out.key >> 8), (char)out.key, 0};
        bool keep = false;
        for (size_t k = 0; k < sizeof(KEEP) / sizeof(KEEP[0]); k++) keep |= strncmp(name, KEEP[k], strlen(KEEP[k])) == 0;
        if (!keep) continue;
        smc_keyinfo_t info = {0};
        if (smc_read(out.key, &info, b) || info.dataType != FOURCC('f', 'l', 't', ' ')) continue;
        smc_keys[n_smc_keys].key = out.key;
        smc_keys[n_smc_keys++].info = info;
    }
}

// ---- 主循环 -----------------------------------------------------------------
static const char *cstr(CFStringRef s, char *buf, size_t n) {
    if (!s || !CFStringGetCString(s, buf, n, kCFStringEncodingUTF8)) buf[0] = 0;
    return buf;
}

static double now(void) {
    struct timeval tv;
    gettimeofday(&tv, NULL);
    return tv.tv_sec + tv.tv_usec / 1e6;
}

int main(int argc, char **argv) {
    double interval = argc >= 2 ? atof(argv[1]) : 5.0;
    if (interval < 0.5) interval = 0.5;

    int tok = 0;
    bool have_level = notify_register_check("com.apple.system.thermalpressurelevel", &tok) == NOTIFY_STATUS_OK;

    IOReportSubscriptionRef sub = NULL;
    CFMutableDictionaryRef subbed = NULL;
    CFDictionaryRef cpu = IOReportCopyChannelsInGroup(CFSTR("CPU Stats"), CFSTR("CPU Complex Performance States"), 0, 0, 0);
    if (cpu) {
        CFMutableDictionaryRef ch = CFDictionaryCreateMutableCopy(NULL, 0, cpu);
        // 每个核自己的档位停留时间（ECPU0、PCPU0…），用来算平均有几个核在跑
        CFDictionaryRef core = IOReportCopyChannelsInGroup(CFSTR("CPU Stats"), CFSTR("CPU Core Performance States"), 0, 0, 0);
        if (core) IOReportMergeChannels(ch, core, NULL);
        // GPU 在每个调频档位上停留的时间（通道名 GPUPH），和 CPU 簇同样的算法
        CFDictionaryRef gpu = IOReportCopyChannelsInGroup(CFSTR("GPU Stats"), CFSTR("GPU Performance States"), 0, 0, 0);
        if (gpu) IOReportMergeChannels(ch, gpu, NULL);
        sub = IOReportCreateSubscription(NULL, ch, &subbed, 0, NULL);
    }
    smc_init();
    hid_gpu_init();

    CFDictionaryRef prev = sub ? IOReportCreateSamples(sub, subbed, NULL) : NULL;
    double t_prev = now(), t_sched = t_prev;
    setvbuf(stdout, NULL, _IOLBF, 0);
    for (;;) {
        // 按固定时刻排，不累加每轮的耗时（以前睡满 interval 再读，实际每 5.1 秒一个点）
        t_sched += interval;
        double s = t_sched - now();
        if (s > 0) usleep((useconds_t)(s * 1e6));
        if (now() - t_sched > interval) t_sched = now();     // 睡眠醒来或卡住过：从现在重新排
        if (getppid() == 1) break;      // 启动它的 server.py 已经退出

        double t = now();
        printf("{\"ts\":%.3f,\"dt\":%.3f", t, t - t_prev);
        t_prev = t;

        uint64_t level = 0;
        if (have_level && notify_get_state(tok, &level) == NOTIFY_STATUS_OK) printf(",\"level\":%llu", level);
        else printf(",\"level\":null");

        // 每个通道一个数组：[[档位名, 这个周期里停留的时间], ...]。时间的单位各通道自己一致，只用来算比例。
        printf(",\"res\":{");
        CFDictionaryRef cur = sub ? IOReportCreateSamples(sub, subbed, NULL) : NULL;
        if (prev && cur) {
            CFDictionaryRef delta = IOReportCreateSamplesDelta(prev, cur, NULL);
            CFArrayRef arr = delta ? CFDictionaryGetValue(delta, CFSTR("IOReportChannels")) : NULL;
            int first = 1;
            for (CFIndex i = 0; arr && i < CFArrayGetCount(arr); i++) {
                CFDictionaryRef it = CFArrayGetValueAtIndex(arr, i);
                char name[64], st[64];
                cstr(IOReportChannelGetChannelName(it), name, sizeof name);
                // ECPU / PCPU 是按核的口径（簇里有核在跑时处于哪一档）；ECPM / PCPM 是簇电源域的口径，不要；GPUPH 是 GPU 的档位
                if (strstr(name, "CPU") == NULL && strcmp(name, "GPUPH") != 0) continue;
                printf("%s\"%s\":[", first ? "" : ",", name);
                first = 0;
                int32_t ns = IOReportStateGetCount(it);
                for (int32_t k = 0; k < ns; k++)
                    printf("%s[\"%s\",%lld]", k ? "," : "", cstr(IOReportStateGetNameForIndex(it, k), st, sizeof st),
                           (long long)IOReportStateGetResidency(it, k));
                printf("]");
            }
            if (delta) CFRelease(delta);
        }
        if (prev) CFRelease(prev);
        prev = cur;
        printf("}");

        printf(",\"smc\":{");
        int first = 1;
        for (int i = 0; smc_conn && i < n_smc_keys; i++) {
            unsigned char b[32];
            float f;
            if (smc_read(smc_keys[i].key, &smc_keys[i].info, b)) continue;
            memcpy(&f, b, 4);
            if (!(f > -200 && f < 2000)) continue;       // 顺带滤掉 NaN
            uint32_t k = smc_keys[i].key;
            printf("%s\"%c%c%c%c\":%.2f", first ? "" : ",", k >> 24, (k >> 16) & 255, (k >> 8) & 255, k & 255, f);
            first = 0;
        }
        printf("}");
        double hgpu = hid_gpu_temp();
        if (hgpu > 1 && hgpu < 150) printf(",\"hid_gpu\":%.2f", hgpu);
        printf("}\n");
        if (ferror(stdout)) break;      // 读的一方关掉了管道
    }
    return 0;
}
