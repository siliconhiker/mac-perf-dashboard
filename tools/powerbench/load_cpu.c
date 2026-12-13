// CPU 纯计算负载：N 个线程跑一段依赖链浮点运算，不碰内存。
//   load_cpu <线程数> <秒数> <工作量文件> [fg|bg] [总块数]
// 每完成 100 万次循环算 1 块；主线程每 0.25 秒把所有线程累计的块数写进工作量文件。
// bg：线程设成后台 QoS（系统只把它放在 E 核、低频）。给了总块数时，做完这么多块就停（测每焦耳做多少活用），秒数是上限。
#include <pthread.h>
#include <pthread/qos.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static double secs; static int bg; static long target;
static atomic_long done; static volatile double sink;
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }

static void *work(void *arg) {
    (void)arg;
    if (bg) pthread_set_qos_class_self_np(QOS_CLASS_BACKGROUND, 0);
    double t0 = now(), x = 1.0001, y = 0.9999;
    for (;;) {
        for (int i = 0; i < 1000000; i++) { x = x * y + 1e-9; y = y * x - 1e-9; }
        long d = atomic_fetch_add(&done, 1) + 1;
        if (now() - t0 > secs || (target && d >= target)) break;
    }
    sink = x + y;
    return NULL;
}

static void dump(const char *path) {
    FILE *f = fopen(path, "w");
    if (f) { fprintf(f, "%ld\n", atomic_load(&done)); fclose(f); }
}

int main(int argc, char **argv) {
    if (argc < 4) { fprintf(stderr, "用法: load_cpu 线程数 秒数 工作量文件 [fg|bg] [总块数]\n"); return 2; }
    int n = atoi(argv[1]); secs = atof(argv[2]); const char *out = argv[3];
    bg = argc > 4 && strcmp(argv[4], "bg") == 0;
    target = argc > 5 ? atol(argv[5]) : 0;
    if (n < 1 || n > 256) return 2;
    pthread_t *t = calloc(n, sizeof *t);
    double t0 = now();
    for (int i = 0; i < n; i++) pthread_create(&t[i], NULL, work, NULL);
    // 主线程只管定时写工作量，不拖长负载：到点（或做完总块数）就去等工作线程收尾
    while (now() - t0 < secs && !(target && atomic_load(&done) >= target)) { usleep(100000); dump(out); }
    for (int i = 0; i < n; i++) pthread_join(t[i], NULL);
    dump(out);
    printf("cpu threads=%d blocks=%ld seconds=%.3f\n", n, atomic_load(&done), now() - t0);
    return 0;
}
