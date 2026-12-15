#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/netmgr.h>
#include <sys/neutrino.h>
#include <sys/sched_aps.h>
#include <sys/trace.h>
#include <unistd.h>

enum {
    PRIO_LOW_SERVER = 10,
    PRIO_MEDIUM_WORKER = 25,
    PRIO_HIGH_CLIENT = 63
};

enum {
    CMD_WORK = 1,
    CMD_SHUTDOWN = 2
};

enum {
    TRACE_OFF_CLIENT_SEND_START = 0,
    TRACE_OFF_SERVER_RECV = 1,
    TRACE_OFF_MEDIUM_PREEMPT = 2,
    TRACE_OFF_MEDIUM_END = 3,
    TRACE_OFF_SERVER_REPLY = 4,
    TRACE_OFF_CLIENT_SEND_DONE = 5
};

typedef struct {
    uint32_t round;
    uint32_t cmd;
} ipc_request_t;

typedef struct {
    uint32_t round;
    uint64_t digest;
} ipc_reply_t;

typedef struct {
    int rounds;
    uint64_t server_iters;
    uint64_t medium_iters;
} workload_cfg_t;

static pthread_mutex_t g_srv_mtx = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t g_srv_cond = PTHREAD_COND_INITIALIZER;
static int g_chid = -1;

static pthread_mutex_t g_med_mtx = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t g_med_cond = PTHREAD_COND_INITIALIZER;
static int g_med_pending = 0;
static int g_shutdown = 0;

static void emit_trace_marker(unsigned int offset, const char *msg)
{
    unsigned int code = (unsigned int)_NTO_TRACE_USERFIRST + offset;
    if (code > (unsigned int)_NTO_TRACE_USERLAST) {
        code = (unsigned int)_NTO_TRACE_USERLAST;
    }
    if (TraceEvent(_NTO_TRACE_INSERTUSRSTREVENT, code, msg) == -1) {
        if (errno != EOK && errno != EPERM && errno != ENOSYS && errno != EINVAL) {
            fprintf(stderr, "warn: TraceEvent failed: %s\n", strerror(errno));
        }
    }
}

static void pin_to_cpu0(const char *role)
{
    if (ThreadCtl(_NTO_TCTL_RUNMASK, (void *)(uintptr_t)0x01) == -1) {
        fprintf(stderr, "warn: ThreadCtl(_NTO_TCTL_RUNMASK) failed for %s: %s\n",
                role, strerror(errno));
    }
}

static void join_or_create_aps_partition(const char *part_name,
                                         uint16_t budget_percent,
                                         int16_t critical_budget_ms)
{
    char name_buf[64];
    sched_aps_create_parms create_parms;
    sched_aps_lookup_parms lookup_parms;
    sched_aps_join_parms join_parms;
    int16_t part_id = -1;

    snprintf(name_buf, sizeof(name_buf), "%s", part_name);

    memset(&create_parms, 0, sizeof(create_parms));
#ifdef APS_INIT_DATA
    APS_INIT_DATA(&create_parms);
#endif
    create_parms.name = name_buf;
    create_parms.budget_percent = budget_percent;
    create_parms.critical_budget_ms = critical_budget_ms;

    if (SchedCtl(SCHED_APS_CREATE_PARTITION, &create_parms, sizeof(create_parms)) == 0) {
        part_id = create_parms.id;
    } else if (errno == EEXIST || errno == EINVAL) {
        memset(&lookup_parms, 0, sizeof(lookup_parms));
#ifdef APS_INIT_DATA
        APS_INIT_DATA(&lookup_parms);
#endif
        lookup_parms.name = name_buf;
        if (SchedCtl(SCHED_APS_LOOKUP, &lookup_parms, sizeof(lookup_parms)) == 0) {
            part_id = lookup_parms.id;
        } else {
            fprintf(stderr, "warn: APS lookup '%s' failed: %s\n",
                    part_name, strerror(errno));
            return;
        }
    } else if (errno == ENOSYS || errno == EPERM) {
        fprintf(stderr, "warn: APS unavailable for '%s': %s\n",
                part_name, strerror(errno));
        return;
    } else {
        fprintf(stderr, "warn: APS create '%s' failed: %s\n",
                part_name, strerror(errno));
        return;
    }

    memset(&join_parms, 0, sizeof(join_parms));
#ifdef APS_INIT_DATA
    APS_INIT_DATA(&join_parms);
#endif
    join_parms.id = part_id;
    join_parms.pid = 0;
    join_parms.tid = 0;

    if (SchedCtl(SCHED_APS_JOIN_PARTITION, &join_parms, sizeof(join_parms)) == -1) {
        if (errno == ENOSYS || errno == EPERM) {
            fprintf(stderr, "warn: APS join '%s' skipped: %s\n",
                    part_name, strerror(errno));
        } else {
            fprintf(stderr, "warn: APS join '%s' failed: %s\n",
                    part_name, strerror(errno));
        }
    }
}

static uint64_t burn_cpu_cycles(uint64_t iterations, uint64_t seed)
{
    volatile uint64_t acc = seed;
    for (uint64_t i = 0; i < iterations; ++i) {
        acc = (acc * 6364136223846793005ULL) + (i ^ 0x9e3779b97f4a7c15ULL);
    }
    return acc;
}

static void *low_server_thread(void *arg)
{
    const workload_cfg_t *cfg = (const workload_cfg_t *)arg;
    int chid;

    pin_to_cpu0("low_server");
    join_or_create_aps_partition("SafetyCtrl", 60, 5);

    chid = ChannelCreate(_NTO_CHF_FIXED_PRIORITY);
    if (chid == -1) {
        fprintf(stderr, "error: ChannelCreate(_NTO_CHF_FIXED_PRIORITY) failed: %s\n",
                strerror(errno));
        pthread_mutex_lock(&g_srv_mtx);
        g_chid = -2;
        pthread_cond_broadcast(&g_srv_cond);
        pthread_mutex_unlock(&g_srv_mtx);
        return NULL;
    }

    pthread_mutex_lock(&g_srv_mtx);
    g_chid = chid;
    pthread_cond_broadcast(&g_srv_cond);
    pthread_mutex_unlock(&g_srv_mtx);

    for (;;) {
        ipc_request_t req;
        ipc_reply_t rep;
        int rcvid = MsgReceive(chid, &req, sizeof(req), NULL);
        if (rcvid == -1) {
            if (errno == EINTR) {
                continue;
            }
            if (errno == ESRCH || errno == EBADF) {
                break;
            }
            fprintf(stderr, "error: MsgReceive failed: %s\n", strerror(errno));
            break;
        }

        if (req.cmd == CMD_SHUTDOWN) {
            rep.round = req.round;
            rep.digest = 0;
            MsgReply(rcvid, EOK, &rep, sizeof(rep));
            break;
        }

        emit_trace_marker(TRACE_OFF_SERVER_RECV,
                          "low_server: MsgReceive entered critical section");

        uint64_t digest = burn_cpu_cycles(cfg->server_iters / 4U + 1U, req.round);

        /* Wake medium-priority CPU worker while holding server critical section */
        pthread_mutex_lock(&g_med_mtx);
        g_med_pending++;
        pthread_cond_signal(&g_med_cond);
        pthread_mutex_unlock(&g_med_mtx);

        digest ^= burn_cpu_cycles(cfg->server_iters, digest);

        emit_trace_marker(TRACE_OFF_SERVER_REPLY,
                          "low_server: MsgReply leaving critical section");

        rep.round = req.round;
        rep.digest = digest;
        if (MsgReply(rcvid, EOK, &rep, sizeof(rep)) == -1) {
            fprintf(stderr, "error: MsgReply failed: %s\n", strerror(errno));
        }
    }

    return NULL;
}

static void *medium_worker_thread(void *arg)
{
    const workload_cfg_t *cfg = (const workload_cfg_t *)arg;
    uint64_t round_idx = 0;

    pin_to_cpu0("medium_worker");
    join_or_create_aps_partition("Infotainment", 30, 2);

    for (;;) {
        pthread_mutex_lock(&g_med_mtx);
        while (g_med_pending == 0 && !g_shutdown) {
            pthread_cond_wait(&g_med_cond, &g_med_mtx);
        }
        if (g_shutdown && g_med_pending == 0) {
            pthread_mutex_unlock(&g_med_mtx);
            break;
        }
        g_med_pending--;
        pthread_mutex_unlock(&g_med_mtx);

        round_idx++;
        emit_trace_marker(TRACE_OFF_MEDIUM_PREEMPT,
                          "medium_worker: preempting low_server on CPU0");
        (void)burn_cpu_cycles(cfg->medium_iters, round_idx);
        emit_trace_marker(TRACE_OFF_MEDIUM_END,
                          "medium_worker: interference burst complete");
    }

    return NULL;
}

static void *high_client_thread(void *arg)
{
    const workload_cfg_t *cfg = (const workload_cfg_t *)arg;
    int chid;
    int coid;

    pin_to_cpu0("high_client");
    join_or_create_aps_partition("SafetyCtrl", 60, 5);

    pthread_mutex_lock(&g_srv_mtx);
    while (g_chid == -1) {
        pthread_cond_wait(&g_srv_cond, &g_srv_mtx);
    }
    chid = g_chid;
    pthread_mutex_unlock(&g_srv_mtx);

    if (chid < 0) {
        goto shutdown_workers;
    }

    coid = ConnectAttach(ND_LOCAL_NODE, 0, chid, _NTO_SIDE_CHANNEL, 0);
    if (coid == -1) {
        fprintf(stderr, "error: ConnectAttach failed: %s\n", strerror(errno));
        pthread_mutex_lock(&g_srv_mtx);
        if (g_chid >= 0) {
            ChannelDestroy(g_chid);
            g_chid = -1;
        }
        pthread_mutex_unlock(&g_srv_mtx);
        goto shutdown_workers;
    }

    for (int i = 1; i <= cfg->rounds; ++i) {
        ipc_request_t req;
        ipc_reply_t rep;

        req.round = (uint32_t)i;
        req.cmd = CMD_WORK;

        emit_trace_marker(TRACE_OFF_CLIENT_SEND_START,
                          "high_client: MsgSend start");
        if (MsgSend(coid, &req, sizeof(req), &rep, sizeof(rep)) == -1) {
            fprintf(stderr, "error: MsgSend failed on round %d: %s\n",
                    i, strerror(errno));
            break;
        }
        emit_trace_marker(TRACE_OFF_CLIENT_SEND_DONE,
                          "high_client: MsgSend complete");

        printf("round %d/%d complete (digest=0x%llx)\n",
               i, cfg->rounds, (unsigned long long)rep.digest);
    }

    {
        ipc_request_t stop_req;
        ipc_reply_t stop_rep;
        stop_req.round = 0;
        stop_req.cmd = CMD_SHUTDOWN;
        (void)MsgSend(coid, &stop_req, sizeof(stop_req), &stop_rep, sizeof(stop_rep));
    }

    if (ConnectDetach(coid) == -1) {
        fprintf(stderr, "warn: ConnectDetach failed: %s\n", strerror(errno));
    }

shutdown_workers:
    pthread_mutex_lock(&g_med_mtx);
    g_shutdown = 1;
    pthread_cond_broadcast(&g_med_cond);
    pthread_mutex_unlock(&g_med_mtx);

    return NULL;
}

static int create_fifo_thread(pthread_t *tid, int priority,
                              void *(*entry)(void *), void *arg,
                              const char *name)
{
    pthread_attr_t attr;
    struct sched_param param;
    int rc;

    if (pthread_attr_init(&attr) != 0) {
        return -1;
    }

    rc = pthread_attr_setinheritsched(&attr, PTHREAD_EXPLICIT_SCHED);
    if (rc == 0) {
        rc = pthread_attr_setschedpolicy(&attr, SCHED_FIFO);
    }
    if (rc == 0) {
        memset(&param, 0, sizeof(param));
        param.sched_priority = priority;
        rc = pthread_attr_setschedparam(&attr, &param);
    }

    if (rc == 0) {
        rc = pthread_create(tid, &attr, entry, arg);
    }
    pthread_attr_destroy(&attr);

    if (rc == EPERM) {
        fprintf(stderr, "warn: EPERM setting SCHED_FIFO prio %d for %s; falling back\n",
                priority, name);
        rc = pthread_create(tid, NULL, entry, arg);
    }
    if (rc != 0) {
        fprintf(stderr, "error: pthread_create(%s) failed: %s\n",
                name, strerror(rc));
        return -1;
    }
    return 0;
}

static void print_usage(const char *prog)
{
    fprintf(stderr, "Usage: %s [-n rounds] [-s server_iters] [-m medium_iters]\n", prog);
}

int main(int argc, char *argv[])
{
    workload_cfg_t cfg = {
        .rounds = 5,
        .server_iters = 500000ULL,
        .medium_iters = 4000000ULL
    };
    int opt;
    pthread_t srv_tid;
    pthread_t med_tid;
    pthread_t cli_tid;

    while ((opt = getopt(argc, argv, "n:s:m:h")) != -1) {
        switch (opt) {
        case 'n':
            cfg.rounds = atoi(optarg);
            if (cfg.rounds <= 0) {
                fprintf(stderr, "error: -n rounds must be > 0\n");
                return EXIT_FAILURE;
            }
            break;
        case 's':
            cfg.server_iters = strtoull(optarg, NULL, 10);
            break;
        case 'm':
            cfg.medium_iters = strtoull(optarg, NULL, 10);
            break;
        case 'h':
        default:
            print_usage(argv[0]);
            return (opt == 'h') ? EXIT_SUCCESS : EXIT_FAILURE;
        }
    }

    if (create_fifo_thread(&srv_tid, PRIO_LOW_SERVER, low_server_thread, &cfg, "low_server") != 0) {
        return EXIT_FAILURE;
    }
    if (create_fifo_thread(&med_tid, PRIO_MEDIUM_WORKER, medium_worker_thread, &cfg, "medium_worker") != 0) {
        pthread_mutex_lock(&g_med_mtx);
        g_shutdown = 1;
        pthread_cond_broadcast(&g_med_cond);
        pthread_mutex_unlock(&g_med_mtx);
        pthread_join(srv_tid, NULL);
        return EXIT_FAILURE;
    }
    if (create_fifo_thread(&cli_tid, PRIO_HIGH_CLIENT, high_client_thread, &cfg, "high_client") != 0) {
        pthread_mutex_lock(&g_med_mtx);
        g_shutdown = 1;
        pthread_cond_broadcast(&g_med_cond);
        pthread_mutex_unlock(&g_med_mtx);
        pthread_join(med_tid, NULL);
        pthread_join(srv_tid, NULL);
        return EXIT_FAILURE;
    }

    pthread_join(cli_tid, NULL);
    pthread_join(med_tid, NULL);
    pthread_join(srv_tid, NULL);

    if (g_chid >= 0) {
        if (ChannelDestroy(g_chid) == -1) {
            fprintf(stderr, "warn: ChannelDestroy failed: %s\n", strerror(errno));
        }
    }

    return EXIT_SUCCESS;
}
