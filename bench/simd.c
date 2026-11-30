// clang -O2 -march=armv9-a+sme -o simd simd.c simd_asm.S && ./simd
#include <libproc.h>
#include <pthread.h>
#include <pthread/qos.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/resource.h>
#include <unistd.h>
void neon_fmul(uint64_t); void neon_fmla(uint64_t); void sme_fmopa(uint64_t);
static void rsnap(struct rusage_info_v6 *r) { proc_pid_rusage(getpid(), RUSAGE_INFO_V6, (rusage_info_t *)r); }
static void run(const char *cl, const char *name, void (*fn)(uint64_t), uint64_t iters, double per_iter_ins, double mac_per_ins) {
    double best_ipc = 0, ghz = 0;
    fn(iters / 10);
    for (int rep = 0; rep < 5; rep++) {
        struct rusage_info_v6 a, b;
        rsnap(&a); fn(iters); rsnap(&b);
        uint64_t cyc = b.ri_cycles - a.ri_cycles;
        double sec = (double)((b.ri_user_time + b.ri_system_time) - (a.ri_user_time + a.ri_system_time)) * 125 / 3 / 1e9;
        double ipc = iters * per_iter_ins / cyc;
        if (ipc > best_ipc) { best_ipc = ipc; ghz = cyc / sec / 1e9; }
    }
    printf("{\"cluster\":\"%s\",\"test\":\"%s\",\"per_cycle\":%.2f,\"ghz\":%.2f,\"mac_per_cycle\":%.1f,\"gmac_per_s\":%.0f}\n",
           cl, name, best_ipc, ghz, best_ipc * mac_per_ins, best_ipc * mac_per_ins * ghz);
}
int main(void) {
    struct { const char *n; qos_class_t q; } cl[] = {{"P", QOS_CLASS_USER_INTERACTIVE}, {"E", QOS_CLASS_BACKGROUND}};
    for (int c = 0; c < 2; c++) {
        pthread_set_qos_class_self_np(cl[c].q, 0);
        usleep(20000);
        run(cl[c].n, "neon_fmul", neon_fmul, 20000, 4096, 4);
        run(cl[c].n, "neon_fmla", neon_fmla, 20000, 4096, 4);
        run(cl[c].n, "sme_fmopa", sme_fmopa, 20000, 2048, 256);
    }
    return 0;
}
