// 核的微架构探针：流水线宽度、各类执行端口数、乱序窗口大小。输出 JSON。
//   python3 gen_uarch.py && clang -O2 -o uarch uarch.c uarch_asm.S && ./uarch > uarch.json
// 周期数和指令数取自内核给本进程记的账，和频率无关。P/E 核靠线程 QoS 选，并用 p_share 核对落点。
#include <libproc.h>
#include <pthread.h>
#include <pthread/qos.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <unistd.h>
#include "uarch_gen.h"

#define NEL(a) (sizeof(a) / sizeof((a)[0]))
static void rsnap(struct rusage_info_v6 *r) { proc_pid_rusage(getpid(), RUSAGE_INFO_V6, (rusage_info_t *)r); }
static uint64_t rs = 0x9E3779B97F4A7C15ULL;
static uint64_t rng(void) { rs ^= rs << 13; rs ^= rs >> 7; rs ^= rs << 17; return rs; }
static void ring(uint64_t *a, size_t n) {          // Sattolo：一个长度为 n 的随机单环
    for (size_t i = 0; i < n; i++) a[i] = i;
    for (size_t i = n - 1; i > 0; i--) { size_t j = rng() % i; uint64_t t = a[i]; a[i] = a[j]; a[j] = t; }
}

static void throughput(const char *cluster, int *first) {
    static uint64_t buf[64] = {1};
    for (size_t t = 0; t < NEL(TPS); t++) {
        double best = 0, pshare = 0;
        TPS[t].fn(buf, 2000);                                  // 预热
        for (int rep = 0; rep < 5; rep++) {
            struct rusage_info_v6 a, b;
            rsnap(&a); TPS[t].fn(buf, 20000); rsnap(&b);       // 20000 × 4098 条 ≈ 8200 万条指令
            uint64_t cyc = b.ri_cycles - a.ri_cycles, ins = b.ri_instructions - a.ri_instructions;
            double ipc = (double)ins / cyc;
            if (ipc > best) { best = ipc; pshare = (double)(b.ri_pcycles - a.ri_pcycles) / cyc; }
        }
        printf("%s\n    {\"cluster\":\"%s\",\"test\":\"%s\",\"ipc\":%.2f,\"p_share\":%.2f}", *first ? "" : ",", cluster, TPS[t].name, best, pshare);
        *first = 0;
        fflush(stdout);
    }
}

#define RUNWIN(TABLE, FILLNAME) \
    for (size_t i = 0; i < NEL(TABLE); i++) { \
        double best_miss = 1e30, best_hit = 1e30; \
        for (int rep = 0; rep < 5; rep++) { \
            struct rusage_info_v6 a, b; \
            rsnap(&a); big = TABLE[i].fn(big_a, big_b, iters, big.a, big.b); rsnap(&b); \
            double c = (double)(b.ri_cycles - a.ri_cycles) / iters; if (c < best_miss) best_miss = c; \
            rsnap(&a); small = TABLE[i].fn(small_a, small_b, iters, small.a, small.b); rsnap(&b); \
            c = (double)(b.ri_cycles - a.ri_cycles) / iters; if (c < best_hit) best_hit = c; \
        } \
        printf("%s\n    {\"cluster\":\"%s\",\"filler\":\"%s\",\"n\":%d,\"miss_cycles\":%.1f,\"hit_cycles\":%.1f}", \
               *first ? "" : ",", cluster, FILLNAME, TABLE[i].n, best_miss, best_hit); \
        *first = 0; fflush(stdout); \
    }

static void window(const char *cluster, uint64_t *big_a, uint64_t *big_b, uint64_t *small_a, uint64_t *small_b, int *first) {
    pos_t big = {0, 0}, small = {0, 0};
    const uint64_t iters = 20000;
    RUNWIN(WIN_NOP, "nop")
    RUNWIN(WIN_ADD, "add")
}

int main(void) {
    size_t n = (size_t)1 << 24;                                // 每条链 128 MB，远大于 L2
    uint64_t *big_a = malloc(n * 8), *big_b = malloc(n * 8), small_a[64], small_b[64];
    if (!big_a || !big_b) return 2;
    ring(big_a, n); ring(big_b, n); ring(small_a, 64); ring(small_b, 64);
    // 钉住这两块内存。机器内存吃紧时，系统会把暂时没碰的页压缩掉，再访问就要先解压，
    // 那样测到的是压缩器而不是 cache miss（第一版的数据就是这么被污染的）。
    int locked = mlock(big_a, n * 8) == 0 && mlock(big_b, n * 8) == 0;
    struct { const char *name; qos_class_t qos; } cl[] = {{"P", QOS_CLASS_USER_INTERACTIVE}, {"E", QOS_CLASS_BACKGROUND}};
    printf("{\n  \"mlocked\":%s,\n  \"throughput\":[", locked ? "true" : "false");
    int first = 1;
    for (int c = 0; c < 2; c++) { pthread_set_qos_class_self_np(cl[c].qos, 0); usleep(20000); throughput(cl[c].name, &first); }
    printf("\n  ],\n  \"window\":[");
    first = 1;
    for (int c = 0; c < 2; c++) { pthread_set_qos_class_self_np(cl[c].qos, 0); usleep(20000); window(cl[c].name, big_a, big_b, small_a, small_b, &first); }
    printf("\n  ]\n}\n");
    return 0;
}
