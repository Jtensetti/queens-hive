(() => {
    "use strict";
    const codes = new Map();
    class DOMException extends Error {
        #message;
        #name;
        constructor(message = "", name = "Error") {
            super();
            this.#message = `${message}`;
            this.#name = `${name}`;
        }
        get message() { return this.#message; }
        get name() { return this.#name; }
        get code() { return codes.get(this.#name) ?? 0; }
    }

    // Web IDL retains all 25 constants, but 2, 6 and 16 no longer map to names.
    const legacy = [
        ["INDEX_SIZE_ERR","IndexSizeError"], ["DOMSTRING_SIZE_ERR"],
        ["HIERARCHY_REQUEST_ERR","HierarchyRequestError"], ["WRONG_DOCUMENT_ERR","WrongDocumentError"],
        ["INVALID_CHARACTER_ERR","InvalidCharacterError"], ["NO_DATA_ALLOWED_ERR"],
        ["NO_MODIFICATION_ALLOWED_ERR","NoModificationAllowedError"], ["NOT_FOUND_ERR","NotFoundError"],
        ["NOT_SUPPORTED_ERR","NotSupportedError"], ["INUSE_ATTRIBUTE_ERR","InUseAttributeError"],
        ["INVALID_STATE_ERR","InvalidStateError"], ["SYNTAX_ERR","SyntaxError"],
        ["INVALID_MODIFICATION_ERR","InvalidModificationError"], ["NAMESPACE_ERR","NamespaceError"],
        ["INVALID_ACCESS_ERR","InvalidAccessError"], ["VALIDATION_ERR"],
        ["TYPE_MISMATCH_ERR","TypeMismatchError"], ["SECURITY_ERR","SecurityError"],
        ["NETWORK_ERR","NetworkError"], ["ABORT_ERR","AbortError"],
        ["URL_MISMATCH_ERR","URLMismatchError"], ["QUOTA_EXCEEDED_ERR","QuotaExceededError"],
        ["TIMEOUT_ERR","TimeoutError"], ["INVALID_NODE_TYPE_ERR","InvalidNodeTypeError"],
        ["DATA_CLONE_ERR","DataCloneError"]
    ];
    legacy.forEach(([key,name], i) => {
        if (name) codes.set(name,i+1);
        for (const target of [DOMException, DOMException.prototype])
            Object.defineProperty(target,key,{value:i+1,enumerable:true});
    });

    const typedArray = Object.getPrototypeOf(Uint8Array.prototype);
    const kind = Object.getOwnPropertyDescriptor(typedArray,Symbol.toStringTag).get;
    const length = Object.getOwnPropertyDescriptor(typedArray,"length").get;
    const width = cp => cp < 0x80 ? 1 : cp < 0x800 ? 2 : cp < 0x10000 ? 3 : 4;
    function writeUTF8(source, destination) {
        const limit = length.call(destination);
        let read = 0, written = 0;
        while (read < source.length && written < limit) {
            let cp = source.codePointAt(read);
            if (cp >= 0xd800 && cp <= 0xdfff) cp = 0xfffd;
            const size = width(cp);
            if (written + size > limit) break;
            read += size === 4 ? 2 : 1;
            if (size === 1) destination[written++] = cp;
            else {
                const lead = size === 2 ? 0xc0 : size === 3 ? 0xe0 : 0xf0;
                destination[written++] = lead | (cp >> (6 * (size - 1)));
                for (let shift = 6 * (size - 2); shift >= 0; shift -= 6)
                    destination[written++] = 0x80 | ((cp >> shift) & 63);
            }
        }
        return {read,written};
    }

    const encoders = new WeakSet();
    function checkEncoder(receiver) {
        if (!encoders.has(receiver)) throw new TypeError("Expected TextEncoder");
    }
    class TextEncoder {
        constructor() { encoders.add(this); }
        get encoding() { checkEncoder(this); return "utf-8"; }
        encode(input = "") {
            checkEncoder(this);
            const source = `${input}`;
            // Size exactly once. Lone UTF-16 surrogates and U+FFFD both need three bytes.
            let bytes = 0;
            for (let i = 0; i < source.length;) {
                const size = width(source.codePointAt(i));
                bytes += size;
                i += size === 4 ? 2 : 1;
            }
            const result = new Uint8Array(bytes);
            writeUTF8(source, result);
            return result;
        }
        encodeInto(input, destination) {
            checkEncoder(this);
            if (arguments.length < 2) throw new TypeError("Missing encodeInto argument");
            const source = `${input}`;
            if (kind.call(destination) !== "Uint8Array") throw new TypeError("Expected Uint8Array");
            return writeUTF8(source, destination);
        }
    }

    function invalidByte(fatal) {
        if (fatal) throw new TypeError("Invalid UTF-8");
        return "\ufffd";
    }

    function decoderState() {
        return {point:0,pending:0,low:0x80,high:0xbf,seen:false};
    }
    function decodeUTF8(run, state = decoderState(), stream, fatal) {
        const escaped = typeof run === "string", step = escaped ? 3 : 1;
        let out = "";
        let {point, pending, low, high} = state;
        for (let i = 0; i < run.length; i += step) {
            const b = escaped ? parseInt(run.slice(i + 1, i + 3), 16) : run[i];
            if (pending) {
                if (b < low || b > high) {
                    out += invalidByte(fatal);
                    pending = 0;
                    i -= step; // Reprocess this byte as a potential lead byte.
                } else {
                    point = (point << 6) | (b & 63);
                    if (--pending === 0) out += String.fromCodePoint(point);
                }
                low = 0x80;
                high = 0xbf;
            } else if (b < 0x80) out += String.fromCharCode(b);
            else if (b < 0xc2 || b > 0xf4) out += invalidByte(fatal);
            else {
                pending = b < 0xe0 ? 1 : b < 0xf0 ? 2 : 3;
                point = b & (63 >> pending);
                if (b === 0xe0) low = 0xa0;
                if (b === 0xed) high = 0x9f;
                if (b === 0xf0) low = 0x90;
                if (b === 0xf4) high = 0x8f;
            }
        }
        if (stream) {
            state.point = point;
            state.pending = pending;
            state.low = low;
            state.high = high;
        } else if (pending) out += invalidByte(fatal);
        return out;
    }
    globalThis.__qhDecodeUTF8 = decodeUTF8;

    // Use the actual buffer bounds even if a script shadows the view properties.
    const Bytes = Uint8Array, view = ArrayBuffer.isView;
    function getter(proto, key) {
        return Function.prototype.call.bind(Object.getOwnPropertyDescriptor(proto,key).get);
    }
    function bounds(proto) {
        const buffer = getter(proto,"buffer"), offset = getter(proto,"byteOffset"), size = getter(proto,"byteLength");
        return input => new Bytes(buffer(input),offset(input),size(input));
    }
    const typedBytes = bounds(typedArray), dataBytes = bounds(DataView.prototype);
    const bufferSize = getter(ArrayBuffer.prototype,"byteLength");
    function bytesOf(input) {
        if (input === undefined) return new Bytes();
        if (view(input)) return kind.call(input) ? typedBytes(input) : dataBytes(input);
        return new Bytes(input,0,bufferSize(input));
    }
    function checkOptions(value) {
        if (value != null && typeof value !== "object" && typeof value !== "function")
            throw new TypeError("Expected decoder options");
    }
    class TextDecoder {
        #encoding = "utf-8";
        #fatal;
        #ignoreBOM;
        #state;
        constructor(label = "utf-8", options) {
            const name = `${label}`.replace(/^[\t\n\f\r ]+|[\t\n\f\r ]+$/g,"").toLowerCase();
            checkOptions(options);
            this.#fatal = !!options?.fatal;
            this.#ignoreBOM = !!options?.ignoreBOM;
            if (!["utf-8","utf8","unicode-1-1-utf-8","unicode11utf8","unicode20utf8","x-unicode20utf8"].includes(name))
                throw new RangeError("Unsupported text encoding");
        }
        get encoding() { return this.#encoding; }
        get fatal() { return this.#fatal; }
        get ignoreBOM() { return this.#ignoreBOM; }
        decode(input = undefined, options) {
            const fatal = this.#fatal;
            const bytes = bytesOf(input);
            checkOptions(options);
            const stream = !!options?.stream;
            // Keep at most a partial code point between calls, never a caller's buffer.
            const state = this.#state ?? decoderState();
            this.#state = undefined;
            let out = decodeUTF8(bytes,state,stream,fatal);
            if (!state.seen && out.length) {
                state.seen = true;
                if (!this.#ignoreBOM && out[0] === "\ufeff") out = out.slice(1);
            }
            if (stream) this.#state = state;
            return out;
        }
    }

    for (const type of [TextEncoder, TextDecoder, DOMException]) {
        Object.defineProperty(type.prototype,Symbol.toStringTag,{value:type.name,configurable:true});
        for (const key of Object.getOwnPropertyNames(type.prototype)) {
            if (key !== "constructor" && !key.endsWith("_ERR"))
                Object.defineProperty(type.prototype,key,{enumerable:true});
        }
        Object.defineProperty(globalThis,type.name,{value:type,writable:true,configurable:true});
    }
})();
