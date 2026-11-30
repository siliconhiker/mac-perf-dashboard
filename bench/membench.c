// 内存延时与带宽基准，输出一份 JSON。
//   clang -O3 -o membench membench.c && ./membench > membench.json
//
// 延时：在不同大小的工作集上追指针，每次 load 的地址依赖上一次的结果，所以测到的是
//       “一次访存从发出到拿回数据”的完整延时。两种走法：
//         random —— 整个工作集里随机跳，大工作集下每次都伴随 TLB 缺失；
//         paged  —— 一页之内随机跳完再换下一页，TLB 几乎总是命中，只剩 cache 的代价。
// 带宽：每个线程在自己的数组上做顺序读、写、拷贝、triad，取多次里最快的一次。
// P 核 / E 核靠线程 QoS 选：USER_INTERACTIVE 落在 P 核，BACKGROUND 落在 E 核；
// 每一段都用内核记的 P 核周期占比（p_share）核对实际落点。
#include <libproc.h>
#include <mach/mach_time.h>
#include <pthread.h>
#include <pthread/qos.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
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
static atomic_int g_kernel, g_done, g_quit, g_round;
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

static void bandwidth(const char *label, const char *cluster, qos_class_t qos, int threads, int *first) {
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
    double pshare = 0;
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
    }
    printf(",\"p_share\":%.2f}", pshare);
    fflush(stdout);
    atomic_store(&g_quit, 1);
    for (int t = 0; t < threads; t++) { pthread_join(th[t], NULL); free(w[t].a); free(w[t].b); free(w[t].c); }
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
    for (int t = 1; t <= np; t *= 2) { snprintf(label, sizeof(label), "P 核 × %d", t); bandwidth(label, "P", QOS_CLASS_USER_INTERACTIVE, t, &first); }
    snprintf(label, sizeof(label), "全部 %d 核", np + ne);
    bandwidth(label, "all", QOS_CLASS_USER_INTERACTIVE, np + ne, &first);
    bandwidth("E 核 × 1", "E", QOS_CLASS_BACKGROUND, 1, &first);
    snprintf(label, sizeof(label), "E 核 × %d", ne);
    bandwidth(label, "E", QOS_CLASS_BACKGROUND, ne, &first);
    printf("\n  ]\n}\n");
    return 0;
}
