// One completed, multiplexed fMP4 at a time. Object URLs are document-local
// handles. Only the host can validate the result and offer a play control.
globalThis.__qhMediaSources = function(dom) {
    "use strict";
    const {EventTarget,Event,enqueue,origin,supported,allowed}=dom;
    const limit=512*1024, token={}, urls=new Map(), sources=new WeakSet();
    const create=Object.create, freeze=Object.freeze, Bytes=Uint8Array, Raw=ArrayBuffer;
    const call=fn=>Function.prototype.call.bind(fn);
    const lookup=call(Map.prototype.get), register=call(Map.prototype.set), forget=call(Map.prototype.delete);
    const add=call(WeakSet.prototype.add), has=call(WeakSet.prototype.has);
    const dispatch=call(EventTarget.prototype.dispatchEvent);
    const set=call(Bytes.prototype.set), encode=call(Bytes.prototype.toBase64);
    const bytesOf=globalThis.__qhBufferBytes;
    delete globalThis.__qhBufferBytes;
    const proto=Object.getPrototypeOf(Bytes.prototype);
    const getter=(obj,key)=>call(Object.getOwnPropertyDescriptor(obj,key).get);
    const length=getter(proto,"byteLength"), buffer=getter(proto,"buffer");
    const rawLength=getter(Raw.prototype,"byteLength");
    let active=null, serial=0;
    function invalid() { throw new DOMException("Media source is not ready","InvalidStateError"); }
    function quota() { throw new DOMException("Media source limit reached","QuotaExceededError"); }
    function emit(target,type) { dispatch(target,new Event(type)); }
    function accepts(type) {
        return supported(type)==="probably" && /\bavc1\./.test(type);
    }
    class SourceBuffer extends EventTarget {
        constructor(key) {
            super();
            if (key!==token) throw new TypeError("Illegal constructor");
        }
        get updating() { return active?.buffer===this && active.busy; }
        appendBuffer(input) {
            const a=active;
            if (a?.buffer!==this || a.busy || a.ended) invalid();
            if (input===undefined) throw new TypeError("Expected buffer");
            const bytes=bytesOf(input), size=length(bytes);
            rawLength(buffer(bytes)); // Reject SharedArrayBuffer and shared views.
            if (size>limit-a.size) quota();
            if (!enqueue(()=>{
                if (active!==a) return;
                emit(this,"updatestart");
                if (active!==a) return;
                a.busy=false;
                emit(this,"update");
                emit(this,"updateend");
            })) quota();
            // The caller may mutate, transfer or resize its buffer before updateend.
            a.storage ??= new Raw(limit);
            set(new Bytes(a.storage),bytes,a.size);
            a.size+=size;
            a.busy=true;
        }
    }
    class MediaSource extends EventTarget {
        constructor() { super(); add(sources,this); }
        static isTypeSupported(type) { return accepts(`${type}`); }
        get readyState() {
            return active?.source!==this ? "closed" : active.ended ? "ended" : "open";
        }
        get sourceBuffers() {
            return freeze(active?.source===this && active.buffer ? [active.buffer] : []);
        }
        addSourceBuffer(type) {
            type=`${type}`;
            if (!type) throw new TypeError("Empty media type");
            if (!accepts(type)) throw new DOMException("Unsupported media type","NotSupportedError");
            if (active?.source!==this || active.ended) invalid();
            if (active.buffer) quota();
            return active.buffer=new SourceBuffer(token);
        }
        endOfStream(error) {
            const a=active;
            if (a?.source!==this || a.ended || a.busy) invalid();
            if (error!==undefined && error!=="network" && error!=="decode")
                throw new TypeError("Invalid media error");
            if (!enqueue(()=>{ if (active===a) emit(this,"sourceended"); })) quota();
            if (error===undefined && a.size) a.data=encode(new Bytes(a.storage,0,a.size));
            a.storage=null;
            a.ended=true;
        }
    }
    for (const type of [MediaSource,SourceBuffer]) {
        Object.defineProperty(type.prototype,Symbol.toStringTag,{value:type.name,configurable:true});
        Object.defineProperty(globalThis,type.name,{value:type,writable:true,configurable:true});
    }
    Object.defineProperties(URL,{
        createObjectURL:{writable:true,configurable:true,value(source) {
            if (!has(sources,source)) throw new TypeError("Expected MediaSource");
            if (serial>=64) quota();
            const url="blob:"+origin()+"/qh-mse-"+(++serial);
            register(urls,url,source);
            return url;
        }},
        revokeObjectURL:{writable:true,configurable:true,value(url) { forget(urls,`${url}`); }}
    });
    function detach(s) {
        if (active?.element!==s) return;
        const source=active.source;
        active=null;
        enqueue(()=>emit(source,"sourceclose"));
    }
    function select(s,attach) {
        const url=s.attrs.src;
        if (active?.element===s) {
            if (url===active.url) return true;
            if (attach) detach(s);
        }
        const source=lookup(urls,url);
        if (!source || !s.connected) return false;
        // A click can assign src and call play before the selection task runs.
        // Leave the handle unconsumed until that task verifies its live owner.
        if (!attach) return !!s.mediaChoice.pending && (!active || active.element===s);
        if (active) return false;
        const a={source,element:s,url,buffer:null,storage:null,size:0,busy:false,ended:false,data:null};
        if (!enqueue(()=>{ if (active===a && s.attrs.src===url && allowed(s)) emit(source,"sourceopen"); }))
            return false;
        forget(urls,url);
        active=a;
        return true;
    }
    function snapshot() {
        if (!active?.data) return;
        const {element:s,url,data}=active;
        if (!s.connected || s.attrs.src!==url || s.attrs.controls===undefined ||
            s.mediaChoice.pending || s.mediaChoice.url!==url || !allowed(s)) return;
        const out=create(null);
        out.node=s.id;
        out.videoURL=url;
        out.data=data;
        return out;
    }
    return {select,detach,snapshot,registered:url=>!!lookup(urls,url)};
};
