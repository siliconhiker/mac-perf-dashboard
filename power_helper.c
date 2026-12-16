// 功耗分解面板的采集器。三种用法：
//
//   clang -O2 -o power_helper power_helper.c -framework CoreFoundation -framework IOKit \
//         -framework CoreGraphics -F/System/Library/PrivateFrameworks -framework DisplayServices -lIOReport
//   ./power_helper 5                  # 不需要 root。每 5 秒一行 JSON：SMC 各路功率（周期内每秒读一次取平均）、
//                                     # CLPC 的能耗模型、片上各域的能耗模型（有的芯片才有）、内存读写带宽、屏幕亮度、
//                                     # 磁盘和网络的累计字节数。由 power.py 启动并读取
//   ./power_helper --all 2            # 同上，但把所有 P、V、I 开头的 SMC 键都读出来。适配新芯片时用（tools/chip_probe.py）
//   ./power_helper --brightness [v]   # 打印当前亮度（0–1）；带参数时再把亮度设成 v。标定屏幕用
//   sudo ./power_helper --energy run/energy.json 5
//                                     # 需要 root。把 IOReport “Energy Model” 组各通道的平均功率写进文件。
//                                     # 不带 root 时这些计数器是冻结的（本机实测），带 root 也一样（2026-12-11 实测，见 docs/power.md）
//
// SMC 的功率键没有官方文档，哪个键对应哪个模块是在本机用阶跃负载对出来的，见 docs/power.md。
#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOKitLib.h>
#include <ifaddrs.h>
#include <net/if.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <sys/time.h>
#include <unistd.h>

extern int DisplayServicesGetBrightness(uint32_t, float *);
extern int DisplayServicesSetBrightness(uint32_t, float);
extern uint32_t CGMainDisplayID(void);
extern int CGGetOnlineDisplayList(uint32_t, uint32_t *, uint32_t *);
extern int CGDisplayIsBuiltin(uint32_t);
extern int CGDisplayIsAsleep(uint32_t);

// 内置屏的显示器号。外接屏当主屏时 CGMainDisplayID 指向外接屏，读亮度要明确找内置屏（和 SiLens 的 Displays.builtin 一样）。
// 没有内置屏（合盖接外接屏）时返回 0。顺带数出有没有一块屏醒着
static uint32_t builtin_display(int *any_on) {
    uint32_t ids[16], n = 0, b = 0;
    *any_on = 0;
    if (CGGetOnlineDisplayList(16, ids, &n) != 0) return 0;
    for (uint32_t i = 0; i < n; i++) {
        if (!CGDisplayIsAsleep(ids[i])) *any_on = 1;
        if (CGDisplayIsBuiltin(ids[i])) b = ids[i];
    }
    return b;
}

typedef struct IOReportSubscription *IOReportSubscriptionRef;
extern CFDictionaryRef IOReportCopyChannelsInGroup(CFStringRef, CFStringRef, uint64_t, uint64_t, uint64_t);
extern IOReportSubscriptionRef IOReportCreateSubscription(void *, CFMutableDictionaryRef, CFMutableDictionaryRef *, uint64_t, CFTypeRef);
extern CFDictionaryRef IOReportCreateSamples(IOReportSubscriptionRef, CFMutableDictionaryRef, CFTypeRef);
extern CFDictionaryRef IOReportCreateSamplesDelta(CFDictionaryRef, CFDictionaryRef, CFTypeRef);
extern CFStringRef IOReportChannelGetUnitLabel(CFDictionaryRef);
extern int64_t IOReportSimpleGetIntegerValue(CFDictionaryRef, int32_t);
extern CFStringRef IOReportChannelGetChannelName(CFDictionaryRef);
extern int32_t IOReportStateGetCount(CFDictionaryRef);
extern CFStringRef IOReportStateGetNameForIndex(CFDictionaryRef, int32_t);
extern int64_t IOReportStateGetResidency(CFDictionaryRef, int32_t);

// ---- SMC（结构和 thermal_helper.c 相同）---------------------------------------
typedef struct { char major, minor, build, reserved[1]; uint16_t release; } smc_vers_t;
typedef struct { uint16_t version, length; uint32_t cpuPLimit, gpuPLimit, memPLimit; } smc_plimit_t;
typedef struct { uint32_t dataSize, dataType; char dataAttributes; } smc_keyinfo_t;
typedef struct {
    uint32_t key; smc_vers_t vers; smc_plimit_t pLimitData; smc_keyinfo_t keyInfo;
    char result, status, data8; uint32_t data32; unsigned char bytes[32];
} smc_t;
enum { SMC_READ_BYTES = 5, SMC_READ_INDEX = 8, SMC_READ_KEYINFO = 9 };
#define FOURCC(a, b, c, d) (((uint32_t)(a) << 24) | ((b) << 16) | ((c) << 8) | (d))
#define MAX_KEYS 400
static int want_all;

static io_connect_t smc_conn;
static struct { uint32_t key; smc_keyinfo_t info; double sum; int n; } keys[MAX_KEYS];
static int n_keys;

static int smc_call(smc_t *in, smc_t *out) {
    size_t n = sizeof(*out);
    return IOConnectCallStructMethod(smc_conn, 2, in, sizeof(*in), out, &n) || out->result;
}

// 要读的键：整机和主电源轨的几个总量，加上名字形如 PP?b / PP?l / PR?b / PR?l 的各路电源轨
// （b、l 按惯例是 buck 和 LDO；本机一共 29 个）。全部是 flt 类型，单位 W。
static bool wanted(const char *k) {
    static const char *EXACT[] = {"PPBR", "PSTR", "PDTR", "PMVC", "PHPS", "Pb0f"};
    for (size_t i = 0; i < sizeof(EXACT) / sizeof(EXACT[0]); i++)
        if (!strcmp(k, EXACT[i])) return true;
    // --all：适配新芯片时用（tools/chip_probe.py），所有 P、V、I 开头的浮点键都读
    if (want_all) return k[0] == 'P' || k[0] == 'V' || k[0] == 'I';
    return k[0] == 'P' && (k[1] == 'P' || k[1] == 'R') && (k[3] == 'b' || k[3] == 'l') && strcmp(k, "PPBR");
}

static void smc_init(void) {
    io_service_t svc = IOServiceGetMatchingService(0, IOServiceMatching("AppleSMC"));
    if (!svc || IOServiceOpen(svc, mach_task_self(), 0, &smc_conn)) { smc_conn = 0; return; }
    smc_t in = {0}, out = {0};
    in.key = FOURCC('#', 'K', 'E', 'Y');
    in.data8 = SMC_READ_KEYINFO;
    if (smc_call(&in, &out)) return;
    in.keyInfo = out.keyInfo;
    in.data8 = SMC_READ_BYTES;
    if (smc_call(&in, &out)) return;
    uint32_t total = ((uint32_t)out.bytes[0] << 24) | (out.bytes[1] << 16) | (out.bytes[2] << 8) | out.bytes[3];
    for (uint32_t i = 0; i < total && n_keys < MAX_KEYS; i++) {
        smc_t a = {0}, b = {0};
        a.data8 = SMC_READ_INDEX;
        a.data32 = i;
        if (smc_call(&a, &b)) continue;
        char name[5] = {(char)(b.key >> 24), (char)(b.key >> 16), (char)(b.key >> 8), (char)b.key, 0};
        if (!wanted(name)) continue;
        smc_t c = {0}, d = {0};
        c.key = b.key;
        c.data8 = SMC_READ_KEYINFO;
        if (smc_call(&c, &d) || d.keyInfo.dataType != FOURCC('f', 'l', 't', ' ')) continue;
        keys[n_keys].key = b.key;
        keys[n_keys++].info = d.keyInfo;
    }
}

static void smc_accumulate(void) {
    for (int i = 0; i < n_keys; i++) {
        smc_t in = {0}, out = {0};
        in.key = keys[i].key;
        in.keyInfo = keys[i].info;
        in.data8 = SMC_READ_BYTES;
        if (smc_call(&in, &out)) continue;
        float f;
        memcpy(&f, out.bytes, 4);
        if (!(f > -500 && f < 500)) continue;       // 顺带滤掉 NaN
        keys[i].sum += f;
        keys[i].n++;
    }
}

// ---- USB-C 口向外供电 ---------------------------------------------------------
// AppleSmartBattery 的 PowerOutDetails：每个正在向外供电的口一项，Watts 是 mW。没接设备时数组是空的。
static io_service_t battery_service(void) {
    static io_service_t batt;
    if (!batt) batt = IOServiceGetMatchingService(0, IOServiceMatching("AppleSmartBattery"));
    return batt;
}

static double usb_out_watts(void) {
    io_service_t batt = battery_service();
    if (!batt) return 0;
    CFArrayRef arr = IORegistryEntryCreateCFProperty(batt, CFSTR("PowerOutDetails"), NULL, 0);
    double w = 0;
    if (arr && CFGetTypeID(arr) == CFArrayGetTypeID())
        for (CFIndex i = 0; i < CFArrayGetCount(arr); i++) {
            CFDictionaryRef d = CFArrayGetValueAtIndex(arr, i);
            long long mw = 0;
            CFNumberRef n = CFGetTypeID(d) == CFDictionaryGetTypeID() ? CFDictionaryGetValue(d, CFSTR("Watts")) : NULL;
            if (n && CFNumberGetValue(n, kCFNumberLongLongType, &mw) && mw > 0 && mw < 200000) w += mw / 1000.0;
        }
    if (arr) CFRelease(arr);
    return w;
}

// AppleSmartBattery 的 ExternalConnected：接着电源（含充电）为 1，用电池为 0，读不到（台式机）为 -1。
// 适配器输入 PDTR 偶尔短暂读到 0 时靠它补判接电源。以前用“电池端 PPBR 小于 0.5 W”补判，
// 但 M5 的 PPBR 接电源、电池不充不放时也读 0.6–1.3 W（零点偏置），永远判不出来
static int external_connected(void) {
    io_service_t batt = battery_service();
    if (!batt) return -1;
    CFTypeRef v = IORegistryEntryCreateCFProperty(batt, CFSTR("ExternalConnected"), NULL, 0);
    int r = v && CFGetTypeID(v) == CFBooleanGetTypeID() ? CFBooleanGetValue(v) : -1;
    if (v) CFRelease(v);
    return r;
}

// ---- 磁盘和网络的累计字节数 ----------------------------------------------------
static void disk_bytes(long long *rd, long long *wr) {
    *rd = *wr = 0;
    io_iterator_t it;
    if (IOServiceGetMatchingServices(0, IOServiceMatching("IOBlockStorageDriver"), &it)) return;
    for (io_object_t o; (o = IOIteratorNext(it)); IOObjectRelease(o)) {
        CFDictionaryRef st = IORegistryEntryCreateCFProperty(o, CFSTR("Statistics"), NULL, 0);
        if (!st) continue;
        long long v;
        CFNumberRef n = CFDictionaryGetValue(st, CFSTR("Bytes (Read)"));
        if (n && CFNumberGetValue(n, kCFNumberLongLongType, &v)) *rd += v;
        n = CFDictionaryGetValue(st, CFSTR("Bytes (Write)"));
        if (n && CFNumberGetValue(n, kCFNumberLongLongType, &v)) *wr += v;
        CFRelease(st);
    }
    IOObjectRelease(it);
}

// 物理网口（en*）的收发字节数。计数器是 32 位的，会回绕，由读的一方按模 2^32 求差
static void net_bytes(unsigned *in, unsigned *out) {
    *in = *out = 0;
    struct ifaddrs *ifa0;
    if (getifaddrs(&ifa0)) return;
    for (struct ifaddrs *a = ifa0; a; a = a->ifa_next) {
        if (!a->ifa_addr || a->ifa_addr->sa_family != AF_LINK || strncmp(a->ifa_name, "en", 2) || !a->ifa_data) continue;
        struct if_data *d = a->ifa_data;
        *in += d->ifi_ibytes;
        *out += d->ifi_obytes;
    }
    freeifaddrs(ifa0);
}

// ---- CLPC 的隐藏能耗通道 -------------------------------------------------------
// macOS 27 上 “Energy Model” 组的计数器要私有 entitlement 才会刷新（带 root 也不行，本机实测）。
// AppleCLPC 驱动另有一组不出现在 IOReportCopyAllChannels 里的能耗通道，知道通道号就能订阅，不需要 root。
// 做法和通道号来自 macmon（src/clpc.rs、docs/clpc-discovery.md）：通道号 = (表内序号 << 32) | 32 位标识，
// 是它从固件里逆出来的，每种芯片、每个大版本都不一样。下面按驱动的包名收了两种，都是 macOS 27 下的：
// M1（T8103）和 M5（T8142）。别的芯片没有通道号，这一组就不读，页面上对照用的模型值是空的。
// 这些数是芯片自己按模型算的能耗，不是传感器。
static const char *CLPC_NAMES[6] = {"cpu", "gpu", "ane", "dram", "dcs", "pkg"};
static const struct { const char *bundle; uint64_t ids[6]; } CLPC_27[] = {
    {"com.apple.driver.AppleT8103CLPCv3",
     {0x102cdd31f2ULL, 0x1921becf42ULL, 0x180667fb81ULL, 0x1ac0c20839ULL, 0x1b31d3e1e7ULL, 0x09d6858d06ULL}},
    {"com.apple.driver.AppleT8142CLPC",
     {0x1043708744ULL, 0x196a010933ULL, 0x18bc5efdf0ULL, 0x1ae13633aaULL, 0x1b2b8d7fecULL, 0x09a65ab9a8ULL}},
};

static CFNumberRef num64(int64_t v) { return CFNumberCreate(NULL, kCFNumberSInt64Type, &v); }

static CFMutableDictionaryRef clpc_channels(void) {
    io_service_t svc = IOServiceGetMatchingService(0, IOServiceMatching("AppleCLPC"));
    if (!svc) return NULL;
    uint64_t driver = 0;
    char bundle[128] = "", os[32] = "";
    size_t n = sizeof os;
    CFStringRef b = IORegistryEntryCreateCFProperty(svc, CFSTR("CFBundleIdentifier"), NULL, 0);
    if (b && CFGetTypeID(b) == CFStringGetTypeID()) CFStringGetCString(b, bundle, sizeof bundle, kCFStringEncodingUTF8);
    if (b) CFRelease(b);
    sysctlbyname("kern.osproductversion", os, &n, NULL, 0);
    // 换了芯片或者系统大版本，通道号就对不上了，宁可不读
    if (IORegistryEntryGetRegistryEntryID(svc, &driver) || strncmp(os, "27.", 3))
        return NULL;
    const uint64_t *ids = NULL;
    for (size_t i = 0; i < sizeof(CLPC_27) / sizeof(CLPC_27[0]); i++)
        if (!strcmp(bundle, CLPC_27[i].bundle)) { ids = CLPC_27[i].ids; break; }
    if (!ids) return NULL;
    CFMutableArrayRef arr = CFArrayCreateMutable(NULL, 0, &kCFTypeArrayCallBacks);
    for (size_t i = 0; i < 6; i++) {
        // IOReportTypes.h：简单整数、功率类、一个元素；单位 nJ
        CFTypeRef leg[3] = {num64(ids[i]), num64(1LL | (2LL << 16) | (1LL << 32)),
                            CFStringCreateWithCString(NULL, CLPC_NAMES[i], kCFStringEncodingUTF8)};
        CFArrayRef legend = CFArrayCreate(NULL, leg, 3, &kCFTypeArrayCallBacks);
        CFTypeRef ik[1] = {CFSTR("IOReportChannelUnit")}, iv[1] = {num64((3LL << 56) | (118LL << 32))};
        CFDictionaryRef info = CFDictionaryCreate(NULL, ik, iv, 1, &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
        CFTypeRef k[6] = {CFSTR("DriverID"), CFSTR("DriverName"), CFSTR("IOReportGroupName"), CFSTR("IOReportSubGroupName"),
                          CFSTR("IOReportChannelInfo"), CFSTR("LegendChannel")};
        CFTypeRef v[6] = {num64(driver), CFSTR("AppleCLPC"), CFSTR("CLPC"), CFSTR("Energy Counters"), info, legend};
        CFDictionaryRef d = CFDictionaryCreate(NULL, k, v, 6, &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
        CFArrayAppendValue(arr, CFDictionaryCreateMutableCopy(NULL, 0, d));     // IOReport 会往通道字典里写缓存，要可变的
    }
    CFMutableDictionaryRef want = CFDictionaryCreateMutable(NULL, 0, &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    CFDictionarySetValue(want, CFSTR("IOReportChannels"), arr);
    return want;
}

// ---- 内存控制器统计的读、写带宽 -------------------------------------------------
// IOReport 的 PMP 组 “DCS BW”（不需要 root）：每个通道是一张直方图，一个采样按当时的带宽落进某一档。
// “AMCC RD / WR” 是总量，但每档 4 GB/s，日常使用时几乎全落在最低一档，按中点算会一直显示 2 GB/s 左右。
// 所以轻载时改用各个访问方（PACC0、EACC0、AGX、DISP、ANS……，每档 1 GB/s）分别求平均再相加，最低一档按 0 算
// （空闲的访问方确实接近 0，会略偏小）；总量直方图的平均超过 8 GB/s 时用总量（那时各档中点的误差已经不大）。
static IOReportSubscriptionRef bw_sub;
static CFMutableDictionaryRef bw_subbed;
static CFDictionaryRef bw_prev;
static int bw_is_bytes;     // 1：PMP / DRAM Bandwidth 精确字节计数（M1，无上限截顶）；0：直方图（M5 DCS BW 等）

// 子组不存在时 IOReportCopyChannelsInGroup 返回的是空字典而不是 NULL，要看里面有没有通道
static CFDictionaryRef channels_in(CFStringRef group, CFStringRef sub) {
    CFDictionaryRef ch = IOReportCopyChannelsInGroup(group, sub, 0, 0, 0);
    CFArrayRef arr = ch ? CFDictionaryGetValue(ch, CFSTR("IOReportChannels")) : NULL;
    if (arr && CFGetTypeID(arr) == CFArrayGetTypeID() && CFArrayGetCount(arr) > 0) return ch;
    if (ch) CFRelease(ch);
    return NULL;
}

static void bw_init(void) {
    // 优先用 M1 的 “DRAM Bandwidth” 子组（F0/F1/F2 RD/WR，单位字节，轻载精确、重载不截顶）；
    // 没有时退回 M5 的 “DCS BW” 直方图（AMCC RD / WR，每档 4 GB/s），再退回 “Bandwidth” 直方图（DCS RD / WR，单向 30 GB/s 上限）
    CFDictionaryRef ch = channels_in(CFSTR("PMP"), CFSTR("DRAM Bandwidth"));
    if (ch) {
        bw_is_bytes = 1;
    } else {
        ch = channels_in(CFSTR("PMP"), CFSTR("DCS BW"));
        if (!ch) ch = channels_in(CFSTR("PMP"), CFSTR("Bandwidth"));
    }
    if (ch) {
        bw_sub = IOReportCreateSubscription(NULL, CFDictionaryCreateMutableCopy(NULL, 0, ch), &bw_subbed, 0, NULL);
        CFRelease(ch);
    }
    if (bw_sub) bw_prev = IOReportCreateSamples(bw_sub, bw_subbed, NULL);
}

// 上次调用以来的平均读、写带宽（GB/s）；读不到返回 0
static int bw_rate(double dt, double *rd, double *wr) {
    if (!bw_sub || dt <= 0) return 0;
    CFDictionaryRef cur = IOReportCreateSamples(bw_sub, bw_subbed, NULL);
    CFDictionaryRef d = bw_prev && cur ? IOReportCreateSamplesDelta(bw_prev, cur, NULL) : NULL;
    CFArrayRef arr = d ? CFDictionaryGetValue(d, CFSTR("IOReportChannels")) : NULL;
    if (bw_is_bytes) {
        double r = 0, w = 0;
        for (CFIndex i = 0; arr && i < CFArrayGetCount(arr); i++) {
            CFDictionaryRef it = CFArrayGetValueAtIndex(arr, i);
            char name[64] = "";
            CFStringRef n = IOReportChannelGetChannelName(it);
            if (n) CFStringGetCString(n, name, sizeof name, kCFStringEncodingUTF8);
            size_t len = strlen(name);
            int64_t v = IOReportSimpleGetIntegerValue(it, 0);
            if (v <= 0 || len < 3) continue;
            if (!strcmp(name + len - 3, " RD")) r += (double)v / 1e9 / dt;
            else if (!strcmp(name + len - 3, " WR")) w += (double)v / 1e9 / dt;
        }
        if (d) CFRelease(d);
        if (bw_prev) CFRelease(bw_prev);
        bw_prev = cur;
        if (!arr) return 0;
        *rd = r; *wr = w;
        return 1;
    }
    double tot[2] = {-1, -1}, agents[2] = {0, 0};
    int tot_fine = 0, have_agents = 0;      // 总量通道的档够细（不超过 1 GB/s）时直接用它
    for (CFIndex i = 0; arr && i < CFArrayGetCount(arr); i++) {
        CFDictionaryRef it = CFArrayGetValueAtIndex(arr, i);
        char name[64] = "", st[64];
        CFStringRef n = IOReportChannelGetChannelName(it);
        if (n) CFStringGetCString(n, name, sizeof name, kCFStringEncodingUTF8);
        size_t len = strlen(name);
        if (len < 4 || strstr(name, "RD+") || strstr(name, " RT ")) continue;      // 读写合计、实时子类都是重复计数
        int dir = !strcmp(name + len - 3, " RD") ? 0 : !strcmp(name + len - 3, " WR") ? 1 : -1;
        if (dir < 0) continue;
        int amcc = !strncmp(name, "AMCC ", 5) || !strncmp(name, "DCS ", 4);
        double hits = 0, sum = 0, width = 0;
        for (int32_t k = 0; k < IOReportStateGetCount(it); k++) {
            CFStringRef sn = IOReportStateGetNameForIndex(it, k);
            if (!sn || !CFStringGetCString(sn, st, sizeof st, kCFStringEncodingUTF8)) continue;
            double top = atof(st);                      // 档名形如 "  4GB/s"，是这一档的上沿
            if (k == 0) width = top;
            double c = (double)IOReportStateGetResidency(it, k);
            hits += c;
            sum += c * (k == 0 && (!amcc || top <= 1.0) ? 0 : top - width / 2);
        }
        if (hits <= 0) continue;
        if (amcc) { tot[dir] = sum / hits; if (width > 0 && width <= 1.0) tot_fine = 1; }
        else { agents[dir] += sum / hits; have_agents = 1; }
    }
    if (d) CFRelease(d);
    if (bw_prev) CFRelease(bw_prev);
    bw_prev = cur;
    if (!arr) return 0;
    int use_tot = tot_fine || !have_agents;
    *rd = use_tot || tot[0] > 8 ? (tot[0] < 0 ? 0 : tot[0]) : agents[0];
    *wr = use_tot || tot[1] > 8 ? (tot[1] < 0 ? 0 : tot[1]) : agents[1];
    return 1;
}

// ---- 片上各域的能耗模型（PMP / Energy Counters）------------------------------------
// M1（T8103）上这一组不带 root 就是活的：SOC_REST、DISP、GPU SRAM、媒体引擎等片上各域的能耗，用来对照解释“主轨其余”。
// M5 上没有这个子组（只有冻结的 “Energy Model”），那就不读。
static CFMutableDictionaryRef pmp_channels(void) {
    CFDictionaryRef ch = channels_in(CFSTR("PMP"), CFSTR("Energy Counters"));
    if (!ch) return NULL;
    CFMutableDictionaryRef want = CFDictionaryCreateMutableCopy(NULL, 0, ch);
    CFRelease(ch);
    return want;
}

static double now(void) {
    struct timeval tv;
    gettimeofday(&tv, NULL);
    return tv.tv_sec + tv.tv_usec / 1e6;
}

// 睡到时刻 t（gettimeofday 的秒）。采样按固定时刻排，不用“睡 interval 秒”，否则每轮读数花的时间会累加，点距越拉越长
static void sleep_until(double t) {
    double s = t - now();
    if (s > 0) usleep((useconds_t)(s * 1e6));
}

static const char *cstr(CFStringRef s, char *buf, size_t n) {
    if (!s || !CFStringGetCString(s, buf, n, kCFStringEncodingUTF8)) buf[0] = 0;
    return buf;
}

// ---- --energy：IOReport 的能耗模型，写成 {"ts","dt","uid","watts":{通道:W}} ----------
static int energy_loop(const char *path, double interval) {
    CFDictionaryRef ch = IOReportCopyChannelsInGroup(CFSTR("Energy Model"), NULL, 0, 0, 0);
    if (!ch) { fprintf(stderr, "没有 Energy Model 组\n"); return 1; }
    CFMutableDictionaryRef subbed = NULL;
    IOReportSubscriptionRef sub = IOReportCreateSubscription(NULL, CFDictionaryCreateMutableCopy(NULL, 0, ch), &subbed, 0, NULL);
    if (!sub) { fprintf(stderr, "订阅失败\n"); return 1; }
    CFDictionaryRef prev = IOReportCreateSamples(sub, subbed, NULL);
    double t_prev = now();
    char tmp[1024];
    snprintf(tmp, sizeof tmp, "%s.tmp", path);
    for (;;) {
        usleep((useconds_t)(interval * 1e6));
        CFDictionaryRef cur = IOReportCreateSamples(sub, subbed, NULL);
        double t = now(), dt = t - t_prev;
        CFDictionaryRef delta = IOReportCreateSamplesDelta(prev, cur, NULL);
        CFArrayRef arr = delta ? CFDictionaryGetValue(delta, CFSTR("IOReportChannels")) : NULL;
        FILE *f = fopen(tmp, "w");
        if (!f) { perror(tmp); return 1; }
        fprintf(f, "{\"ts\":%.3f,\"dt\":%.3f,\"uid\":%d,\"watts\":{", t, dt, (int)getuid());
        int first = 1;
        for (CFIndex i = 0; arr && i < CFArrayGetCount(arr); i++) {
            CFDictionaryRef it = CFArrayGetValueAtIndex(arr, i);
            char name[64], unit[16];
            cstr(IOReportChannelGetChannelName(it), name, sizeof name);
            cstr(IOReportChannelGetUnitLabel(it), unit, sizeof unit);
            // 每核的细分通道（ECPU0、PCPUDTL012…）有一百多个，面板只用汇总的那些
            if (strstr(name, "DTL") || strstr(name, "_SRAM") || (strstr(name, "CPU") && strpbrk(name + strlen(name) - 1, "0123456789"))) continue;
            double scale = unit[0] == 'm' ? 1e-3 : unit[0] == 'u' ? 1e-6 : unit[0] == 'n' ? 1e-9 : 0;
            if (!scale) continue;
            fprintf(f, "%s\"%s\":%.4f", first ? "" : ",", name, IOReportSimpleGetIntegerValue(it, 0) * scale / dt);
            first = 0;
        }
        fprintf(f, "}}\n");
        fclose(f);
        rename(tmp, path);
        if (delta) CFRelease(delta);
        CFRelease(prev);
        prev = cur;
        t_prev = t;
    }
}

int main(int argc, char **argv) {
    if (argc >= 2 && !strcmp(argv[1], "--brightness")) {
        float b = -1;
        int on;
        uint32_t d = builtin_display(&on);
        if (!d || DisplayServicesGetBrightness(d, &b)) return 1;
        printf("%.4f\n", b);
        return argc >= 3 ? DisplayServicesSetBrightness(d, atof(argv[2])) : 0;
    }
    if (argc >= 3 && !strcmp(argv[1], "--energy"))
        return energy_loop(argv[2], argc >= 4 ? atof(argv[3]) : 5.0);

    if (argc >= 2 && !strcmp(argv[1], "--all")) { want_all = 1; argv++; argc--; }
    double interval = argc >= 2 ? atof(argv[1]) : 5.0;
    if (interval < 1) interval = 1;
    smc_init();
    setvbuf(stdout, NULL, _IOLBF, 0);
    IOReportSubscriptionRef sub = NULL;
    CFMutableDictionaryRef subbed = NULL;
    CFMutableDictionaryRef want = clpc_channels();
    if (want) sub = IOReportCreateSubscription(NULL, want, &subbed, 0, NULL);
    CFDictionaryRef prev = sub ? IOReportCreateSamples(sub, subbed, NULL) : NULL;
    IOReportSubscriptionRef pmp_sub = NULL;
    CFMutableDictionaryRef pmp_subbed = NULL, pmp_want = pmp_channels();
    if (pmp_want) pmp_sub = IOReportCreateSubscription(NULL, pmp_want, &pmp_subbed, 0, NULL);
    CFDictionaryRef pmp_prev = pmp_sub ? IOReportCreateSamples(pmp_sub, pmp_subbed, NULL) : NULL;
    bw_init();
    double t_prev = now(), t_sched = t_prev;
    for (;;) {
        // SMC 的功率键是瞬时值，负载一抖就差出几瓦，所以周期内每秒读一次，报平均。
        // 读的时刻按 t_sched 往后排（每秒一次，第 interval 秒报），这样 5 秒就是 5 秒；
        // 以前每次睡满 1 秒再读，读数本身的耗时累加起来，实际每 5.5 秒才出一个点
        double t_end = t_sched + interval, tick = t_sched, usb_sum = 0;
        int usb_n = 0;
        do {
            tick = tick + 1.0 < t_end ? tick + 1.0 : t_end;
            sleep_until(tick);
            smc_accumulate();
            usb_sum += usb_out_watts();
            usb_n++;
        } while (tick < t_end);
        t_sched = t_end;
        if (now() - t_sched > interval) t_sched = now();     // 睡眠醒来或卡住过：从现在重新排，不补点
        if (getppid() == 1) break;      // 启动它的 server.py 已经退出

        double t = now();
        double dt = t - t_prev;
        printf("{\"ts\":%.3f,\"dt\":%.3f", t, dt);
        t_prev = t;
        CFDictionaryRef cur = sub ? IOReportCreateSamples(sub, subbed, NULL) : NULL;
        if (prev && cur) {
            CFDictionaryRef delta = IOReportCreateSamplesDelta(prev, cur, NULL);
            CFArrayRef arr = delta ? CFDictionaryGetValue(delta, CFSTR("IOReportChannels")) : NULL;
            printf(",\"clpc\":{");
            for (CFIndex i = 0; arr && i < CFArrayGetCount(arr); i++) {
                CFDictionaryRef it = CFArrayGetValueAtIndex(arr, i);
                char name[64];
                double w = IOReportSimpleGetIntegerValue(it, 0) * 1e-9 / dt;       // 单位 nJ
                if (!(w >= 0 && w < 500)) w = 0;        // 计数器复位时增量是负的
                printf("%s\"%s\":%.4f", i ? "," : "", cstr(IOReportChannelGetChannelName(it), name, sizeof name), w);
            }
            printf("}");
            if (delta) CFRelease(delta);
        }
        if (prev) CFRelease(prev);
        prev = cur;
        CFDictionaryRef pmp_cur = pmp_sub ? IOReportCreateSamples(pmp_sub, pmp_subbed, NULL) : NULL;
        if (pmp_prev && pmp_cur) {
            CFDictionaryRef delta = IOReportCreateSamplesDelta(pmp_prev, pmp_cur, NULL);
            CFArrayRef arr = delta ? CFDictionaryGetValue(delta, CFSTR("IOReportChannels")) : NULL;
            printf(",\"pmp\":{");
            int first = 1;
            for (CFIndex i = 0; arr && i < CFArrayGetCount(arr); i++) {
                CFDictionaryRef it = CFArrayGetValueAtIndex(arr, i);
                char name[64], unit[16];
                cstr(IOReportChannelGetChannelName(it), name, sizeof name);
                cstr(IOReportChannelGetUnitLabel(it), unit, sizeof unit);
                if (!name[0] || !strncmp(name, "ECORE", 5) || !strncmp(name, "PCORE", 5)) continue;     // 每核的细分不要
                double scale = unit[0] == 'm' ? 1e-3 : unit[0] == 'u' ? 1e-6 : unit[0] == 'n' ? 1e-9 : 0;
                if (!scale) continue;
                double w = IOReportSimpleGetIntegerValue(it, 0) * scale / dt;
                if (!(w >= 0 && w < 500)) w = 0;
                printf("%s\"%s\":%.4f", first ? "" : ",", name, w);
                first = 0;
            }
            printf("}");
            if (delta) CFRelease(delta);
        }
        if (pmp_prev) CFRelease(pmp_prev);
        pmp_prev = pmp_cur;
        float br = -1;
        int screen_on = 0;
        uint32_t bd = builtin_display(&screen_on);
        if (bd && DisplayServicesGetBrightness(bd, &br) == 0) printf(",\"bright\":%.4f", br);
        else printf(",\"bright\":null");
        printf(",\"screen_on\":%d", screen_on);
        long long rd, wr;
        unsigned ni, no;
        disk_bytes(&rd, &wr);
        net_bytes(&ni, &no);
        printf(",\"usb_out_w\":%.3f", usb_n ? usb_sum / usb_n : 0.0);
        int ext = external_connected();
        if (ext >= 0) printf(",\"external\":%d", ext);
        double mem_rd, mem_wr;
        if (bw_rate(dt, &mem_rd, &mem_wr)) printf(",\"mem_rd\":%.3f,\"mem_wr\":%.3f", mem_rd, mem_wr);
        printf(",\"disk_r\":%lld,\"disk_w\":%lld,\"net_in\":%u,\"net_out\":%u,\"smc\":{", rd, wr, ni, no);
        int first = 1;
        for (int i = 0; i < n_keys; i++) {
            if (!keys[i].n) continue;
            uint32_t k = keys[i].key;
            printf("%s\"%c%c%c%c\":%.4f", first ? "" : ",", k >> 24, (k >> 16) & 255, (k >> 8) & 255, k & 255, keys[i].sum / keys[i].n);
            first = 0;
            keys[i].sum = 0;
            keys[i].n = 0;
        }
        printf("}}\n");
        if (ferror(stdout)) break;      // 读的一方关掉了管道
    }
    return 0;
}
