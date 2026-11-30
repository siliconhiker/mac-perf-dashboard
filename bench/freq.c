// 测一个线程在不同 QoS 下跑满时的时钟频率：周期数（内核记账）÷ 线程实际占用的 CPU 时间。
//   clang -O2 -o freq freq.c && ./freq
#include <libproc.h>
#include <pthread.h>
#include <pthread/qos.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/resource.h>
#include <unistd.h>
static void rsnap(struct rusage_info_v6 *r) { proc_pid_rusage(getpid(), RUSAGE_INFO_V6, (rusage_info_t *)r); }
__attribute__((noinline)) static uint64_t spin(uint64_t n) { uint64_t x = 1; for (uint64_t i = 0; i < n; i++) { x = x * 6364136223846793005ULL + i; __asm__ volatile(""); } return x; }
int main(void) {
    struct { const char *name; qos_class_t q; } qs[] = {
        {"user_interactive", QOS_CLASS_USER_INTERACTIVE}, {"user_initiated", QOS_CLASS_USER_INITIATED},
        {"default", QOS_CLASS_DEFAULT}, {"utility", QOS_CLASS_UTILITY}, {"background", QOS_CLASS_BACKGROUND}};
    volatile uint64_t sink = 0;
    printf("[");
    for (int i = 0; i < 5; i++) {
        pthread_set_qos_class_self_np(qs[i].q, 0);
        sink ^= spin(300000000ULL);                 // 预热约 0.3 秒，等调频升上去
        double best = 0, pshare = 0;
        for (int rep = 0; rep < 5; rep++) {
            struct rusage_info_v6 a, b;
            rsnap(&a); sink ^= spin(300000000ULL); rsnap(&b);
            uint64_t cyc = b.ri_cycles - a.ri_cycles;
            double sec = (double)((b.ri_user_time + b.ri_system_time) - (a.ri_user_time + a.ri_system_time)) * 125 / 3 / 1e9;
            double ghz = cyc / sec / 1e9;
            if (ghz > best) { best = ghz; pshare = (double)(b.ri_pcycles - a.ri_pcycles) / cyc; }
        }
        printf("%s{\"qos\":\"%s\",\"ghz\":%.2f,\"p_share\":%.2f}", i ? "," : "", qs[i].name, best, pshare);
        fflush(stdout);
    }
    printf("]\n");
    return 0;
}
