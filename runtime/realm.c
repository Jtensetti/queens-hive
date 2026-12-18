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

/* Supplied by the pinned runtime patches. A stock library must not link. */
void QH_LockCodegen(JSContext *ctx);
int QH_CodegenLocked(JSContext *ctx);
const char *QH_TypeErrorCause(JSContext *ctx, JSValueConst error);
const char *QH_ReceiverOperation(JSContext *ctx, JSValueConst error, int *write);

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
    /* Charge page code for CPU it actually receives. A busy host must not
       turn scheduler delay into a JavaScript failure. ``alarm(3)`` remains
       the independent wall-clock backstop for every command. */
    clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &t);
    return t.tv_sec + t.tv_nsec / 1e9;
}
static int interrupted(JSRuntime *rt, void *unused) { (void)rt; (void)unused; return now() > deadline; }

/* Elapsed document time includes waits. It is independent of CPU metering
   and wall clock corrections, and exposes only whole milliseconds. */
static int64_t tick_origin;
static int64_t ticks(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t) != 0) return -1;
    return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static JSValue read_clock(JSContext *ctx, JSValueConst self, int argc, JSValueConst *argv) {
    (void)self; (void)argc; (void)argv;
    int64_t current = ticks();
    if (current < tick_origin) return JS_ThrowInternalError(ctx, "Document clock unavailable");
    return JS_NewInt64(ctx, current - tick_origin);
}

static int install_clock(JSContext *ctx) {
    tick_origin = ticks();
    if (tick_origin < 0) return -1;
    JSValue global = JS_GetGlobalObject(ctx);
    JSValue fn = JS_NewCFunction(ctx, read_clock, "__qhClock", 0);
    int result = JS_IsException(fn) ? -1 :
        JS_DefinePropertyValueStr(ctx, global, "__qhClock", fn, JS_PROP_CONFIGURABLE);
    JS_FreeValue(ctx, global);
    return result;
}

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

/* Parse-only module discovery for the host's bounded dependency closure.
   This is deliberately separate from the page registry: it records only the
   root module's direct, static requests and never links or evaluates code. */
typedef struct {
    char *names[MODULE_COUNT];
    size_t lengths[MODULE_COUNT];
    size_t count;
} ModuleScan;

static int valid_utf8(const unsigned char *source, size_t size) {
    size_t i = 0;
    while (i < size) {
        unsigned char c = source[i++];
        if (c < 0x80) continue;
        if (c >= 0xc2 && c <= 0xdf) {
            if (i >= size || (source[i++] & 0xc0) != 0x80) return 0;
        } else if (c == 0xe0) {
            if (i + 1 >= size || source[i] < 0xa0 || source[i] > 0xbf ||
                (source[i+1] & 0xc0) != 0x80) return 0;
            i += 2;
        } else if ((c >= 0xe1 && c <= 0xec) || (c >= 0xee && c <= 0xef)) {
            if (i + 1 >= size || (source[i] & 0xc0) != 0x80 ||
                (source[i+1] & 0xc0) != 0x80) return 0;
            i += 2;
        } else if (c == 0xed) {
            if (i + 1 >= size || source[i] < 0x80 || source[i] > 0x9f ||
                (source[i+1] & 0xc0) != 0x80) return 0;
            i += 2;
        } else if (c == 0xf0) {
            if (i + 2 >= size || source[i] < 0x90 || source[i] > 0xbf ||
                (source[i+1] & 0xc0) != 0x80 || (source[i+2] & 0xc0) != 0x80) return 0;
            i += 3;
        } else if (c >= 0xf1 && c <= 0xf3) {
            if (i + 2 >= size || (source[i] & 0xc0) != 0x80 ||
                (source[i+1] & 0xc0) != 0x80 || (source[i+2] & 0xc0) != 0x80) return 0;
            i += 3;
        } else if (c == 0xf4) {
            if (i + 2 >= size || source[i] < 0x80 || source[i] > 0x8f ||
                (source[i+1] & 0xc0) != 0x80 || (source[i+2] & 0xc0) != 0x80) return 0;
            i += 3;
        } else {
            return 0;
        }
    }
    return 1;
}

static char *scan_resolve_module(JSContext *ctx, const char *base,
                                 const char *name, void *opaque) {
    ModuleScan *scan = opaque;
    size_t length = strlen(name);
    if (strcmp(base, "<scan>")) {
        JS_ThrowReferenceError(ctx, "Unexpected transitive module request");
        return NULL;
    }
    /* QuickJS exposes lone UTF-16 surrogates as invalid UTF-8 here. Do not
       emit JSON strings which a UTF-8 URL resolver cannot safely consume. */
    if (!valid_utf8((const unsigned char *)name, length)) {
        JS_ThrowTypeError(ctx, "Invalid module specifier encoding");
        return NULL;
    }
    if (length > PATH_LIMIT) {
        JS_ThrowRangeError(ctx, "Module specifier is too long");
        return NULL;
    }
    for (size_t i = 0; i < scan->count; i++)
        if (scan->lengths[i] == length && !memcmp(scan->names[i], name, length))
            return js_strdup(ctx, name);
    if (scan->count >= MODULE_COUNT) {
        JS_ThrowRangeError(ctx, "Too many module specifiers");
        return NULL;
    }
    char *copy = malloc(length + 1);
    if (!copy) {
        JS_ThrowOutOfMemory(ctx);
        return NULL;
    }
    memcpy(copy, name, length + 1);
    scan->names[scan->count] = copy;
    scan->lengths[scan->count++] = length;
    char *normalized = js_strdup(ctx, name);
    if (!normalized) {
        free(scan->names[--scan->count]);
        scan->names[scan->count] = NULL;
    }
    return normalized;
}

static JSModuleDef *scan_load_module(JSContext *ctx, const char *name,
                                     void *opaque, JSValueConst attributes) {
    (void)opaque;
    if (!JS_IsUndefined(attributes)) {
        JS_ThrowTypeError(ctx, "Import attributes are unsupported");
        return NULL;
    }
    JSValue compiled = JS_Eval(ctx, "", 0, name,
                               JS_EVAL_TYPE_MODULE | JS_EVAL_FLAG_COMPILE_ONLY);
    if (JS_IsException(compiled)) return NULL;
    JSModuleDef *module = JS_VALUE_GET_PTR(compiled);
    JS_FreeValue(ctx, compiled); /* The context retains its own reference. */
    return module;
}

static int scan_module_attributes(JSContext *ctx, void *opaque,
                                  JSValueConst attributes) {
    (void)opaque;
    (void)attributes;
    JS_ThrowTypeError(ctx, "Import attributes are unsupported");
    return -1;
}

static int scan_imports(void) {
    int status = 1;
    unsigned char *source = NULL;
    JSRuntime *rt = NULL;
    JSContext *ctx = NULL;
    JSValue compiled = JS_UNDEFINED;
    JSValue array = JS_UNDEFINED;
    JSValue json = JS_UNDEFINED;
    ModuleScan scan = {0};

    rt = JS_NewRuntime();
    if (!rt) goto done;
    JS_SetMemoryLimit(rt, 48 * 1024 * 1024);
    JS_SetMaxStackSize(rt, 512 * 1024);
    ctx = JS_NewContext(rt);
    if (!ctx || isolate() != 0) { status = 2; goto done; }
    JS_SetModuleLoaderFunc2(rt, scan_resolve_module, scan_load_module,
                            scan_module_attributes, &scan);
    JS_SetInterruptHandler(rt, interrupted, NULL);

    source = malloc(SOURCE_LIMIT + 1);
    if (!source) goto done;
    size_t size = fread(source, 1, SOURCE_LIMIT + 1, stdin);
    if (ferror(stdin) || size > SOURCE_LIMIT || memchr(source, 0, size) ||
        !valid_utf8(source, size)) goto done;

    deadline = now() + 0.75;
    alarm(3);
    compiled = JS_Eval(ctx, (const char *)source, size, "<scan>",
                       JS_EVAL_TYPE_MODULE | JS_EVAL_FLAG_COMPILE_ONLY);
    if (JS_IsException(compiled) || JS_ResolveModule(ctx, compiled) < 0) goto done;

    array = JS_NewArray(ctx);
    if (JS_IsException(array)) goto done;
    for (size_t i = 0; i < scan.count; i++) {
        JSValue item = JS_NewStringLen(ctx, scan.names[i], scan.lengths[i]);
        if (JS_IsException(item) || JS_SetPropertyUint32(ctx, array, (uint32_t)i, item) < 0) {
            if (JS_IsException(item)) JS_FreeValue(ctx, item);
            goto done;
        }
    }
    json = JS_JSONStringify(ctx, array, JS_UNDEFINED, JS_UNDEFINED);
    if (JS_IsException(json)) goto done;
    size_t output_size = 0;
    const char *output = JS_ToCStringLen(ctx, &output_size, json);
    if (!output) goto done;
    if (fwrite(output, 1, output_size, stdout) != output_size || putchar('\n') == EOF ||
        fflush(stdout) != 0) {
        JS_FreeCString(ctx, output);
        goto done;
    }
    JS_FreeCString(ctx, output);
    status = 0;

done:
    alarm(0);
    if (ctx && JS_HasException(ctx)) JS_FreeValue(ctx, JS_GetException(ctx));
    if (ctx) {
        JS_FreeValue(ctx, json);
        JS_FreeValue(ctx, array);
        JS_FreeValue(ctx, compiled);
    }
    for (size_t i = 0; i < scan.count; i++) free(scan.names[i]);
    free(source);
    if (ctx) JS_FreeContext(ctx);
    if (rt) JS_FreeRuntime(rt);
    return status;
}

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
    /* Returning an identity which is already compiling lets QuickJS reuse
       its in-progress module record for a static cycle. The loader itself
       still rejects a recursive second compilation. */
    Module *entry = lookup(table, path);
    if (entry) return js_strdup(ctx,path);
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

/* document.currentScript is selected only through the private DOM driver and
   only from parser nodes admitted by the host during init. The page never
   receives the driver or gains a way to approve a dynamic node. */
static JSValue select_current_script(JSContext *ctx, JSValueConst driver,
                                     JSValueConst node) {
    JSValue command = JS_NewObject(ctx);
    if (JS_IsException(command)) return command;
    if (JS_SetPropertyStr(ctx,command,"op",JS_NewString(ctx,"currentScript")) < 0 ||
        JS_SetPropertyStr(ctx,command,"node",JS_DupValue(ctx,node)) < 0) {
        JS_FreeValue(ctx,command);
        return JS_EXCEPTION;
    }
    JSValue result = JS_Call(ctx,driver,JS_UNDEFINED,1,&command);
    JS_FreeValue(ctx,command);
    if (JS_IsException(result)) return result;
    int accepted = JS_ToBool(ctx,result);
    JS_FreeValue(ctx,result);
    if (accepted < 0) return JS_EXCEPTION;
    if (!accepted) return JS_ThrowTypeError(ctx,"Unknown parser script");
    return JS_TRUE;
}

/* Capture built-ins before page code. Never access a thrown value's name,
   stack, message or proxy traps. The category is diagnostic only. */
static const char *const error_types[] = {
    "TypeError", "ReferenceError", "SyntaxError", "RangeError", "EvalError", "URIError"
};
enum { ERROR_COUNT = sizeof(error_types)/sizeof(error_types[0]) };
static JSValue error_prototypes[ERROR_COUNT];

static const char *classic_error(JSContext *ctx, JSValueConst value) {
    if (!JS_IsError(ctx,value)) return NULL;
    JSValue proto = JS_GetPrototype(ctx,value);
    const char *name = NULL;
    for (int i=0; i<ERROR_COUNT; i++) {
        if (JS_StrictEq(ctx,proto,error_prototypes[i])) {
            name = error_types[i];
            break;
        }
    }
    JS_FreeValue(ctx,proto);
    return name;
}

static JSValue callback_error_class(JSContext *ctx, JSValueConst self, int argc, JSValueConst *argv) {
    (void)self;
    const char *name = argc ? classic_error(ctx,argv[0]) : NULL;
    const char *cause = name && !strcmp(name,"TypeError") ? QH_TypeErrorCause(ctx,argv[0]) : NULL;
    int write = 0;
    const char *group = cause ? QH_ReceiverOperation(ctx,argv[0],&write) : NULL;
    /* argv[1] is the driver's fresh null-prototype wire record. */
    if (group && argc == 2) {
        if (JS_SetPropertyStr(ctx,argv[1],"access",JS_NewString(ctx,write ? "write" : "read")) < 0 ||
            JS_SetPropertyStr(ctx,argv[1],"operation",JS_NewString(ctx,group)) < 0)
            return JS_EXCEPTION;
    }
    return JS_NewString(ctx,cause ? cause : name ? name : "other");
}

/* Set the approved parser script for synchronous classic evaluation, then
   clear it before the shared Promise-job checkpoint in respond(). Preserve a
   page exception across the private clear operation without exposing it. */
static JSValue run_classic(JSContext *ctx, JSValueConst driver, JSValueConst arg,
                           int *fatal, const char **category) {
    if (!JS_IsObject(arg) || JS_IsArray(ctx,arg))
        return JS_ThrowTypeError(ctx,"Invalid classic script command");
    JSValue node = JS_GetPropertyStr(ctx,arg,"node");
    JSValue source = JS_GetPropertyStr(ctx,arg,"source");
    if (JS_IsException(node) || JS_IsException(source) || !JS_IsNumber(node) ||
        !JS_IsString(source)) {
        JS_FreeValue(ctx,node);
        JS_FreeValue(ctx,source);
        return JS_ThrowTypeError(ctx,"Invalid classic script command");
    }
    size_t size = 0;
    const char *text = JS_ToCStringLen(ctx,&size,source);
    JS_FreeValue(ctx,source);
    if (!text) { JS_FreeValue(ctx,node); return JS_EXCEPTION; }
    JSValue selected = select_current_script(ctx,driver,node);
    JS_FreeValue(ctx,node);
    if (JS_IsException(selected)) {
        JS_FreeCString(ctx,text);
        return selected;
    }
    JS_FreeValue(ctx,selected);
    JSValue result = JS_Eval(ctx,text,size,"<page>",JS_EVAL_TYPE_GLOBAL);
    JS_FreeCString(ctx,text);
    JSValue saved = JS_UNDEFINED;
    if (JS_IsException(result)) saved = JS_GetException(ctx);
    JSValue cleared = select_current_script(ctx,driver,JS_NULL);
    if (JS_IsException(cleared)) {
        /* The identity state is now unknown. Do not recover this realm or run
           a later command with a possibly stale currentScript. */
        *fatal = 1;
        if (!JS_IsUndefined(saved)) JS_FreeValue(ctx,saved);
        if (!JS_IsException(result)) JS_FreeValue(ctx,result);
        return cleared;
    }
    JS_FreeValue(ctx,cleared);
    if (JS_IsException(result)) {
        *category = classic_error(ctx,saved);
        return JS_Throw(ctx,saved);
    }
    return result;
}

static int respond(JSContext *ctx, JSRuntime *rt, Registry *table, JSValue driver, char *line, size_t length) {
    JSValue arg = JS_ParseJSON(ctx, line+1, length-1, "<host>");
    JSValue answer = JS_UNDEFINED;
    JSValue module = JS_UNDEFINED;
    int fatal = 0;
    const char *category = NULL;
    if (JS_IsException(arg)) return -1;
    if (line[0] == 'r') {
        answer = register_module(ctx, table, arg);
    } else if (line[0] == 'x') {
        module = run_module(ctx, table, arg);
        answer = JS_IsException(module) ? JS_EXCEPTION : JS_TRUE;
    } else if (line[0] == 'c') {
        answer = run_classic(ctx,driver,arg,&fatal,&category);
        if (fatal) { JS_FreeValue(ctx,arg); return -1; }
        /* Script return values are private to the realm and never serialized. */
        if (!JS_IsException(answer)) { JS_FreeValue(ctx,answer); answer = JS_TRUE; }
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
    /* Only the private request handlers may yield a continuation. Page
       evaluation results are discarded above. requestBatch preserves the
       same callback checkpoints while returning frame proposals alongside
       the final fetch queue. */
    int checkpoint = line[0]=='d' && JS_IsFunction(ctx,answer) &&
        (command_is(ctx,arg,"requests") || command_is(ctx,arg,"requestBatch"));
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
    if (!JS_IsException(answer) && !JS_IsUndefined(module) && !JS_IsException(module) &&
        JS_PromiseState(ctx,module) != JS_PROMISE_FULFILLED) {
        JS_FreeValue(ctx,answer);
        if (JS_PromiseState(ctx,module) == JS_PROMISE_REJECTED) {
            /* Keep the reason in the realm. Only the same fixed categories
               as for classic scripts may cross the host boundary. */
            JSValue reason = JS_PromiseResult(ctx,module);
            category = classic_error(ctx,reason);
            answer = JS_Throw(ctx,reason);
        } else {
            answer = JS_ThrowTypeError(ctx,"Module did not complete");
        }
    }
    JS_FreeValue(ctx,module);
    if (JS_IsException(answer)) {
        JSValue error = JS_GetException(job_ctx);
        const char *cause = category && !strcmp(category,"TypeError") ? QH_TypeErrorCause(job_ctx,error) : NULL;
        int write = 0;
        const char *group = cause ? QH_ReceiverOperation(job_ctx,error,&write) : NULL;
        JS_FreeValue(job_ctx,error);
        if (group) printf("{\"error\":\"JavaScript exception\",\"category\":\"TypeError\",\"cause\":\"%s\",\"access\":\"%s\",\"operation\":\"%s\"}\n",
                          cause,write ? "write" : "read",group);
        else if (cause) printf("{\"error\":\"JavaScript exception\",\"category\":\"TypeError\",\"cause\":\"%s\"}\n",cause);
        else if (category) printf("{\"error\":\"JavaScript exception\",\"category\":\"%s\"}\n",category);
        else puts("{\"error\":\"JavaScript exception\"}");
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
    int scanning = argc==2 && !strcmp(argv[1],"--scan-imports");
    if (argc!=1 && !restricted && !scanning) return 64;
    struct rlimit zero = {0,0};
    setrlimit(RLIMIT_CORE,&zero);
    if (scanning) return scan_imports();
    JSRuntime *rt = JS_NewRuntime();
    if (!rt) return 1;
    JS_SetMemoryLimit(rt,48*1024*1024); JS_SetMaxStackSize(rt,512*1024);
    JSContext *ctx = JS_NewContext(rt);
    if (!ctx || isolate() != 0) return 2;
    if (restricted) QH_LockCodegen(ctx);
    JSValue global = JS_GetGlobalObject(ctx);
    for (int i=0; i<ERROR_COUNT; i++) {
        JSValue constructor = JS_GetPropertyStr(ctx,global,error_types[i]);
        if (!JS_IsFunction(ctx,constructor)) return 3;
        error_prototypes[i] = JS_GetPropertyStr(ctx,constructor,"prototype");
        JS_FreeValue(ctx,constructor);
        if (!JS_IsObject(error_prototypes[i])) return 3;
    }
    JS_FreeValue(ctx,global);
    Registry table = {0};
    JS_SetModuleLoaderFunc2(rt,resolve_module,load_module,module_attributes,&table);
    JS_SetInterruptHandler(rt,interrupted,NULL);
    deadline = now()+1;
    if (install_clock(ctx) <= 0) return 3;
    JSValue classify = JS_NewCFunction(ctx, callback_error_class, "__qhErrorClass", 2);
    JSValue root = JS_GetGlobalObject(ctx);
    if (JS_IsException(classify) ||
        JS_DefinePropertyValueStr(ctx,root,"__qhErrorClass",classify,JS_PROP_CONFIGURABLE) <= 0) return 3;
    JS_FreeValue(ctx,root);
    JSValue driver = JS_Eval(ctx,dom,sizeof(dom)-1,"<Crownboard DOM>",JS_EVAL_TYPE_GLOBAL);
    if (!JS_IsFunction(ctx,driver)) return 3;
    char *line=NULL;
    size_t capacity=0;
    ssize_t n;
    double page_script_left = PAGE_SCRIPT_SECONDS;
    while ((n=getline(&line,&capacity,stdin))>0) {
        if (n<2 || n>4*1024*1024) return 4;
        double started = now();
        int page_script = line[0]=='s' || line[0]=='m' || line[0]=='x' ||
                          line[0]=='j' || line[0]=='c' || line[0]=='e';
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
    for (int i=0; i<ERROR_COUNT; i++) JS_FreeValue(ctx,error_prototypes[i]);
    free(line); JS_FreeValue(ctx,driver); JS_FreeContext(ctx); JS_FreeRuntime(rt);
    return 0;
}
