(() => {
    "use strict";
    const text = value => `${value}`.toWellFormed();
    function requireArgs(count, minimum) {
        if (count < minimum) throw new TypeError("Missing URLSearchParams argument");
    }

    // decodeURIComponent rejects the whole component on a malformed escape.
    // In that case recover valid bytes, replacing only malformed UTF-8 subsequences.
    function decodeUTF8(run) {
        const escaped = typeof run === "string", step = escaped ? 3 : 1;
        let out = "", point = 0, pending = 0, low = 0x80, high = 0xbf;
        for (let i = 0; i < run.length; i += step) {
            const b = escaped ? parseInt(run.slice(i + 1, i + 3), 16) : run[i];
            if (pending) {
                if (b < low || b > high) {
                    out += "\ufffd";
                    pending = 0;
                    i -= step; // Reprocess this byte as a potential lead byte.
                } else {
                    point = (point << 6) | (b & 63);
                    if (--pending === 0) out += String.fromCodePoint(point);
                }
                low = 0x80;
                high = 0xbf;
            } else if (b < 0x80) out += String.fromCharCode(b);
            else if (b < 0xc2 || b > 0xf4) out += "\ufffd";
            else {
                pending = b < 0xe0 ? 1 : b < 0xf0 ? 2 : 3;
                point = b & (63 >> pending);
                if (b === 0xe0) low = 0xa0;
                if (b === 0xed) high = 0x9f;
                if (b === 0xf0) low = 0x90;
                if (b === 0xf4) high = 0x8f;
            }
        }
        return pending ? out + "\ufffd" : out;
    }
    globalThis.__qhDecodeUTF8 = decodeUTF8;
    function decode(value) {
        const spaced = value.replace(/\+/g, " ");
        try { return decodeURIComponent(spaced); }
        catch (_) { return spaced.replace(/(?:%[0-9a-f]{2})+/gi, decodeUTF8); }
    }
    function encode(value) {
        return encodeURIComponent(value).replace(/[!'()~]/g,
            c => "%" + c.charCodeAt(0).toString(16).toUpperCase()).replace(/%20/g, "+");
    }

    function parse(init) {
        const pairs = [];
        if (init == null) return pairs;
        if (typeof init === "object" || typeof init === "function") {
            const iterator = init[Symbol.iterator];
            if (iterator != null) {
                for (const pair of {[Symbol.iterator]: () => iterator.call(init)}) {
                    if (pair === null || (typeof pair !== "object" && typeof pair !== "function"))
                        throw new TypeError("Expected name/value pair");
                    const values = [];
                    for (const item of pair) {
                        if (values.length === 2) throw new TypeError("Expected two items");
                        values.push(text(item));
                    }
                    if (values.length !== 2) throw new TypeError("Expected two items");
                    pairs.push(values);
                }
                return pairs;
            }
            // Distinct record keys can become equal after USVString conversion.
            const record = new Map();
            for (const key of Reflect.ownKeys(init)) {
                if (Object.prototype.propertyIsEnumerable.call(init, key))
                    record.set(text(key), text(init[key]));
            }
            return Array.from(record);
        }
        for (const field of text(init).replace(/^\?/, "").split("&")) {
            if (!field) continue;
            const i = field.indexOf("=");
            pairs.push(i < 0 ? [decode(field), ""] : [decode(field.slice(0, i)), decode(field.slice(i + 1))]);
        }
        return pairs;
    }

    function* iterate(pairs, index) {
        for (const pair of pairs) yield index === undefined ? pair.slice() : pair[index];
    }

    const serialize = pairs => pairs.map(([k, v]) => encode(k) + "=" + encode(v)).join("&");
    let bindQuery, replaceQuery;
    class URLSearchParams {
        #pairs;
        #notify;
        static {
            bindQuery = (params, notify) => { params.#notify = notify; };
            replaceQuery = (params, query) => {
                // Iterators retain their index into the original list across URL updates.
                params.#pairs.length = 0;
                for (const pair of parse(query)) params.#pairs.push(pair);
            };
        }
        constructor(init = "") { this.#pairs = parse(init); }
        get size() { return this.#pairs.length; }
        append(name, value) {
            requireArgs(arguments.length, 2);
            this.#pairs.push([text(name), text(value)]);
            this.#notify?.(serialize(this.#pairs));
        }
        delete(name, value = undefined) {
            requireArgs(arguments.length, 1);
            name = text(name);
            if (value !== undefined) value = text(value);
            let write = 0;
            for (const pair of this.#pairs) {
                if (pair[0] !== name || (value !== undefined && pair[1] !== value))
                    this.#pairs[write++] = pair;
            }
            this.#pairs.length = write;
            this.#notify?.(serialize(this.#pairs));
        }
        get(name) {
            requireArgs(arguments.length, 1);
            name = text(name);
            return this.#pairs.find(pair => pair[0] === name)?.[1] ?? null;
        }
        getAll(name) {
            requireArgs(arguments.length, 1);
            name = text(name);
            return this.#pairs.filter(pair => pair[0] === name).map(pair => pair[1]);
        }
        has(name, value = undefined) {
            requireArgs(arguments.length, 1);
            name = text(name);
            if (value !== undefined) value = text(value);
            return this.#pairs.some(pair => pair[0] === name && (value === undefined || pair[1] === value));
        }
        set(name, value) {
            requireArgs(arguments.length, 2);
            name = text(name);
            value = text(value);
            let found = false, write = 0;
            for (const pair of this.#pairs) {
                if (pair[0] === name) {
                    if (found) continue;
                    found = true;
                    pair[1] = value;
                }
                this.#pairs[write++] = pair;
            }
            this.#pairs.length = write;
            if (!found) this.#pairs.push([name, value]);
            this.#notify?.(serialize(this.#pairs));
        }
        sort() {
            this.#pairs.sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0);
            this.#notify?.(serialize(this.#pairs));
        }
        entries() { return iterate(this.#pairs); }
        keys() { return iterate(this.#pairs, 0); }
        values() { return iterate(this.#pairs, 1); }
        forEach(callback, thisArg = undefined) {
            if (typeof callback !== "function") throw new TypeError("Expected a callback");
            for (const [name, value] of this.#pairs) callback.call(thisArg, value, name, this);
        }
        toString() { return serialize(this.#pairs); }
    }
    const proto = URLSearchParams.prototype;
    for (const key of Object.getOwnPropertyNames(proto)) {
        if (key !== "constructor") Object.defineProperty(proto, key, {enumerable: true});
    }
    Object.defineProperty(proto, Symbol.iterator, {value: proto.entries, writable: true, configurable: true});
    Object.defineProperty(proto, Symbol.toStringTag, {value: "URLSearchParams", configurable: true});
    Object.defineProperty(globalThis, "URLSearchParams", {value: URLSearchParams, writable: true, configurable: true});

    // Value objects for ordinary HTTP(S) links and opaque paths. Credentials,
    // IDNA conversion, IPv6 and numeric host shorthand are outside this subset.
    // These are inert strings. The host separately validates every network request.
    const clean = input => text(input).replace(/[\t\r\n]/g, "");
    function escapePart(value, extra, space = true) {
        let out = "";
        for (const c of value) {
            const n = c.codePointAt(0);
            if (n >= 127) out += encodeURIComponent(c);
            else if (n < 32 || (space && n === 32) || extra.includes(c)) out += "%" + n.toString(16).toUpperCase().padStart(2, "0");
            else out += c;
        }
        return out;
    }
    const queryText = (query, opaque) => opaque ? escapePart(query, '"#<>') : escapePart(query, '"#<>\'');
    const fragmentText = fragment => escapePart(fragment, '"<>`');
    function pathText(value, special = true) {
        const path = special ? value.replace(/\\/g, "/") : value;
        const parts = (path.startsWith("/") ? path.slice(1) : path).split("/");
        const result = [];
        for (let i = 0; i < parts.length; i++) {
            const dots = parts[i].replace(/%2e/gi, ".");
            if (dots === "." || dots === "..") {
                if (dots === "..") result.pop();
                if (i === parts.length - 1) result.push("");
            } else result.push(escapePart(parts[i], '"#<>?`{}^'));
        }
        return "/" + result.join("/");
    }
    function portText(value, protocol) {
        if (value === "") return "";
        if (!/^\d+$/.test(value) || Number(value) > 65535) throw new TypeError("Invalid port");
        const defaults = {"ftp:":21,"http:":80,"https:":443,"ws:":80,"wss:":443};
        return Number(value) === defaults[protocol] ? "" : String(Number(value));
    }
    function authority(value, protocol, defaultPort = "") {
        const match = /^([a-z0-9._-]+)(?::(\d*))?$/i.exec(value);
        if (!match) throw new TypeError("Unsupported host");
        const hostname = match[1].toLowerCase();
        if (/(?:^|\.)(?:\d+|0x[\da-f]+)\.?$/.test(hostname)) {
            const parts = hostname.split(".");
            if (parts.length !== 4 || parts.some(p => !/^(?:0|[1-9]\d{0,2})$/.test(p) || Number(p)>255))
                throw new TypeError("Unsupported IP address");
        }
        return {hostname, port:portText(match[2] ?? defaultPort, protocol)};
    }
    function resolve(input, base) {
        let ref = clean(input).replace(/^[\0- ]+|[\0- ]+$/g, "");
        const fragment = ref.indexOf("#");
        const hash = fragment < 0 ? "" : "#" + fragmentText(ref.slice(fragment + 1));
        if (fragment >= 0) ref = ref.slice(0, fragment);
        const query = ref.indexOf("?");
        const scheme = /^[a-z][a-z0-9+.-]*:/i.exec(ref);
        if (!scheme && base?.opaque) {
            if (fragment !== 0) throw new TypeError("Only a fragment can resolve against an opaque base");
            return {...base, hash};
        }
        const special = scheme && /^(?:ftp|file|https?|wss?):$/i.test(scheme[0]);
        // A non-special scheme is opaque only without an initial slash. Values
        // such as aaa:/b are hierarchical and can resolve relative paths even
        // though they have no network origin.
        const opaque = scheme && !special && !ref.slice(scheme[0].length).startsWith("/");
        const search = query < 0 ? "" : "?" + queryText(ref.slice(query + 1), opaque);
        if (query >= 0) ref = ref.slice(0, query);
        if (opaque) {
            const path = ref.slice(scheme[0].length);
            if (path.startsWith("/")) throw new TypeError("Unsupported hierarchical scheme");
            // Opaque paths retain internal spaces. A space immediately before
            // the query or fragment delimiter is percent encoded by the parser.
            const pathname = escapePart(path, "", false).replace(/ $/, "%20");
            return {opaque:true, protocol:scheme[0].toLowerCase(), hostname:"", port:"", pathname, search, hash};
        }
        if (scheme && !special) {
            const protocol = scheme[0].toLowerCase();
            const path = ref.slice(scheme[0].length);
            if (path.startsWith("//")) {
                const slash = path.indexOf("/", 2);
                const rawHost = path.slice(2, slash < 0 ? path.length : slash);
                const host = rawHost ? authority(rawHost, protocol) : {hostname:"", port:""};
                return {nonSpecial:true, authority:true, protocol, ...host,
                        pathname:slash < 0 ? "" : pathText(path.slice(slash),false), search, hash};
            }
            return {nonSpecial:true, authority:false, protocol, hostname:"", port:"",
                    pathname:pathText(path,false), search, hash};
        }
        if (!base?.nonSpecial) ref = ref.replace(/\\/g, "/");
        if (scheme) {
            if (!/^https?:\/\//i.test(ref)) throw new TypeError("Unsupported URL");
            ref = ref.slice(scheme[0].length);
        } else if (!base) throw new TypeError("A relative URL needs a base");
        if (ref.startsWith("//")) {
            const protocol = scheme ? scheme[0].toLowerCase() : base.protocol;
            const slash = ref.indexOf("/", 2);
            const rawHost = ref.slice(2, slash < 0 ? ref.length : slash);
            const nonSpecial = !!base?.nonSpecial;
            const host = rawHost ? authority(rawHost, protocol) :
                (nonSpecial ? {hostname:"",port:""} : authority(rawHost,protocol));
            return {protocol, ...host, nonSpecial, authority:nonSpecial,
                    pathname:slash < 0 ? (nonSpecial ? "" : "/") : pathText(ref.slice(slash),!nonSpecial), search, hash};
        }
        if (!ref) return {...base, search:search || base.search, hash};
        const path = ref.startsWith("/") ? ref : base.pathname.slice(0, base.pathname.lastIndexOf("/") + 1) + ref;
        return {...base, pathname:pathText(path,!base.nonSpecial), search, hash};
    }

    class URL {
        #parts;
        #params;
        constructor(value, base = undefined) {
            requireArgs(arguments.length, 1);
            const input = text(value);
            this.#parts = resolve(input, base === undefined ? undefined : resolve(base));
        }
        static canParse(value, base = undefined) {
            requireArgs(arguments.length, 1);
            return URL.parse(value, base) !== null;
        }
        static parse(value, base = undefined) {
            requireArgs(arguments.length, 1);
            value = text(value);
            if (base !== undefined) base = text(base);
            try { return new URL(value, base); } catch (_) { return null; }
        }
        get protocol() { return this.#parts.protocol; }
        set protocol(value) {
            const protocol = clean(value).toLowerCase().replace(/:?$/, ":");
            if (this.#parts.opaque) {
                if (/^[a-z][a-z0-9+.-]*:$/.test(protocol) && !/^(?:ftp|file|https?|wss?):$/.test(protocol))
                    this.#parts.protocol = protocol;
                return;
            }
            if (this.#parts.nonSpecial) {
                if (/^[a-z][a-z0-9+.-]*:$/.test(protocol) && !/^(?:ftp|file|https?|wss?):$/.test(protocol))
                    this.#parts.protocol = protocol;
                return;
            }
            if (protocol !== "http:" && protocol !== "https:") return;
            this.#parts.protocol = protocol;
            this.#parts.port = portText(this.#parts.port, protocol);
        }
        get host() { return this.hostname + (this.port ? ":" + this.port : ""); }
        set host(value) {
            value = clean(value);
            if (this.#parts.opaque) return;
            try {
                Object.assign(this.#parts, authority(value, this.protocol, this.port));
                if (this.#parts.nonSpecial) this.#parts.authority = true;
            } catch (_) {}
        }
        get hostname() { return this.#parts.hostname; }
        set hostname(value) {
            value = clean(value);
            if (!value.includes(":")) this.host = value;
        }
        get port() { return this.#parts.port; }
        set port(value) {
            value = clean(value);
            if (this.#parts.opaque || (this.#parts.nonSpecial && (!this.#parts.authority || !this.#parts.hostname))) return;
            try { this.#parts.port = portText(value, this.protocol); } catch (_) {}
        }
        get origin() {
            if (!this.#parts.opaque && !this.#parts.nonSpecial) return this.protocol + "//" + this.host;
            if (this.protocol === "blob:" && /^https?:\/\//i.test(this.pathname))
                return URL.parse(this.pathname)?.origin ?? "null";
            return "null";
        }
        get pathname() { return this.#parts.pathname; }
        set pathname(value) {
            if (this.#parts.opaque) return;
            value = clean(value);
            this.#parts.pathname = this.#parts.nonSpecial && this.#parts.authority && value === "" ? "" :
                pathText(value,!this.#parts.nonSpecial);
        }
        get hash() { return this.#parts.hash === "#" ? "" : this.#parts.hash; }
        set hash(value) {
            value = clean(value);
            this.#parts.hash = value ? "#" + fragmentText(value.replace(/^#/, "")) : "";
        }
        get search() { return this.#parts.search === "?" ? "" : this.#parts.search; }
        set search(value) {
            value = clean(value);
            this.#parts.search = value ? "?" + queryText(value.replace(/^\?/, ""), this.#parts.opaque) : "";
            if (this.#params) replaceQuery(this.#params, this.#parts.search);
        }
        get searchParams() {
            if (!this.#params) {
                this.#params = new URLSearchParams(this.#parts.search);
                bindQuery(this.#params, query => { this.#parts.search = query ? "?" + query : ""; });
            }
            return this.#params;
        }
        get href() {
            const prefix = this.#parts.opaque ? this.protocol : this.#parts.nonSpecial ?
                this.protocol + (this.#parts.authority ? "//" + this.host : "") : this.origin;
            const guard = this.#parts.nonSpecial && !this.#parts.authority && this.pathname.startsWith("//") ? "/." : "";
            return prefix + guard + this.pathname + this.#parts.search + this.#parts.hash;
        }
        set href(value) {
            this.#parts = resolve(value);
            if (this.#params) replaceQuery(this.#params, this.#parts.search);
        }
        toString() { return this.href; }
        toJSON() { return this.href; }
    }
    for (const key of Object.getOwnPropertyNames(URL.prototype)) {
        if (key !== "constructor") Object.defineProperty(URL.prototype, key, {enumerable: true});
    }
    Object.defineProperty(URL.prototype, Symbol.toStringTag, {value: "URL", configurable: true});
    Object.defineProperty(globalThis, "URL", {value: URL, writable: true, configurable: true});
})();
