// 一个核同时能挂多少个未完成的 cache miss（MLP）：多条互相独立的指针追逐链。
//
//   clang -O3 -o mlp mlp.c && ./mlp > mlp.json        # 约 1 分钟，占 1 GB 内存；有一段会把 4 个 P 核占满
//
// 一条链里下一个地址要等这一次 load 回来才知道，所以单链测到的是一次访存的完整延时（和 membench 的延时
// 测试一样）。K 条链轮流各走一步，链和链之间没有依赖，乱序执行可以让 K 个 miss 同时在途。K 小的时候
// 每秒完成的访存数跟着 K 线性涨；涨不动的地方就是这个核能同时挂住的 miss 数的上限。
//
//   在途的 miss 数 = 每秒完成的访存数 × 单链延时（Little 定律）
//
// 工作集 512 MB，远大于 L2 和 SLC；每个节点占一整条 128 字节的缓存行。两种排布和 membench 相同：
// “页内随机”TLB 基本命中，只剩 cache miss；“全随机”每次访存还带一次页表遍历。
//
// 每条链每一步在循环里是 4 条指令左右（取下标、算地址、load、存回），所以这里测到的上限也受乱序窗口
// 约束：窗口里装得下几轮循环，就能同时发出几个 miss。这正是真实程序里 MLP 的来源，但要记得它不是
// “miss 缓冲有几项”的直接读数。
#include <mach/mach_time.h>
#include <libproc.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/sysctl.h>
#include <sys/wait.h>
#include <unistd.h>

#define LINE 128
#define PAGE 16384
#define MAXK 64
typedef struct { uint32_t next; uint8_t pad[LINE - 4]; } node_t;

static double now_ns(void) {
    static mach_timebase_info_data_t tb;
    if (!tb.denom) mach_timebase_info(&tb);
    return (double)mach_absolute_time() * tb.numer / tb.denom;
}
static void rsnap(struct rusage_info_v6 *r) { proc_pid_rusage(getpid(), RUSAGE_INFO_V6, (rusage_info_t *)r); }
static uint64_t rng_state = 0x9E3779B97F4A7C15ULL;
static uint64_t rng(void) { rng_state ^= rng_state << 13; rng_state ^= rng_state >> 7; rng_state ^= rng_state << 17; return rng_state; }
static void shuffle(uint32_t *v, size_t n) {
    for (size_t i = n - 1; i > 0; i--) { size_t j = rng() % (i + 1); uint32_t t = v[i]; v[i] = v[j]; v[j] = t; }
}
// 和 membench.c 的 build 相同：把所有节点串成一个环
static void build(node_t *a, size_t n, int paged) {
    uint32_t *idx = malloc(n * sizeof(uint32_t));
    for (size_t i = 0; i < n; i++) idx[i] = (uint32_t)i;
    if (!paged) shuffle(idx, n);
    else {
        size_t per = PAGE / LINE, pages = n / per;
        uint32_t *pg = malloc(pages * sizeof(uint32_t));
        for (size_t i = 0; i < pages; i++) pg[i] = (uint32_t)i;
        shuffle(pg, pages);
        size_t k = 0;
        for (size_t p = 0; p < pages; p++) {
            size_t base = (size_t)pg[p] * per, start = k;
            for (size_t i = 0; i < per; i++) idx[k++] = (uint32_t)(base + i);
            shuffle(idx + start, per);
        }
        free(pg);
    }
    for (size_t i = 0; i < n; i++) a[idx[i]].next = idx[(i + 1) % n];
    free(idx);
}

// K 是编译期常数，内层循环会被完全展开，每条链只剩取下标、load、存回
#define CHASE(K) \
    __attribute__((noinline)) static void chase##K(const node_t *a, uint32_t *p, uint64_t steps) { \
        for (uint64_t i = 0; i < steps; i++) for (int k = 0; k < K; k++) p[k] = a[p[k]].next; }
CHASE(1) CHASE(2) CHASE(3) CHASE(4) CHASE(6) CHASE(8) CHASE(12) CHASE(16) CHASE(24) CHASE(32) CHASE(48) CHASE(64)
static const int KS[] = {1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64};
typedef void (*chase_fn)(const node_t *, uint32_t *, uint64_t);
static const chase_fn FN[] = {chase1, chase2, chase3, chase4, chase6, chase8, chase12, chase16, chase24, chase32, chase48, chase64};

static void *spin(void *arg) {
    pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
    for (volatile uint64_t x = 0;; x++) if (getppid() == 1) exit(0);      // 父进程没了就自己退出
    return NULL;
}

// cluster：页面上的分组名。qos：测量线程的 QoS。hogs：另起几个最高 QoS 的空转线程把 P 核占住，
// 这样普通 QoS 的测量线程会被挤到 E 核上，而且 E 簇会升频（后台 QoS 的线程只能让 E 簇停在低频）
static void run(const char *cluster, qos_class_t qos, int hogs, node_t *arena[2], size_t n, int *first) {
    // 空转线程放在子进程里：这样本进程只有测量线程一个，rusage 的周期数、P 核占比就是它自己的
    pid_t child = 0;
    if (hogs && (child = fork()) == 0) {
        pthread_t th;
        for (int i = 1; i < hogs; i++) pthread_create(&th, NULL, spin, NULL);
        spin(NULL);
    }
    pthread_set_qos_class_self_np(qos, 0);
    usleep(300000);
    for (int paged = 1; paged >= 0; paged--) {
        const node_t *a = arena[paged];
        for (size_t ki = 0; ki < sizeof(KS) / sizeof(KS[0]); ki++) {
            int K = KS[ki];
            uint32_t p[MAXK];
            // 各条链从环上互不相干的位置出发
            for (int k = 0; k < K; k++) p[k] = (uint32_t)(rng() % n);
            uint64_t steps = (K == 1 ? 400000 : 1600000) / K;
            FN[ki](a, p, steps / 8);                        // 预热，顺便让调度和频率稳下来
            double best = 1e30, ghz = 0, pshare = 0;
            for (int rep = 0; rep < 3; rep++) {
                struct rusage_info_v6 r0, r1;
                rsnap(&r0);
                double t0 = now_ns();
                FN[ki](a, p, steps);
                double dt = now_ns() - t0;
                rsnap(&r1);
                if (dt < best) {
                    best = dt;
                    uint64_t cyc = r1.ri_cycles - r0.ri_cycles;
                    ghz = cyc / dt;                 // 这段时间里平均每纳秒多少个周期，就是实际频率
                    pshare = cyc ? (double)(r1.ri_pcycles - r0.ri_pcycles) / cyc : -1;
                }
            }
            double per = best / (steps * K);                // 平均多少纳秒完成一次访存
            printf("%s\n    {\"cluster\":\"%s\",\"mode\":\"%s\",\"chains\":%d,\"ns_per_access\":%.3f,\"maccess_s\":%.1f,\"ghz\":%.2f,\"p_share\":%.2f}",
                   *first ? "" : ",", cluster, paged ? "paged" : "random", K, per, 1e3 / per, ghz, pshare);
            *first = 0;
            fflush(stdout);
        }
    }
    if (child > 0) { kill(child, SIGKILL); waitpid(child, NULL, 0); }
}

int main(void) {
    size_t bytes = (size_t)512 << 20, n = bytes / LINE;
    node_t *arena[2];
    for (int paged = 0; paged < 2; paged++) {
        arena[paged] = malloc(bytes);
        memset(arena[paged], 0, bytes);
        build(arena[paged], n, paged);
    }
    int first = 1;
    int np = 4;
    size_t npl = sizeof(np);
    sysctlbyname("hw.perflevel0.logicalcpu", &np, &npl, NULL, 0);
    printf("{\"line\":%d,\"bytes\":%zu,\"rows\":[", LINE, bytes);
    run("P", QOS_CLASS_USER_INTERACTIVE, 0, arena, n, &first);
    run("E-low", QOS_CLASS_BACKGROUND, 0, arena, n, &first);       // 后台 QoS：只在 E 核，E 簇停在低频
    run("E-high", QOS_CLASS_UTILITY, np, arena, n, &first);        // P 核被占满，测量线程被挤到 E 核
    printf("\n]}\n");
    return 0;
}
