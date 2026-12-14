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
enum { PAGE_SCRIPT_SECONDS = 4 };
static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec / 1e9;
}
static int interrupted(JSRuntime *rt, void *unused) { (void)rt; (void)unused; return now() > deadline; }

static int command_is(JSContext *ctx, JSValueConst command, const char *expected) {
    JSValue op = JS_GetPropertyStr(ctx,command,"op");
    size_t n = 0;
    const char *name = JS_IsString(op) ? JS_ToCStringLen(ctx,&n,op) : NULL;
    int match = name && n == strlen(expected) && !memcmp(name,expected,n);
    if (name) JS_FreeCString(ctx,name);
    JS_FreeValue(ctx,op);
    return match;
}

/* One page, one immutable table of sources already admitted by the host.
   No file names, URLs or JavaScript values supplied by the page add entries. */
enum { MODULE_COUNT = 24, PATH_LIMIT = 2048, SOURCE_LIMIT = 1024 * 1024 };
typedef struct {
    const char *path, *source;
    size_t size;
    int compiling;
} Module;
typedef struct {
    Module entries[MODULE_COUNT];
    size_t count, bytes;
    int sealed;
    const char *selected;
} Registry;

static Module *lookup(Registry *table, const char *path) {
    for (size_t i = 0; i < table->count; i++)
        if (!strcmp(table->entries[i].path, path)) return &table->entries[i];
    return NULL;
}

static int canonical_path(const char *path) {
    const char *segment = path + 1;
    if (*path != '/' || strlen(path) > PATH_LIMIT) return 0;
    for (const char *p = segment;; p++) {
        if (*p == '/' || *p == '?' || !*p) {
            if (p == segment || (p-segment == 1 && *segment == '.') ||
                (p-segment == 2 && !memcmp(segment, "..", 2))) return 0;
            if (!*p) return 1;
            if (*p == '?') {
                p++;
                return *p && !p[strspn(p, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._~=&-")];
            }
            segment = p+1;
        } else if (!strchr("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._~-", *p)) {
            return 0;
        }
    }
}

/* Read data fields of the host's JSON object without invoking a getter
   on a prototype modified by an earlier page script. */
static const char *field(JSContext *ctx, JSValueConst obj, const char *key, size_t *n) {
    JSAtom atom = JS_NewAtom(ctx, key);
    JSPropertyDescriptor d;
    if (!atom) return NULL;
    int found = JS_GetOwnProperty(ctx, &d, obj, atom);
    JS_FreeAtom(ctx, atom);
    if (found <= 0) return NULL;
    const char *result = JS_IsString(d.value) ? JS_ToCStringLen(ctx, n, d.value) : NULL;
    JS_FreeValue(ctx, d.value);
    JS_FreeValue(ctx, d.getter);
    JS_FreeValue(ctx, d.setter);
    return result;
}

static JSValue register_module(JSContext *ctx, Registry *table, JSValueConst arg) {
    if (!JS_IsObject(arg) || table->sealed || table->count >= MODULE_COUNT)
        return JS_ThrowTypeError(ctx, "Invalid module registration");
    size_t n = 0, size = 0;
    const char *path = field(ctx, arg, "path", &n);
    const char *source = field(ctx, arg, "source", &size);
    if (!path || !source || strlen(path) != n || !canonical_path(path) ||
        lookup(table, path) || size > SOURCE_LIMIT - table->bytes) {
        if (path) JS_FreeCString(ctx, path);
        if (source) JS_FreeCString(ctx, source);
        return JS_ThrowTypeError(ctx, "Invalid module entry");
    }
    table->entries[table->count++] = (Module){path, source, size, 0};
    table->bytes += size;
    return JS_TRUE;
}

static char *resolve_module(JSContext *ctx, const char *base, const char *name, void *opaque) {
    Registry *table = opaque;
    char path[PATH_LIMIT+1];
    size_t n = 0;
    /* Resolve only imports made synchronously while compiling registered
       sources. Dynamic import jobs and anonymous scripts have no loader. */
    if (!strcmp(base,"<entry>") && table->selected && !strcmp(name,"<root>"))
        return js_strdup(ctx,table->selected);
    Module *importer = lookup(table, base);
    if (!importer || !importer->compiling || strlen(name) > PATH_LIMIT) goto fail;
    if (name[0] == '/') {
        if (!canonical_path(name)) goto fail;
        strcpy(path,name);
    } else {
        /* Only dot-relative imports. A canonical query contains no slash. */
        if (strncmp(name,"./",2) && strncmp(name,"../",3)) goto fail;
        const char *slash = strrchr(base,'/');
        if (!slash) goto fail;
        n = (size_t)(slash-base)+1;
        memcpy(path, base, n);
        while (!strncmp(name,"./",2) || !strncmp(name,"../",3)) {
            if (name[1] == '.') {
                if (n <= 1) goto fail;
                n--;
                while (n && path[n-1] != '/') n--;
                name++;
            }
            name += 2;
        }
        if (strlen(name) > PATH_LIMIT - n) goto fail;
        strcpy(path+n,name);
        if (!canonical_path(path)) goto fail;
    }
    Module *entry = lookup(table, path);
    if (entry && !entry->compiling) return js_strdup(ctx,path);
fail:
    JS_ThrowReferenceError(ctx, "Unsupported or unavailable module");
    return NULL;
}

static int module_attributes(JSContext *ctx, void *opaque, JSValueConst attributes) {
    (void)opaque;
    (void)attributes;
    JS_ThrowTypeError(ctx, "Import attributes are unsupported");
    return -1;
}

static JSModuleDef *load_module(JSContext *ctx, const char *path, void *opaque, JSValueConst attrs) {
    Module *entry = lookup(opaque,path);
    if (!entry || entry->compiling || !JS_IsUndefined(attrs)) {
        JS_ThrowReferenceError(ctx, "Module unavailable");
        return NULL;
    }
    entry->compiling = 1;
    JSValue compiled = JS_Eval(ctx, entry->source, entry->size, path,
                               JS_EVAL_TYPE_MODULE | JS_EVAL_FLAG_COMPILE_ONLY);
    entry->compiling = 0;
    if (JS_IsException(compiled)) return NULL;
    JSModuleDef *mod = JS_VALUE_GET_PTR(compiled);
    JS_FreeValue(ctx, compiled); /* The context retains its own reference. */
    return mod;
}

static JSValue run_module(JSContext *ctx, Registry *table, JSValueConst arg) {
    size_t n = 0;
    const char *path = JS_IsString(arg) ? JS_ToCStringLen(ctx,&n,arg) : NULL;
    if (!path || n != strlen(path) || !lookup(table,path)) {
        if (path) JS_FreeCString(ctx,path);
        return JS_ThrowTypeError(ctx,"Unknown module");
    }
    table->sealed = 1;
    /* Static import avoids treating an export named "then" as a thenable
       namespace. No user text is interpolated into this wrapper. */
    static const char entry[] = "import '<root>';";
    table->selected = path;
    JSValue result = JS_Eval(ctx,entry,sizeof(entry)-1,"<entry>",JS_EVAL_TYPE_MODULE);
    table->selected = NULL;
    JS_FreeCString(ctx,path);
    return result;
}

static int respond(JSContext *ctx, JSRuntime *rt, Registry *table, JSValue driver, char *line, size_t length) {
    JSValue arg = JS_ParseJSON(ctx, line+1, length-1, "<host>");
    JSValue answer = JS_UNDEFINED;
    JSValue module = JS_UNDEFINED;
    if (JS_IsException(arg)) return -1;
    if (line[0] == 'r') {
        answer = register_module(ctx, table, arg);
    } else if (line[0] == 'x') {
        module = run_module(ctx, table, arg);
        answer = JS_IsException(module) ? JS_EXCEPTION : JS_TRUE;
    } else if (line[0] == 's' || line[0] == 'm') {
        size_t n;
        const char *src = JS_ToCStringLen(ctx,&n,arg);
        if (!src) return -1;
        answer = JS_Eval(ctx, src, n, "<page>", line[0]=='s' ? JS_EVAL_TYPE_GLOBAL : JS_EVAL_TYPE_MODULE);
        JS_FreeCString(ctx,src);
        if (line[0] == 'm' && !JS_IsException(answer)) module = JS_DupValue(ctx,answer);
        /* Script return values are private to the realm and never serialized. */
        if (!JS_IsException(answer)) { JS_FreeValue(ctx,answer); answer = JS_TRUE; }
    } else if (line[0]=='d' && QH_CodegenLocked(ctx) && command_is(ctx,arg,"codegenLocked")) {
        answer = JS_TRUE;
    } else {
        answer = JS_Call(ctx,driver,JS_UNDEFINED,1,&arg);
    }
    /* Only the private requests handler may yield a continuation. Page
       evaluation results are discarded above. Each timer or animation
       callback gets a full microtask checkpoint within this same command. */
    int checkpoint = line[0]=='d' && JS_IsFunction(ctx,answer) && command_is(ctx,arg,"requests");
    JS_FreeValue(ctx,arg);
    JSContext *job_ctx = ctx;
    int jobs = 0, callbacks = 0;
    while (!JS_IsException(answer)) {
        if (now() > deadline) return -1;
        if (JS_IsJobPending(rt)) {
            if (++jobs > 2048) return -1;
            if (JS_ExecutePendingJob(rt,&job_ctx) < 0) {
                JS_FreeValue(ctx,answer); answer = JS_EXCEPTION; break;
            }
        } else if (checkpoint && JS_IsFunction(ctx,answer)) {
            /* 32 timers and at most two frames of 128 callbacks each. */
            if (++callbacks > 32 + 2 * 128) return -1;
            JSValue next = JS_Call(ctx,answer,JS_UNDEFINED,0,NULL);
            JS_FreeValue(ctx,answer);
            answer = next;
        } else {
            break;
        }
    }
    if (now() > deadline) return -1;
    if (!JS_IsUndefined(module) && !JS_IsException(module) && JS_PromiseState(ctx,module) != JS_PROMISE_FULFILLED) {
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
    Registry table = {0};
    JS_SetModuleLoaderFunc2(rt,resolve_module,load_module,module_attributes,&table);
    JS_SetInterruptHandler(rt,interrupted,NULL);
    deadline = now()+1;
    JSValue driver = JS_Eval(ctx,dom,sizeof(dom)-1,"<Crownboard DOM>",JS_EVAL_TYPE_GLOBAL);
    if (!JS_IsFunction(ctx,driver)) return 3;
    char *line=NULL;
    size_t capacity=0;
    ssize_t n;
    double page_script_left = PAGE_SCRIPT_SECONDS;
    while ((n=getline(&line,&capacity,stdin))>0) {
        if (n<2 || n>4*1024*1024) return 4;
        double started = now();
        int page_script = line[0]=='s' || line[0]=='m' || line[0]=='x';
        /* Never start page code without its full per-command allowance. This
           preserves the realm after the aggregate budget is spent instead of
           interrupting a partially executed script with a tiny deadline. */
        if (page_script && page_script_left < 0.75) {
            puts("{\"error\":\"JavaScript budget\"}");
            if (fflush(stdout)) return 5;
            continue;
        }
        deadline=started+0.75;
        alarm(3);
        if (respond(ctx,rt,&table,driver,line,(size_t)n)<0) return 5;
        alarm(0);
        if (page_script) {
            page_script_left -= now()-started;
            if (page_script_left < 0) page_script_left = 0;
        }
    }
    for (size_t i=0; i<table.count; i++) {
        JS_FreeCString(ctx,table.entries[i].path);
        JS_FreeCString(ctx,table.entries[i].source);
    }
    free(line); JS_FreeValue(ctx,driver); JS_FreeContext(ctx); JS_FreeRuntime(rt);
    return 0;
}
