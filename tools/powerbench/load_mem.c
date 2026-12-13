// 内存拷贝负载：N 个线程，每 20 毫秒里拷内存占 duty%，其余时间空转（不睡眠，核不降频）。
//   load_mem <线程数> <秒数> <工作量文件> <占空比 0-100> [每块 MB，默认 128]
// 每线程两块缓冲区，memcpy 后有带指针输入的编译器屏障，拷贝不会被优化掉。
// 工作量 = 所有线程累计拷贝的 MB 数（只算目的地，一次 memcpy 记一份），每 0.25 秒写进文件。
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static double secs; static int duty; static size_t block;
static atomic_long copied_mb; static volatile double sink;
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }

static void *work(void *arg) {
    (void)arg;
    char *a = malloc(block), *b = malloc(block);
    memset(a, 1, block); memset(b, 2, block);
    const size_t chunk = 1 << 20;                 // 1 MB 一段，便于在周期内按时间切换
    double t0 = now(), x = 1.0001;
    size_t off = 0;
    while (now() - t0 < secs) {
        double p0 = now(), copy_until = p0 + 0.020 * duty / 100.0, end = p0 + 0.020;
        while (now() < copy_until) {
            memcpy(b + off, a + off, chunk);
            __asm__ volatile("" : : "r"(a), "r"(b) : "memory");
            atomic_fetch_add(&copied_mb, 1);
            off += chunk; if (off + chunk > block) off = 0;
        }
        while (now() < end) for (int i = 0; i < 1000; i++) x = x * 0.9999999 + 1e-9;
    }
    sink = x;
    free(a); free(b);
    return NULL;
}

static void dump(const char *path) {
    FILE *f = fopen(path, "w");
    if (f) { fprintf(f, "%ld\n", atomic_load(&copied_mb)); fclose(f); }
}

int main(int argc, char **argv) {
    if (argc < 5) { fprintf(stderr, "用法: load_mem 线程数 秒数 工作量文件 占空比 [每块MB]\n"); return 2; }
    int n = atoi(argv[1]); secs = atof(argv[2]); const char *out = argv[3]; duty = atoi(argv[4]);
    block = (size_t)(argc > 5 ? atoi(argv[5]) : 128) << 20;
    if (n < 1 || n > 64 || duty < 0 || duty > 100) return 2;
    pthread_t *t = calloc(n, sizeof *t);
    double t0 = now();
    for (int i = 0; i < n; i++) pthread_create(&t[i], NULL, work, NULL);
    while (now() - t0 < secs) { usleep(100000); dump(out); }
    for (int i = 0; i < n; i++) pthread_join(t[i], NULL);
    dump(out);
    printf("mem threads=%d duty=%d copied_mb=%ld seconds=%.3f\n", n, duty, atomic_load(&copied_mb), now() - t0);
    return 0;
}
