/* One document, one JS runtime. The parent owns navigation, network and drawing. */
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>
#include "quickjs.h"

/* Supplied by runtime/codegen.patch. A stock library must not link. */
void QH_LockCodegen(JSContext *ctx);
int QH_CodegenLocked(JSContext *ctx);

#if defined(__APPLE__)
#include <sandbox.h>
static int isolate(void) {
    char *message = NULL;
    int result;
    if (__builtin_available(macOS 27.0, *)) {
        result = sandbox_init("(version 1)(deny default)(allow signal (target self))(allow sysctl-read)", 0, &message);
    } else {
        result = sandbox_init("pure-computation", SANDBOX_NAMED, &message);
    }
    if (message) { fprintf(stderr, "%s\n", message); sandbox_free_error(message); }
    return result;
}
#elif defined(__linux__)
#include <stddef.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#define ALLOW(call) BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K, __NR_##call, 0, 1), BPF_STMT(BPF_RET|BPF_K, SECCOMP_RET_ALLOW)
static int isolate(void) {
#if defined(__x86_64__)
    unsigned arch = AUDIT_ARCH_X86_64;
#elif defined(__aarch64__)
    unsigned arch = AUDIT_ARCH_AARCH64;
#else
    return -1;
#endif
    struct sock_filter rules[] = {
        BPF_STMT(BPF_LD|BPF_W|BPF_ABS, offsetof(struct seccomp_data,arch)),
        BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,arch,1,0), BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_KILL_PROCESS),
        BPF_STMT(BPF_LD|BPF_W|BPF_ABS,offsetof(struct seccomp_data,nr)),
        ALLOW(read), ALLOW(write), ALLOW(close), ALLOW(brk), ALLOW(mmap), ALLOW(munmap),
        ALLOW(mremap), ALLOW(mprotect), ALLOW(madvise), ALLOW(futex), ALLOW(getrandom),
        ALLOW(clock_gettime), ALLOW(gettimeofday), ALLOW(rt_sigreturn), ALLOW(rt_sigprocmask),
        ALLOW(setitimer), ALLOW(exit), ALLOW(exit_group),
#ifdef __NR_alarm
        ALLOW(alarm),
#endif
        BPF_STMT(BPF_RET|BPF_K, SECCOMP_RET_ERRNO | EPERM)
    };
    struct sock_fprog program = {(unsigned short)(sizeof(rules)/sizeof(*rules)), rules};
    if (prctl(PR_SET_NO_NEW_PRIVS,1,0,0,0) < 0) return -1;
    return prctl(PR_SET_SECCOMP,SECCOMP_MODE_FILTER,&program);
}
#endif

static const char dom[] = {
#include "dom.inc"
};
static double deadline;
static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec / 1e9;
}
static int interrupted(JSRuntime *rt, void *unused) { (void)rt; (void)unused; return now() > deadline; }

static int lock_probe(JSContext *ctx, JSValueConst command) {
    JSValue op = JS_GetPropertyStr(ctx,command,"op");
    size_t n = 0;
    const char *name = JS_IsString(op) ? JS_ToCStringLen(ctx,&n,op) : NULL;
    int match = name && n == sizeof("codegenLocked")-1 && !memcmp(name,"codegenLocked",n);
    if (name) JS_FreeCString(ctx,name);
    JS_FreeValue(ctx,op);
    return match;
}

static int respond(JSContext *ctx, JSRuntime *rt, JSValue driver, char *line, size_t length) {
    JSValue arg = JS_ParseJSON(ctx, line+1, length-1, "<host>");
    JSValue answer = JS_UNDEFINED;
    JSValue module = JS_UNDEFINED;
    if (JS_IsException(arg)) return -1;
    if (line[0] == 's' || line[0] == 'm') {
        size_t n;
        const char *src = JS_ToCStringLen(ctx,&n,arg);
        if (!src) return -1;
        answer = JS_Eval(ctx, src, n, "<page>", line[0]=='s' ? JS_EVAL_TYPE_GLOBAL : JS_EVAL_TYPE_MODULE);
        JS_FreeCString(ctx,src);
        if (line[0] == 'm' && !JS_IsException(answer)) module = JS_DupValue(ctx,answer);
        /* Script return values are private to the realm and never serialized. */
        if (!JS_IsException(answer)) { JS_FreeValue(ctx,answer); answer = JS_TRUE; }
    } else if (line[0]=='d' && QH_CodegenLocked(ctx) && lock_probe(ctx,arg)) {
        answer = JS_TRUE;
    } else {
        answer = JS_Call(ctx,driver,JS_UNDEFINED,1,&arg);
    }
    JS_FreeValue(ctx,arg);
    JSContext *job_ctx = ctx;
    int jobs = 0;
    while (!JS_IsException(answer) && JS_IsJobPending(rt)) {
        if (++jobs > 2048 || now() > deadline) return -1;
        if (JS_ExecutePendingJob(rt,&job_ctx) < 0) {
            JS_FreeValue(ctx,answer); answer = JS_EXCEPTION; break;
        }
    }
    if (now() > deadline) return -1;
    if (!JS_IsUndefined(module) && JS_PromiseState(ctx,module) != JS_PROMISE_FULFILLED) {
        JS_FreeValue(ctx,answer);
        answer = JS_ThrowTypeError(ctx,"Module did not complete");
    }
    JS_FreeValue(ctx,module);
    if (JS_IsException(answer)) {
        JS_FreeValue(job_ctx, JS_GetException(job_ctx));
        puts("{\"error\":\"JavaScript exception\"}");
    } else {
        JSValue json = JS_JSONStringify(ctx,answer,JS_UNDEFINED,JS_UNDEFINED);
        size_t n;
        const char *out = JS_ToCStringLen(ctx,&n,json);
        if (JS_IsException(json) || !out || n > 4*1024*1024) return -1;
        fwrite(out,1,n,stdout); putchar('\n');
        JS_FreeCString(ctx,out); JS_FreeValue(ctx,json);
    }
    JS_FreeValue(ctx,answer);
    return fflush(stdout);
}

int main(int argc, char **argv) {
    int restricted = argc==2 && !strcmp(argv[1],"--restrict-codegen");
    if (argc!=1 && !restricted) return 64;
    struct rlimit zero = {0,0};
    setrlimit(RLIMIT_CORE,&zero);
    JSRuntime *rt = JS_NewRuntime();
    if (!rt) return 1;
    JS_SetMemoryLimit(rt,48*1024*1024); JS_SetMaxStackSize(rt,512*1024);
    JSContext *ctx = JS_NewContext(rt);
    if (!ctx || isolate() != 0) return 2;
    if (restricted) QH_LockCodegen(ctx);
    JS_SetInterruptHandler(rt,interrupted,NULL);
    deadline = now()+1;
    JSValue driver = JS_Eval(ctx,dom,sizeof(dom)-1,"<Crownboard DOM>",JS_EVAL_TYPE_GLOBAL);
    if (!JS_IsFunction(ctx,driver)) return 3;
    char *line=NULL;
    size_t capacity=0;
    ssize_t n;
    while ((n=getline(&line,&capacity,stdin))>0) {
        if (n<2 || n>4*1024*1024) return 4;
        deadline=now()+0.75;
        alarm(3);
        if (respond(ctx,rt,driver,line,(size_t)n)<0) return 5;
        alarm(0);
    }
    free(line); JS_FreeValue(ctx,driver); JS_FreeContext(ctx); JS_FreeRuntime(rt);
    return 0;
}
