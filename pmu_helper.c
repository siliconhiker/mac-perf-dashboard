// 可选的 root 采集器：通过私有框架 kperf / kperfdata 读全系统每核 PMU 计数器，
// 每个周期把增量写成一个 JSON 文件，看板后端读它来做全系统 top-down。
//
//   clang -O2 -o pmu_helper pmu_helper.c
//   ./pmu_helper --check                 # 不需要 root：只检查事件名能否解析
//   sudo ./pmu_helper run/pmu.json 2     # 需要 root：每 2 秒写一次
//
// kpc 的可配置计数器只有 root 能编程；且这里读的是“每个核”的计数，
// 不是每个进程的，所以结果按 P/E 簇汇总，不能归到某个 App。
#include <dlfcn.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/sysctl.h>
#include <time.h>
#include <unistd.h>

#define KPC_MAX 32
#define MAX_CPU 64
typedef uint64_t kpc_config_t;
typedef struct kpep_db kpep_db;
typedef struct kpep_config kpep_config;
typedef struct kpep_event kpep_event;

static int (*kpc_force_all_ctrs_set)(int);
static int (*kpc_set_counting)(uint32_t);
static int (*kpc_set_config)(uint32_t, kpc_config_t *);
static uint32_t (*kpc_get_counter_count)(uint32_t);
static int (*kpc_get_cpu_counters)(bool, uint32_t, int *, uint64_t *);
static int (*kpep_db_create)(const char *, kpep_db **);
static int (*kpep_db_event)(kpep_db *, const char *, kpep_event **);
static int (*kpep_config_create)(kpep_db *, kpep_config **);
static int (*kpep_config_force_counters)(kpep_config *);
static int (*kpep_config_add_event)(kpep_config *, kpep_event **, uint32_t, uint32_t *);
static int (*kpep_config_kpc_classes)(kpep_config *, uint32_t *);
static int (*kpep_config_kpc_count)(kpep_config *, size_t *);
static int (*kpep_config_kpc_map)(kpep_config *, size_t *, size_t);
static int (*kpep_config_kpc)(kpep_config *, kpc_config_t *, size_t);

#define LOAD(h, s) do { s = dlsym(h, #s); if (!s) { fprintf(stderr, "缺少符号 %s\n", #s); return 2; } } while (0)

// 前两个是固定计数器；后面按优先级排，可配置计数器不够时靠后的会被跳过。
// M1（A14/Firestorm）的事件库没有 ARM_STALL_FRONTEND/BACKEND，用 MAP_DISPATCH_BUBBLE / MAP_STALL / MAP_REWIND 对应前后端停顿与回滚。
static const char *WANT[] = {
    "FIXED_CYCLES", "FIXED_INSTRUCTIONS",
    "ARM_STALL_FRONTEND", "ARM_STALL_BACKEND",
    "BRANCH_MISPRED_NONSPEC",
    "L1D_CACHE_MISS_LD", "PL2_CACHE_MISS_LD", "L1D_TLB_MISS",
    "L2_TLB_MISS_DATA", "L1I_CACHE_MISS_DEMAND",
};
#define N_WANT (sizeof(WANT) / sizeof(WANT[0]))
static const char *FALLBACK_STALL[] = {"MAP_DISPATCH_BUBBLE", "MAP_STALL", "MAP_REWIND"};

static volatile sig_atomic_t stop = 0;
static void on_sig(int s) { (void)s; stop = 1; }

int main(int argc, char **argv) {
    bool check = argc >= 2 && strcmp(argv[1], "--check") == 0;
    if (argc < 2) {
        fprintf(stderr, "用法: %s --check | sudo %s <输出.json> [间隔秒]\n", argv[0], argv[0]);
        return 1;
    }
    void *kp = dlopen("/System/Library/PrivateFrameworks/kperf.framework/kperf", RTLD_LAZY);
    void *kd = dlopen("/System/Library/PrivateFrameworks/kperfdata.framework/kperfdata", RTLD_LAZY);
    if (!kp || !kd) { fprintf(stderr, "加载 kperf/kperfdata 失败: %s\n", dlerror()); return 2; }
    LOAD(kp, kpc_force_all_ctrs_set); LOAD(kp, kpc_set_counting); LOAD(kp, kpc_set_config);
    LOAD(kp, kpc_get_counter_count); LOAD(kp, kpc_get_cpu_counters);
    LOAD(kd, kpep_db_create); LOAD(kd, kpep_db_event); LOAD(kd, kpep_config_create);
    LOAD(kd, kpep_config_force_counters); LOAD(kd, kpep_config_add_event);
    LOAD(kd, kpep_config_kpc_classes); LOAD(kd, kpep_config_kpc_count);
    LOAD(kd, kpep_config_kpc_map); LOAD(kd, kpep_config_kpc);

    kpep_db *db = NULL;
    kpep_config *cfg = NULL;
    int rc;
    if ((rc = kpep_db_create(NULL, &db))) { fprintf(stderr, "打不开本机的 PMU 事件库 (%d)\n", rc); return 2; }
    if ((rc = kpep_config_create(db, &cfg))) { fprintf(stderr, "kpep_config_create 失败 (%d)\n", rc); return 2; }
    if ((rc = kpep_config_force_counters(cfg))) { fprintf(stderr, "kpep_config_force_counters 失败 (%d)\n", rc); return 2; }

    const char *names[KPC_MAX];
    size_t n = 0;
    bool have_arm_stall = false;
    for (size_t i = 0; i < N_WANT; i++) {
        kpep_event *ev = NULL;
        if (kpep_db_event(db, WANT[i], &ev)) { fprintf(stderr, "事件库里没有 %s，跳过\n", WANT[i]); continue; }
        if (kpep_config_add_event(cfg, &ev, 0, NULL)) { fprintf(stderr, "计数器放不下 %s，跳过\n", WANT[i]); continue; }
        if (strncmp(WANT[i], "ARM_STALL_", 10) == 0) have_arm_stall = true;
        names[n++] = WANT[i];
    }
    if (!have_arm_stall) {
        for (size_t i = 0; i < sizeof(FALLBACK_STALL) / sizeof(FALLBACK_STALL[0]); i++) {
            kpep_event *ev = NULL;
            if (kpep_db_event(db, FALLBACK_STALL[i], &ev)) continue;
            if (kpep_config_add_event(cfg, &ev, 0, NULL)) { fprintf(stderr, "计数器放不下 %s，跳过\n", FALLBACK_STALL[i]); continue; }
            names[n++] = FALLBACK_STALL[i];
        }
    }
    uint32_t classes = 0;
    size_t reg_count = 0, map[KPC_MAX] = {0};
    kpc_config_t regs[KPC_MAX] = {0};
    if (kpep_config_kpc_classes(cfg, &classes) || kpep_config_kpc_count(cfg, &reg_count) ||
        kpep_config_kpc_map(cfg, map, sizeof(map)) || kpep_config_kpc(cfg, regs, sizeof(regs))) {
        fprintf(stderr, "生成 kpc 配置失败\n");
        return 2;
    }
    if (check) {
        printf("可用事件 %zu 个，kpc classes=0x%x，配置寄存器 %zu 个:\n", n, classes, reg_count);
        for (size_t i = 0; i < n; i++) printf("  %-26s -> 计数器 %zu\n", names[i], map[i]);
        return 0;
    }
    if (geteuid() != 0) { fprintf(stderr, "需要 root：请用 sudo 运行（kpc 的可配置计数器只有 root 能设置）\n"); return 1; }

    const char *out = argv[1];
    double interval = argc >= 3 ? atof(argv[2]) : 2.0;
    if (interval < 0.2) interval = 0.2;
    if (kpc_force_all_ctrs_set(1)) { fprintf(stderr, "kpc_force_all_ctrs_set 失败（Instruments 正在占用计数器？）\n"); return 3; }
    if (reg_count && kpc_set_config(classes, regs)) { fprintf(stderr, "kpc_set_config 失败\n"); return 3; }
    if (kpc_set_counting(classes)) { fprintf(stderr, "kpc_set_counting 失败\n"); return 3; }

    int ncpu = 0;
    size_t len = sizeof(ncpu);
    sysctlbyname("hw.logicalcpu", &ncpu, &len, NULL, 0);
    if (ncpu <= 0 || ncpu > MAX_CPU) ncpu = 1;
    uint32_t per = kpc_get_counter_count(classes);
    if (per == 0 || per > KPC_MAX) { fprintf(stderr, "计数器个数异常: %u\n", per); return 3; }
    static uint64_t a[MAX_CPU * KPC_MAX], b[MAX_CPU * KPC_MAX];
    uint64_t *prev = a, *cur = b;
    signal(SIGINT, on_sig);
    signal(SIGTERM, on_sig);
    kpc_get_cpu_counters(true, classes, NULL, prev);
    fprintf(stderr, "PMU 采集中：%zu 个事件，%d 个核，每 %.1f 秒写入 %s（Ctrl-C 停止）\n", n, ncpu, interval, out);

    char tmp[1100];
    snprintf(tmp, sizeof(tmp), "%s.tmp", out);
    while (!stop) {
        usleep((useconds_t)(interval * 1e6));
        if (kpc_get_cpu_counters(true, classes, NULL, cur)) { fprintf(stderr, "读计数器失败\n"); break; }
        FILE *f = fopen(tmp, "w");
        if (!f) { perror(tmp); break; }
        fprintf(f, "{\"ts\":%ld,\"interval\":%.3f,\"events\":[", (long)time(NULL), interval);
        for (size_t i = 0; i < n; i++) fprintf(f, "%s\"%s\"", i ? "," : "", names[i]);
        fprintf(f, "],\"cpus\":[");
        for (int c = 0; c < ncpu; c++) {
            fprintf(f, "%s[", c ? "," : "");
            for (size_t i = 0; i < n; i++)
                fprintf(f, "%s%llu", i ? "," : "", (unsigned long long)(cur[c * per + map[i]] - prev[c * per + map[i]]));
            fprintf(f, "]");
        }
        fprintf(f, "]}\n");
        fclose(f);
        chmod(tmp, 0644);
        rename(tmp, out);   // 原子替换，读的一方不会看到写了一半的文件
        uint64_t tot[KPC_MAX] = {0};
        for (int c = 0; c < ncpu; c++)
            for (size_t i = 0; i < n; i++) tot[i] += cur[c * per + map[i]] - prev[c * per + map[i]];
        if (n >= 2 && tot[0] > 0) {   // 全系统合计，一行一个周期，方便在终端里确认数是活的
            fprintf(stderr, "IPC %.2f", (double)tot[1] / tot[0]);
            for (size_t i = 2; i < n; i++) {
                bool is_pct = strncmp(names[i], "ARM_STALL", 9) == 0 || strncmp(names[i], "MAP_", 4) == 0;
                fprintf(stderr, "  %s %.1f%s", names[i],
                    is_pct ? 100.0 * tot[i] / tot[0] : 1000.0 * tot[i] / (tot[1] ? tot[1] : 1),
                    is_pct ? "%" : "/ki");
            }
            fprintf(stderr, "\n");
        }
        uint64_t *t = prev; prev = cur; cur = t;
    }
    kpc_set_counting(0);
    kpc_force_all_ctrs_set(0);
    unlink(out);
    return 0;
}
