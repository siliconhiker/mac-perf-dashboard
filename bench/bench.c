// 用已知行为的小程序校准看板的判定：分支误预测代价，以及访存受限代码在 P/E 核上的 IPC。
//   clang -O2 -o bench bench.c
//   ./bench branch-pred | branch-rand | chase       （前面加 taskpolicy -b 就跑在 E 核）
// 周期数和指令数取自内核给本进程记的账（proc_pid_rusage），不需要 root。
#include <libproc.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <unistd.h>

static void snap(struct rusage_info_v6 *r) { proc_pid_rusage(getpid(), RUSAGE_INFO_V6, (rusage_info_t *)r); }

static void report(const char *name, uint64_t n, struct rusage_info_v6 *a, struct rusage_info_v6 *b) {
    uint64_t cyc = b->ri_cycles - a->ri_cycles, ins = b->ri_instructions - a->ri_instructions;
    uint64_t pcyc = b->ri_pcycles - a->ri_pcycles;
    double sec = (double)((b->ri_user_time + b->ri_system_time) - (a->ri_user_time + a->ri_system_time)) * 125 / 3 / 1e9;
    printf("{\"mode\":\"%s\",\"n\":%llu,\"cycles\":%llu,\"instructions\":%llu,\"ipc\":%.3f,\"cyc_per_iter\":%.3f,\"p_share\":%.2f,\"ghz\":%.2f}\n",
           name, (unsigned long long)n, (unsigned long long)cyc, (unsigned long long)ins,
           (double)ins / cyc, (double)cyc / n, (double)pcyc / cyc, cyc / sec / 1e9);
}

// 每次迭代一个条件分支。mask=0 时永远走同一边（可预测），mask=1 时方向由 LCG 的最高位决定（50% 误预测）。
// 两种模式执行的指令条数相同，周期数之差只来自误预测。
// 两个分支体是不可内联的函数调用，这样编译器没法把分支换成 csel（第一版就被换掉了，测不出差别）。
__attribute__((noinline)) static void arm_a(uint64_t *acc, uint64_t i) { *acc += i; __asm__ volatile(""); }
__attribute__((noinline)) static void arm_b(uint64_t *acc, uint64_t i) { *acc ^= i; __asm__ volatile(""); }
__attribute__((noinline)) static uint64_t branch(uint64_t n, uint64_t mask) {
    uint64_t x = 88172645463325252ULL, a = 0, b = 0;
    for (uint64_t i = 0; i < n; i++) {
        x = x * 6364136223846793005ULL + 1442695040888963407ULL;
        if ((x >> 63) & mask) arm_a(&a, i);
        else                  arm_b(&b, i);
    }
    return a ^ b;
}

// 在 512 MB 的随机环上追指针：每次 load 的地址依赖上一次的结果，既不能并行也预取不了。
static uint64_t chase(uint32_t *next, uint64_t n) {
    uint32_t p = 0;
    for (uint64_t i = 0; i < n; i++) p = next[p];
    return p;
}

int main(int argc, char **argv) {
    if (argc < 2) { fprintf(stderr, "用法: %s branch-pred|branch-rand|chase\n", argv[0]); return 1; }
    struct rusage_info_v6 a, b;
    volatile uint64_t sink = 0, mask;
    if (!strncmp(argv[1], "branch", 6)) {
        uint64_t n = 400000000ULL;
        mask = strcmp(argv[1], "branch-rand") == 0;
        sink = branch(n / 20, mask);              // 预热，让频率升上来
        snap(&a); sink ^= branch(n, mask); snap(&b);
        report(argv[1], n, &a, &b);
    } else if (!strcmp(argv[1], "chase")) {
        size_t m = (size_t)1 << 27;               // 1.28 亿个 4 字节下标 = 512 MB，远大于 16 MB 的 L2
        uint32_t *next = malloc(m * sizeof(uint32_t));
        if (!next) return 2;
        for (size_t i = 0; i < m; i++) next[i] = (uint32_t)i;
        uint64_t x = 1;
        for (size_t i = m - 1; i > 0; i--) {      // Sattolo 洗牌：得到一个长度为 m 的单环
            x = x * 6364136223846793005ULL + 1442695040888963407ULL;
            size_t j = (x >> 33) % i;
            uint32_t t = next[i]; next[i] = next[j]; next[j] = t;
        }
        uint64_t n = 30000000ULL;
        sink = chase(next, n / 10);
        snap(&a); sink ^= chase(next, n); snap(&b);
        report("chase", n, &a, &b);
    } else return 1;
    return (int)(sink & 0);
}
