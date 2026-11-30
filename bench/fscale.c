// 缓存和内存的延时是跟着核的时钟走，还是固定的纳秒数？
//   clang -O2 -o fscale fscale.c && ./fscale > fscale.json
// 做法：同一段追指针，中间插不同长度的休眠，让系统把核调到不同的频率；
// 每一小段都记下 频率 = 周期数 ÷ CPU 时间 和 每次访存的周期数。
// 如果延时全在核的时钟域里，每次访存的周期数不随频率变；
// 如果有一部分是固定的纳秒数（比如在内存那边等），频率越高，折合的周期数就越多：
//     周期数 = c0 + t_fixed × 频率
#include <libproc.h>
#include <pthread.h>
#include <pthread/qos.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <unistd.h>

#define LINE 128
#define PAGE 16384
typedef struct { uint32_t next; uint8_t pad[LINE - 4]; } node_t;
static void rsnap(struct rusage_info_v6 *r) { proc_pid_rusage(getpid(), RUSAGE_INFO_V6, (rusage_info_t *)r); }
static uint64_t rs = 0x9E3779B97F4A7C15ULL;
static uint64_t rng(void) { rs ^= rs << 13; rs ^= rs >> 7; rs ^= rs << 17; return rs; }
static void shuffle(uint32_t *v, size_t n) { for (size_t i = n - 1; i > 0; i--) { size_t j = rng() % (i + 1); uint32_t t = v[i]; v[i] = v[j]; v[j] = t; } }
// 页内随机、页间随机的单环：TLB 基本命中，只剩 cache 和内存的延时
static void build(node_t *a, size_t n) {
    size_t per = PAGE / LINE, pages = (n + per - 1) / per, k = 0;
    uint32_t *idx = malloc(n * 4), *pg = malloc(pages * 4);
    for (size_t i = 0; i < pages; i++) pg[i] = (uint32_t)i;
    shuffle(pg, pages);
    for (size_t p = 0; p < pages; p++) {
        size_t base = (size_t)pg[p] * per, cnt = base + per <= n ? per : n - base, start = k;
        for (size_t i = 0; i < cnt; i++) idx[k++] = (uint32_t)(base + i);
        shuffle(idx + start, cnt);
    }
    for (size_t i = 0; i < n; i++) a[idx[i]].next = idx[(i + 1) % n];
    free(idx); free(pg);
}
__attribute__((noinline)) static uint32_t chase(const node_t *a, uint32_t p, uint64_t steps) { for (uint64_t i = 0; i < steps; i++) p = a[p].next; return p; }

int main(void) {
    struct { const char *name; size_t bytes; uint64_t steps; } lv[] = {
        {"L1", 32 * 1024, 400000}, {"L2", 1 << 20, 200000}, {"DRAM", (size_t)256 << 20, 30000}};
    struct { const char *name; qos_class_t q; } cl[] = {{"P", QOS_CLASS_USER_INTERACTIVE}, {"E", QOS_CLASS_BACKGROUND}};
    const int sleeps_us[] = {0, 300, 1000, 3000, 10000, 30000};
    node_t *arena[3];
    for (int l = 0; l < 3; l++) {
        arena[l] = malloc(lv[l].bytes);
        memset(arena[l], 0, lv[l].bytes);
        build(arena[l], lv[l].bytes / LINE);
        mlock(arena[l], lv[l].bytes);              // 钉住，免得被内存压缩器动
    }
    printf("[");
    int first = 1;
    for (int c = 0; c < 2; c++) {
        pthread_set_qos_class_self_np(cl[c].q, 0);
        for (int l = 0; l < 3; l++) {
            uint32_t pos = 0;
            for (size_t s = 0; s < sizeof(sleeps_us) / sizeof(int); s++) {
                for (int rep = 0; rep < 30; rep++) {
                    if (sleeps_us[s]) usleep(sleeps_us[s]);
                    if (l < 2) pos = chase(arena[l], pos, lv[l].bytes / LINE);   // 小工作集先摸一遍，休眠期间可能被挤出 cache
                    struct rusage_info_v6 a, b;
                    rsnap(&a); pos = chase(arena[l], pos, lv[l].steps); rsnap(&b);
                    uint64_t cyc = b.ri_cycles - a.ri_cycles;
                    double ns = (double)((b.ri_user_time + b.ri_system_time) - (a.ri_user_time + a.ri_system_time)) * 125 / 3;
                    if (ns <= 0) continue;
                    printf("%s\n{\"cluster\":\"%s\",\"level\":\"%s\",\"sleep_us\":%d,\"ghz\":%.3f,\"cycles\":%.2f,\"ns\":%.3f,\"p_share\":%.2f}",
                           first ? "" : ",", cl[c].name, lv[l].name, sleeps_us[s], cyc / ns, (double)cyc / lv[l].steps, ns / lv[l].steps,
                           cyc ? (double)(b.ri_pcycles - a.ri_pcycles) / cyc : 0.0);
                    first = 0;
                }
            }
            fflush(stdout);
        }
    }
    printf("\n]\n");
    return 0;
}
