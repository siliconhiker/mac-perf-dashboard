// 内存延时与带宽基准，输出一份 JSON。
//   clang -O3 -o membench membench.c -framework CoreFoundation -lIOReport && ./membench > membench.json
//
// 延时：在不同大小的工作集上追指针，每次 load 的地址依赖上一次的结果，所以测到的是
//       “一次访存从发出到拿回数据”的完整延时。两种走法：
//         random —— 整个工作集里随机跳，大工作集下每次都伴随 TLB 缺失；
//         paged  —— 一页之内随机跳完再换下一页，TLB 几乎总是命中，只剩 cache 的代价。
// 带宽：每个线程在自己的数组上做顺序读、写、拷贝、triad，取多次里最快的一次（峰值）。
//       然后每个内核再持续跑约 1 秒，报两个数：程序自己数的持续带宽，和内存控制器在这段时间里统计的
//       读、写带宽（IOReport 的 PMP 组 “DCS BW”，不需要 root）。后者是独立于本程序记账的对照。
// P 核 / E 核靠线程 QoS 选：USER_INTERACTIVE 落在 P 核，BACKGROUND 落在 E 核；
// 每一段都用内核记的 P 核周期占比（p_share）核对实际落点。
// 后台 QoS 下 E 簇停在低频，测到的 E 核带宽偏低。所以另有两行“高频”：先起一个子进程用空转线程把
// P 核占满，测量线程用 utility QoS，被挤到 E 核上，这时 E 簇会升到最高档。
#include <CoreFoundation/CoreFoundation.h>
#include <libproc.h>
#include <mach/mach_time.h>
#include <pthread.h>
#include <pthread/qos.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <signal.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <sys/sysctl.h>
#include <unistd.h>

#define LINE 128            // M5 的缓存行是 128 字节，每行只放一个节点，避免一行里命中多次
#define PAGE 16384
typedef struct { uint32_t next; uint8_t pad[LINE - 4]; } node_t;

static double now_ns(void) {
    static mach_timebase_info_data_t tb;
    if (!tb.denom) mach_timebase_info(&tb);
    return (double)mach_absolute_time() * tb.numer / tb.denom;
}
static void rsnap(struct rusage_info_v6 *r) { proc_pid_rusage(getpid(), RUSAGE_INFO_V6, (rusage_info_t *)r); }
static uint64_t rng_state = 0x9E3779B97F4A7C15ULL;
static uint64_t rng(void) { rng_state ^= rng_state << 13; rng_state ^= rng_state >> 7; rng_state ^= rng_state << 17; return rng_state; }

// 把 idx[0..n) 串成一个环：idx[0] -> idx[1] -> ... -> idx[n-1] -> idx[0]
static void link_ring(node_t *a, uint32_t *idx, size_t n) {
    for (size_t i = 0; i < n; i++) a[idx[i]].next = idx[(i + 1) % n];
}
static void shuffle(uint32_t *v, size_t n) {
    for (size_t i = n - 1; i > 0; i--) { size_t j = rng() % (i + 1); uint32_t t = v[i]; v[i] = v[j]; v[j] = t; }
}
static void build(node_t *a, size_t n, int paged) {
    uint32_t *idx = malloc(n * sizeof(uint32_t));
    for (size_t i = 0; i < n; i++) idx[i] = (uint32_t)i;
    if (!paged) shuffle(idx, n);
    else {
        size_t per = PAGE / LINE, pages = (n + per - 1) / per;
        uint32_t *pg = malloc(pages * sizeof(uint32_t));
        for (size_t i = 0; i < pages; i++) pg[i] = (uint32_t)i;
        shuffle(pg, pages);                       // 页的先后也打乱，免得硬件预取器跟上
        size_t k = 0;
        for (size_t p = 0; p < pages; p++) {
            size_t base = (size_t)pg[p] * per, cnt = base + per <= n ? per : n - base, start = k;
            for (size_t i = 0; i < cnt; i++) idx[k++] = (uint32_t)(base + i);
            shuffle(idx + start, cnt);
        }
        free(pg);
    }
    link_ring(a, idx, n);
    free(idx);
}
__attribute__((noinline)) static uint32_t chase(const node_t *a, uint32_t p, uint64_t steps) {
    for (uint64_t i = 0; i < steps; i++) p = a[p].next;
    return p;
}

static void latency(const char *cluster, qos_class_t qos, node_t *arena, size_t max_bytes, int *first) {
    pthread_set_qos_class_self_np(qos, 0);
    for (int paged = 0; paged <= 1; paged++) {
        for (size_t bytes = 16 * 1024; bytes <= max_bytes; bytes *= 2) {
            size_t n = bytes / LINE;
            build(arena, n, paged);
            volatile uint32_t sink = chase(arena, 0, n < 2000000 ? n : 2000000);   // 预热：把工作集摸一遍
            uint64_t steps = 200000, total = 0;
            struct rusage_info_v6 r0, r1;
            rsnap(&r0);
            double t0 = now_ns(), t1 = t0, best = 1e30;
            while (t1 - t0 < 2.0e8) {             // 每个点至少跑 0.2 秒，分成若干小段
                double c0 = now_ns();
                sink = chase(arena, sink, steps);
                total += steps;
                t1 = now_ns();
                if (t1 - c0 < best) best = t1 - c0;   // 取最快的一段：被抢占或降频的段不算
            }
            rsnap(&r1);
            uint64_t cyc = r1.ri_cycles - r0.ri_cycles, pcyc = r1.ri_pcycles - r0.ri_pcycles;
            double avg_ns = (t1 - t0) / total, best_ns = best / steps;
            printf("%s\n    {\"cluster\":\"%s\",\"mode\":\"%s\",\"bytes\":%zu,\"ns\":%.3f,\"ns_avg\":%.3f,\"cycles\":%.2f,\"p_share\":%.2f}",
                   *first ? "" : ",", cluster, paged ? "paged" : "random", bytes,
                   best_ns, avg_ns, (double)cyc / total, cyc ? (double)pcyc / cyc : 0.0);
            *first = 0;
            fflush(stdout);
        }
    }
}

// ---- 带宽 ------------------------------------------------------------------
#define BW_N ((size_t)8 << 20)        // 每个数组 8M 个 double = 64 MB，远大于 L2
enum { K_READ, K_WRITE, K_COPY, K_TRIAD, K_COUNT };
static const char *KNAME[] = {"read", "write", "copy", "triad"};
static const int KSTREAMS[] = {1, 1, 2, 3};      // 每个元素碰几个数组（按 STREAM 的口径计字节）

typedef struct { double *a, *b, *c; qos_class_t qos; double sum; } warg_t;
static atomic_int g_kernel, g_done, g_quit, g_round, g_sustain;
static atomic_long g_passes;          // 持续模式下所有线程一共跑完了多少遍
static _Atomic double g_end;          // 本轮最后一个线程干完的时刻

// 读：按 64 位整数求和。按 double 求和会被浮点加法的串行依赖链卡在 16 GB/s，测到的是加法器而不是内存。
__attribute__((noinline)) static double k_read(const double *a) { const uint64_t *u = (const uint64_t *)a; uint64_t s = 0; for (size_t i = 0; i < BW_N; i++) s += u[i]; return (double)(s & 0xffff); }
__attribute__((noinline)) static void k_write(double *a, double v) { for (size_t i = 0; i < BW_N; i++) a[i] = v; }
__attribute__((noinline)) static void k_copy(double *a, const double *b) { for (size_t i = 0; i < BW_N; i++) a[i] = b[i]; }
__attribute__((noinline)) static void k_triad(double *a, const double *b, const double *c, double s) { for (size_t i = 0; i < BW_N; i++) a[i] = b[i] + s * c[i]; }

static void *worker(void *p) {
    warg_t *w = p;
    pthread_set_qos_class_self_np(w->qos, 0);
    int seen = 0;
    for (;;) {
        while (atomic_load(&g_round) == seen && !atomic_load(&g_quit)) ;   // 自旋等发令，保证所有线程同时起跑
        if (atomic_load(&g_quit)) return NULL;
        seen = atomic_load(&g_round);
        if (atomic_load(&g_sustain)) {                 // 持续模式：一直跑到主线程喊停，每跑完一遍记一次
            int k = atomic_load(&g_kernel);
            while (atomic_load(&g_sustain)) {
                switch (k) {
                    case K_READ:  w->sum += k_read(w->a); break;
                    case K_WRITE: k_write(w->a, 1.5); break;
                    case K_COPY:  k_copy(w->a, w->b); break;
                    case K_TRIAD: k_triad(w->a, w->b, w->c, 3.0); break;
                }
                atomic_fetch_add(&g_passes, 1);
            }
            atomic_fetch_add(&g_done, 1);
            continue;
        }
        switch (atomic_load(&g_kernel)) {
            case K_READ:  w->sum += k_read(w->a); break;
            case K_WRITE: k_write(w->a, 1.5); break;
            case K_COPY:  k_copy(w->a, w->b); break;
            case K_TRIAD: k_triad(w->a, w->b, w->c, 3.0); break;
        }
        double t = now_ns(), old = atomic_load(&g_end);
        while (t > old && !atomic_compare_exchange_weak(&g_end, &old, t)) ;
        atomic_fetch_add(&g_done, 1);
    }
}

// ---- 内存控制器自己统计的带宽 ---------------------------------------------------
// “AMCC RD” / “AMCC WR” 各是一张直方图：约每秒 4400 个采样，按当时的带宽落进 32 档，每档 4 GB/s。
// 取两次快照之间新增的采样，按每档中点加权求平均。最高一档是“128 GB/s 及以上”，顶到那里时平均值偏小。
typedef struct IOReportSubscription *IOReportSubscriptionRef;
extern CFDictionaryRef IOReportCopyChannelsInGroup(CFStringRef, CFStringRef, uint64_t, uint64_t, uint64_t);
extern IOReportSubscriptionRef IOReportCreateSubscription(void *, CFMutableDictionaryRef, CFMutableDictionaryRef *, uint64_t, CFTypeRef);
extern CFDictionaryRef IOReportCreateSamples(IOReportSubscriptionRef, CFMutableDictionaryRef, CFTypeRef);
extern CFDictionaryRef IOReportCreateSamplesDelta(CFDictionaryRef, CFDictionaryRef, CFTypeRef);
extern CFStringRef IOReportChannelGetChannelName(CFDictionaryRef);
extern int64_t IOReportSimpleGetIntegerValue(CFDictionaryRef, int32_t);
extern int32_t IOReportStateGetCount(CFDictionaryRef);
extern CFStringRef IOReportStateGetNameForIndex(CFDictionaryRef, int32_t);
extern int64_t IOReportStateGetResidency(CFDictionaryRef, int32_t);
static IOReportSubscriptionRef bw_sub;
static CFMutableDictionaryRef bw_subbed;
static int ctl_is_bytes;

static CFDictionaryRef ctl_channels(CFStringRef group, CFStringRef sub) {
    CFDictionaryRef ch = IOReportCopyChannelsInGroup(group, sub, 0, 0, 0);
    CFArrayRef arr = ch ? CFDictionaryGetValue(ch, CFSTR("IOReportChannels")) : NULL;
    if (arr && CFArrayGetCount(arr) > 0) return ch;
    if (ch) CFRelease(ch);
    return NULL;
}

static void ctl_init(void) {
    // M1 在 PMP / "DRAM Bandwidth" 下有精确字节计数（F0/F1/F2 RD/WR，无 30 GB/s 直方图截顶）；
    // M5 在 PMP / "DCS BW" 下（AMCC RD / AMCC WR，每档 4 GB/s，最高 128 GB/s）；
    // 若两者都没有再退回 PMP / "Bandwidth"（DCS RD / DCS WR 直方图）。
    CFDictionaryRef ch = ctl_channels(CFSTR("PMP"), CFSTR("DRAM Bandwidth"));
    if (ch) {
        ctl_is_bytes = 1;
    } else {
        ch = ctl_channels(CFSTR("PMP"), CFSTR("DCS BW"));
        if (!ch) ch = ctl_channels(CFSTR("PMP"), CFSTR("Bandwidth"));
    }
    if (ch) {
        bw_sub = IOReportCreateSubscription(NULL, CFDictionaryCreateMutableCopy(NULL, 0, ch), &bw_subbed, 0, NULL);
        CFRelease(ch);
    }
}
static CFDictionaryRef ctl_snap(void) { return bw_sub ? IOReportCreateSamples(bw_sub, bw_subbed, NULL) : NULL; }
// 两次快照之间控制器的平均读、写带宽（GB/s）。读不到时给 -1
static void ctl_rate(CFDictionaryRef s0, CFDictionaryRef s1, double dt_s, double *rd, double *wr) {
    *rd = *wr = -1;
    if (!s0 || !s1 || dt_s <= 0) return;
    CFDictionaryRef d = IOReportCreateSamplesDelta(s0, s1, NULL);
    CFArrayRef arr = d ? CFDictionaryGetValue(d, CFSTR("IOReportChannels")) : NULL;
    if (ctl_is_bytes) {
        double r = 0, w = 0;
        int found = 0;
        for (CFIndex i = 0; arr && i < CFArrayGetCount(arr); i++) {
            CFDictionaryRef it = CFArrayGetValueAtIndex(arr, i);
            char name[64] = "";
            CFStringRef n = IOReportChannelGetChannelName(it);
            if (n) CFStringGetCString(n, name, sizeof name, kCFStringEncodingUTF8);
            size_t len = strlen(name);
            int64_t v = IOReportSimpleGetIntegerValue(it, 0);
            if (len < 3 || v < 0) continue;
            if (!strcmp(name + len - 3, " RD")) { r += (double)v / 1e9 / dt_s; found = 1; }
            else if (!strcmp(name + len - 3, " WR")) { w += (double)v / 1e9 / dt_s; found = 1; }
        }
        if (found) { *rd = r; *wr = w; }
        if (d) CFRelease(d);
        return;
    }
    for (CFIndex i = 0; arr && i < CFArrayGetCount(arr); i++) {
        CFDictionaryRef it = CFArrayGetValueAtIndex(arr, i);
        char name[64] = "", st[64];
        CFStringRef n = IOReportChannelGetChannelName(it);
        if (n) CFStringGetCString(n, name, sizeof name, kCFStringEncodingUTF8);
        double *out = (!strcmp(name, "AMCC RD") || !strcmp(name, "DCS RD")) ? rd
                    : (!strcmp(name, "AMCC WR") || !strcmp(name, "DCS WR")) ? wr : NULL;
        if (!out) continue;
        double hits = 0, sum = 0, width = 0;
        for (int32_t k = 0; k < IOReportStateGetCount(it); k++) {
            CFStringRef sn = IOReportStateGetNameForIndex(it, k);
            if (!sn || !CFStringGetCString(sn, st, sizeof st, kCFStringEncodingUTF8)) continue;
            double top = atof(st);                      // 档名形如 "  4GB/s"，是这一档的上沿
            if (k == 0) width = top;
            double c = (double)IOReportStateGetResidency(it, k);
            hits += c;
            sum += c * (top - width / 2);
        }
        if (hits > 0) *out = sum / hits;
    }
    if (d) CFRelease(d);
}

static void *hog(void *arg) {
    pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
    for (volatile uint64_t x = 0;; x++) if ((x & 0xfffff) == 0 && getppid() == 1) exit(0);      // 父进程没了就自己退出
    return NULL;
}

// hogs > 0 时先起一个子进程，用这么多个最高 QoS 的空转线程把 P 核占住。放在子进程里，
// 本进程 rusage 的周期数和 P 核占比就只算测量线程自己的
static void bandwidth(const char *label, const char *cluster, qos_class_t qos, int threads, int hogs, int *first) {
    pid_t child = 0;
    if (hogs && (child = fork()) == 0) {
        pthread_t th;
        for (int i = 1; i < hogs; i++) pthread_create(&th, NULL, hog, NULL);
        hog(NULL);
    }
    if (hogs) usleep(300000);
    pthread_t th[16];
    warg_t w[16];
    atomic_store(&g_quit, 0);
    for (int t = 0; t < threads; t++) {
        w[t].qos = qos; w[t].sum = 0;
        w[t].a = malloc(BW_N * 8); w[t].b = malloc(BW_N * 8); w[t].c = malloc(BW_N * 8);
        for (size_t i = 0; i < BW_N; i++) { w[t].a[i] = 1.0; w[t].b[i] = 2.0; w[t].c[i] = 0.5; }   // 先把页都碰一遍
        pthread_create(&th[t], NULL, worker, &w[t]);
    }
    usleep(50000);
    printf("%s\n    {\"label\":\"%s\",\"cluster\":\"%s\",\"threads\":%d", *first ? "" : ",", label, cluster, threads);
    *first = 0;
    double pshare = 0, ghz = 0;
    for (int k = 0; k < K_COUNT; k++) {
        double best = 1e30;
        struct rusage_info_v6 r0, r1;
        rsnap(&r0);
        for (int rep = 0; rep < 8; rep++) {
            atomic_store(&g_done, 0);
            atomic_store(&g_kernel, k);
            atomic_store(&g_end, 0.0);
            double t0 = now_ns();
            atomic_fetch_add(&g_round, 1);
            while (atomic_load(&g_done) < threads) usleep(300);   // 主线程睡着等，不占核；结束时刻由工作线程自己记
            double dt = atomic_load(&g_end) - t0;
            if (dt < best) best = dt;
        }
        rsnap(&r1);
        uint64_t cyc = r1.ri_cycles - r0.ri_cycles;
        pshare += cyc ? (double)(r1.ri_pcycles - r0.ri_pcycles) / cyc / K_COUNT : 0;
        double gbs = (double)threads * KSTREAMS[k] * BW_N * 8 / best;     // 字节每纳秒 = GB/s
        printf(",\"%s\":%.2f", KNAME[k], gbs);

        // 持续约 1 秒：前 0.15 秒不计，让线程都跑起来、频率稳下来
        atomic_store(&g_done, 0);
        atomic_store(&g_sustain, 1);
        atomic_fetch_add(&g_round, 1);
        usleep(150000);
        struct rusage_info_v6 s0, s1;
        CFDictionaryRef c0 = ctl_snap();
        rsnap(&s0);
        long p0 = atomic_load(&g_passes);
        double ta = now_ns();
        usleep(1000000);
        long p1 = atomic_load(&g_passes);
        double tb = now_ns();
        rsnap(&s1);
        CFDictionaryRef c1 = ctl_snap();
        atomic_store(&g_sustain, 0);
        while (atomic_load(&g_done) < threads) usleep(300);
        double rd, wr;
        ctl_rate(c0, c1, (tb - ta) / 1e9, &rd, &wr);
        if (c0) CFRelease(c0);
        if (c1) CFRelease(c1);
        // 持续带宽按跑完的整遍数算，最后没跑完的半遍不计，会略偏低（1 秒里至少几十遍）
        printf(",\"%s_sus\":%.2f,\"%s_rd\":%.2f,\"%s_wr\":%.2f", KNAME[k], (double)(p1 - p0) * KSTREAMS[k] * BW_N * 8 / (tb - ta), KNAME[k], rd, KNAME[k], wr);
        ghz += (double)(s1.ri_cycles - s0.ri_cycles) / (tb - ta) / threads / K_COUNT;      // 每个线程平均每纳秒多少周期
    }
    printf(",\"p_share\":%.2f,\"ghz\":%.2f}", pshare, ghz);
    fflush(stdout);
    atomic_store(&g_quit, 1);
    for (int t = 0; t < threads; t++) { pthread_join(th[t], NULL); free(w[t].a); free(w[t].b); free(w[t].c); }
    if (child > 0) { kill(child, SIGKILL); waitpid(child, NULL, 0); }
}

static int sysi(const char *name) { int v = 0; size_t l = sizeof(v); sysctlbyname(name, &v, &l, NULL, 0); return v; }

int main(void) {
    int np = sysi("hw.perflevel0.logicalcpu"), ne = sysi("hw.perflevel1.logicalcpu");
    size_t max_bytes = (size_t)512 << 20;
    node_t *arena = malloc(max_bytes);
    if (!arena) return 2;
    memset(arena, 0, max_bytes);
    printf("{\n  \"line\":%d,\"page\":%d,\"n_p\":%d,\"n_e\":%d,\n  \"latency\":[", LINE, PAGE, np, ne);
    int first = 1;
    latency("P", QOS_CLASS_USER_INTERACTIVE, arena, max_bytes, &first);
    latency("E", QOS_CLASS_BACKGROUND, arena, max_bytes, &first);
    free(arena);
    printf("\n  ],\n  \"bandwidth\":[");
    first = 1;
    pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
    char label[64];
    ctl_init();
    // 没有负载时控制器读到的底数（别的进程的流量），页面上并排显示，不从各行里扣
    CFDictionaryRef i0 = ctl_snap();
    double ti0 = now_ns();
    usleep(1000000);
    CFDictionaryRef i1 = ctl_snap();
    double ti1 = now_ns();
    double idle_rd, idle_wr;
    ctl_rate(i0, i1, (ti1 - ti0) / 1e9, &idle_rd, &idle_wr);
    for (int t = 1; t <= np; t *= 2) { snprintf(label, sizeof(label), "P 核 × %d", t); bandwidth(label, "P", QOS_CLASS_USER_INTERACTIVE, t, 0, &first); }
    snprintf(label, sizeof(label), "全部 %d 核", np + ne);
    bandwidth(label, "all", QOS_CLASS_USER_INTERACTIVE, np + ne, 0, &first);
    // E 核高频：cluster 记成 "Ehigh"，和后台 QoS 的那两行分开
    bandwidth("E 核 × 1（高频）", "Ehigh", QOS_CLASS_UTILITY, 1, np, &first);
    snprintf(label, sizeof(label), "E 核 × %d（高频）", ne);
    bandwidth(label, "Ehigh", QOS_CLASS_UTILITY, ne, np, &first);
    bandwidth("E 核 × 1（后台）", "E", QOS_CLASS_BACKGROUND, 1, 0, &first);
    snprintf(label, sizeof(label), "E 核 × %d（后台）", ne);
    bandwidth(label, "E", QOS_CLASS_BACKGROUND, ne, 0, &first);
    printf("\n  ],\n  \"ctl_idle\":{\"rd\":%.2f,\"wr\":%.2f}\n}\n", idle_rd, idle_wr);
    return 0;
}
