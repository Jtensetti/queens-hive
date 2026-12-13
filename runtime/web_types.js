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

    for (const type of [TextEncoder, DOMException]) {
        Object.defineProperty(type.prototype,Symbol.toStringTag,{value:type.name,configurable:true});
        for (const key of Object.getOwnPropertyNames(type.prototype)) {
            if (key !== "constructor" && !key.endsWith("_ERR"))
                Object.defineProperty(type.prototype,key,{enumerable:true});
        }
        Object.defineProperty(globalThis,type.name,{value:type,writable:true,configurable:true});
    }
})();
