#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <omp.h>

#define N (32 * 1024 * 1024)  // 32M floats = 128MB per array

static double now_sec(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec * 1e-9;
}

int main(void) {
    float *a = malloc(sizeof(float) * N);
    float *b = malloc(sizeof(float) * N);
    float *c = malloc(sizeof(float) * N);
    if (!a || !b || !c) { printf("malloc failed\n"); return 1; }
    for (long i = 0; i < N; i++) { a[i] = 1.0f; b[i] = 2.0f; c[i] = 0.0f; }

    int threads_list[] = {1, 2, 4, 8};
    for (int t = 0; t < 4; t++) {
        int nt = threads_list[t];
        omp_set_num_threads(nt);
        double best_bw = 0.0;
        for (int rep = 0; rep < 5; rep++) {
            double t0 = now_sec();
            #pragma omp parallel for schedule(static)
            for (long i = 0; i < N; i++) {
                c[i] = a[i] + 2.0f * b[i];  // triad: read a,b + write c
            }
            double dt = now_sec() - t0;
            double bytes = 3.0 * N * sizeof(float);
            double bw = bytes / dt / 1e9;
            if (bw > best_bw) best_bw = bw;
        }
        printf("threads=%d  best triad bandwidth = %.2f GB/s\n", nt, best_bw);
    }
    free(a); free(b); free(c);
    return 0;
}
