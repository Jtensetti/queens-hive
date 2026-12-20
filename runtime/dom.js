(() => {
    "use strict";
    // Keep the host-facing wire value independent of page-modified prototypes.
    // JSON.stringify consults inherited toJSON methods and indexed writes can
    // hit prototype setters, so every wire container has no prototype.
    const primordialDefine=Object.defineProperty, primordialDefines=Object.defineProperties;
    const primordialCreate=Object.create, primordialDescriptor=Object.getOwnPropertyDescriptor;
    const primordialSetPrototype=Object.setPrototypeOf;
    const primordialApply=Reflect.apply, primordialBind=Function.prototype.bind;
    const primordialWeakGet=WeakMap.prototype.get;
    const primordialMapGet=Map.prototype.get, primordialMapHas=Map.prototype.has;
    const primordialMapSet=Map.prototype.set, primordialMapClear=Map.prototype.clear;
    const primordialMapForEach=Map.prototype.forEach;
    const primordialSetHas=Set.prototype.has, primordialSetAdd=Set.prototype.add;
    const primordialSetForEach=Set.prototype.forEach, primordialSetClear=Set.prototype.clear;
    const primordialLower=String.prototype.toLowerCase, primordialSlice=String.prototype.slice;
    const primordialIndexOf=String.prototype.indexOf;
    const primordialCharCode=String.prototype.charCodeAt;
    function wireArray(values=[]) {
        // Array literals define initial own indices without invoking inherited
        // setters. Remove the prototype immediately so later indexed writes
        // cannot be intercepted and inherited serializers are absent.
        return primordialSetPrototype(values,null);
    }
    const wireRecord=()=>primordialCreate(null);
    const dataFunction=(target,key)=>typeof primordialDescriptor(target,key)?.value==="function";
    const bind=(fn,target)=>primordialApply(primordialBind,fn,[target]);
    const weakGet=(table,key)=>primordialApply(primordialWeakGet,table,[key]);
    const mapGet=(table,key)=>primordialApply(primordialMapGet,table,[key]);
    const mapHas=(table,key)=>primordialApply(primordialMapHas,table,[key]);
    const mapSet=(table,key,value)=>primordialApply(primordialMapSet,table,[key,value]);
    const mapClear=table=>primordialApply(primordialMapClear,table,[]);
    const lower=value=>primordialApply(primordialLower,value,[]);
    const nodes = new WeakMap(), byId = new Map(), listeners = new WeakMap();
    const parserScripts = new Map(), executableScripts = new Map(), resourceScripts = new Map();
    const pendingFrames = new Map(), initialFrames = new Set(), MAX_FRAME_REQUESTS = 16;
    const metaCSPPolicies=wireArray(), metaCSPSeen=new Set();
    let metaCSPBytes=0, metaCSPOverflow=false;
    let nextId = 1, nextNodeSerial = 1, document, loadURL, historyURL, listenerErrors = 0, activeScript = null;
    let initialized=false;
    let restrictedScripts = false;
    let lockedSinks = false, lockParserSinks = false;
    const SinkError=TypeError;
    function rejectString() {
        throw new SinkError("This document requires a Trusted Type");
    }
    let viewport=1280, viewportHeight=800, screenWidth=1280, screenHeight=800;
    // Crownboard does not receive native display metrics. Expose only the
    // initial viewport dimensions already available to the page, then keep
    // them stable when the app window is resized. This supplies the common
    // Screen surface without adding another fingerprinting signal.
    const screen=primordialCreate(null);
    primordialDefines(screen,{
        width:{get:()=>screenWidth,enumerable:true},
        height:{get:()=>screenHeight,enumerable:true},
        availWidth:{get:()=>screenWidth,enumerable:true},
        availHeight:{get:()=>screenHeight,enumerable:true},
        [Symbol.toStringTag]:{value:"Screen"}
    });
    const geometry=globalThis.__qhGeometry({state:n=>state(n),root:()=>document,
        compileSelector,tester,matchesWidth,width:()=>viewport,height:()=>viewportHeight});
    delete globalThis.__qhGeometry;
    const element = node => node instanceof Element;
    // This is the hottest DOM primitive. Bind the captured intrinsic once so
    // prototype hardening does not add Reflect.apply and an argument array to
    // every selector, layout and mutation access.
    const state = bind(primordialWeakGet,nodes);
    const children = node => state(node).kids;
    const walk = function* (node) {
        for (const child of children(node)) {
            if (element(child)) { yield child; yield* walk(child); }
        }
    };
    const ids = new Map(), duplicates = new Map();
    // Keep only a bounded private history category for failed ID lookups. The
    // page-provided ID itself never crosses the host boundary.
    const parserIds=new Set(), scriptIds=new Set();
    let parserIdCount=0, scriptIdCount=0;
    function rememberId(name) {
        if (!name) return;
        const table=initializing ? parserIds : scriptIds;
        if (primordialApply(primordialSetHas,table,[name])) return;
        if (initializing) {
            if (parserIdCount<4096) {
                primordialApply(primordialSetAdd,table,[name]);
                parserIdCount++;
            }
        } else if (scriptIdCount<4096) {
            primordialApply(primordialSetAdd,table,[name]);
            scriptIdCount++;
        }
    }
    function idHistory(name) {
        if (primordialApply(primordialSetHas,parserIds,[name])) return "parser";
        if (primordialApply(primordialSetHas,scriptIds,[name])) return "script";
        return "unseen";
    }
    function indexId(node, name, add) {
        if (!name || state(node).owner!==document) return;
        const current=ids.get(name);
        if (add) {
            rememberId(name);
            if (current===undefined) { ids.set(name,node); return; }
            if (current!==null) {
                duplicates.set(name,new Set([current,node]));
                ids.set(name,null);
            } else duplicates.get(name).add(node);
        } else if (current===node) {
            ids.delete(name);
        } else if (current===null) {
            const group=duplicates.get(name);
            group.delete(node);
            if (group.size===1) {
                ids.set(name,group.values().next().value);
                duplicates.delete(name);
            }
        }
    }
    // Autonomous elements share one registry per isolated page. Upgrade the existing
    // object in place so earlier selectors, listeners and host node IDs stay valid.
    const definitions=new Map(), constructors=new WeakMap(), waiting=new Map();
    const reserved=new Set(["annotation-xml","color-profile","font-face","font-face-src",
        "font-face-uri","font-face-format","font-face-name","missing-glyph"]);
    function customName(name) {
        if (!/^[a-z][.0-9_a-z-]*-[.0-9_a-z-]*$/.test(name) || reserved.has(name))
            throw new SyntaxError("Invalid custom element name");
    }
    const errorClass=globalThis.__qhErrorClass;
    delete globalThis.__qhErrorClass;
    // Only the last single-node lookup in this listener, never a selector,
    // ID or node. It need not be the receiver that caused the exception.
    let firstCallbackError, lastLookup, lastIdHistory;
    function observeLookup(kind,node,history) {
        if (lastLookup!==undefined) {
            lastLookup=kind+(node===null ? "-miss" : "-hit");
            lastIdHistory=node===null && kind==="id" ? history : undefined;
        }
        return node;
    }
    function callbackFailed(phase,error,lookup,history) {
        listenerErrors++;
        if (firstCallbackError) return;
        firstCallbackError=wireRecord();
        firstCallbackError.phase=phase;
        firstCallbackError.cause=errorClass ? errorClass(error,firstCallbackError) : "other";
        if (lookup && firstCallbackError.cause==="null-receiver") {
            firstCallbackError.lastLookup=lookup;
            if (lookup==="id-miss" && (history==="parser" || history==="script" || history==="unseen"))
                firstCallbackError.idHistory=history;
        }
    }
    function eventPhase(type) {
        switch(type) {
            case "DOMContentLoaded": return "dom-ready";
            case "readystatechange": return "ready-state";
            case "load": return "load";
            case "error": return "resource-error";
            case "click": return "click";
            default: return "event";
        }
    }
    function react(node, key, ...args) {
        const callback=state(node).definition?.[key];
        if (callback) {
            try { callback.call(node,...args); } catch (error) { callbackFailed("custom",error); }
        }
    }
    let controlsRevision=0, collectionRevision=0;
    function changed(node, name, oldValue, value) {
        if (oldValue!==value) geometry.changed(node,name,oldValue,value);
        if (name==="popover" && popoverMode(oldValue)!==popoverMode(value)) dropPopover(node);
        if (name==="class" && oldValue!==value) collectionRevision++;
        if (name==="id" || name==="form" || name==="type" || name==="name") controlsRevision++;
        if (node instanceof HTMLInputElement) {
            const s=state(node);
            if (name==="checked" && !s.dirtyChecked && (oldValue===null || value===null))
                s.checked=value!==null;
            if (s.checked && (name==="checked" || name==="form" || name==="name" || name==="type"))
                selectRadio(node);
        }
        if (state(node).definition?.observed.has(name))
            react(node,"attributeChangedCallback",name,oldValue,value,null);
    }
    function upgradeElement(node, def) {
        const s=state(node);
        if (!def || s.namespace || s.definition || s.attempted) return;
        s.attempted=true;
        const attrs=Object.entries(s.attrs);
        const frame={node,used:false};
        def.stack.push(frame);
        try {
            if (Reflect.construct(def.ctor,[])!==node || !frame.used) throw new TypeError("Invalid constructor");
            s.definition=def;
        } catch (error) {
            callbackFailed("upgrade",error);
            return;
        } finally { def.stack.pop(); }
        for (const [k,v] of attrs) changed(node,k,null,v);
        if (s.connected) react(node,"connectedCallback");
    }
    const customElements={
        define(name,ctor,options={}) {
            name=String(name);
            customName(name);
            if (definitions.has(name) || constructors.has(ctor) || options?.extends !== undefined)
                throw new Error("NotSupportedError");
            if (typeof ctor!=="function" || !(ctor.prototype instanceof Element))
                throw new TypeError("Expected an HTMLElement subclass");
            const def={name,ctor,stack:[]};
            for (const k of ["connectedCallback","disconnectedCallback","attributeChangedCallback"]) {
                const fn=ctor.prototype[k];
                if (fn!==undefined && typeof fn!=="function") throw new TypeError("Invalid lifecycle callback");
                def[k]=fn;
            }
            def.observed=new Set(def.attributeChangedCallback ? Array.from(ctor.observedAttributes ?? [],String) : []);
            if (definitions.has(name) || constructors.has(ctor)) throw new Error("NotSupportedError");
            definitions.set(name,def);
            constructors.set(ctor,def);
            for (const node of [...walk(document)]) if (node.localName===name) upgradeElement(node,def);
            waiting.get(name)?.resolve(ctor);
            waiting.delete(name);
        },
        get(name) { return definitions.get(String(name))?.ctor; },
        whenDefined(name) {
            try { name=String(name); customName(name); } catch (e) { return Promise.reject(e); }
            const def=definitions.get(name);
            if (def) return Promise.resolve(def.ctor);
            if (!waiting.has(name)) {
                let resolve;
                const promise=new Promise(done=>{resolve=done;});
                waiting.set(name,{promise,resolve});
            }
            return waiting.get(name).promise;
        },
        upgrade(root) {
            if (!(root instanceof Node)) throw new TypeError("Expected a Node");
            for (const node of [root,...walk(root)])
                if (element(node)) upgradeElement(node,definitions.get(node.localName));
        }
    };
    function utf8Bytes(value) {
        let total=0;
        for (let i=0;i<value.length;i++) {
            const code=primordialApply(primordialCharCode,value,[i]);
            if (code<0x80) total++;
            else if (code<0x800) total+=2;
            else if (code>=0xd800 && code<=0xdbff && i+1<value.length) {
                const next=primordialApply(primordialCharCode,value,[i+1]);
                if (next>=0xdc00 && next<=0xdfff) { total+=4; i++; }
                else total+=3;
            } else total+=3;
            if (total>65536) return total;
        }
        return total;
    }
    function asciiTrim(value) {
        let start=0, end=value.length;
        const whitespace=code=>code===0x09 || code===0x0a || code===0x0c || code===0x0d || code===0x20;
        while (start<end && whitespace(primordialApply(primordialCharCode,value,[start]))) start++;
        while (end>start && whitespace(primordialApply(primordialCharCode,value,[end-1]))) end--;
        return primordialApply(primordialSlice,value,[start,end]);
    }
    function asciiToken(value,want) {
        if (typeof value!=="string") return false;
        let start=0;
        for (let i=0;i<=value.length;i++) {
            const code=i<value.length ? primordialApply(primordialCharCode,value,[i]) : 0x20;
            if (code!==0x09 && code!==0x0a && code!==0x0c && code!==0x0d && code!==0x20) continue;
            if (i>start && primordialApply(primordialSlice,value,[start,i])===want) return true;
            start=i+1;
        }
        return false;
    }
    function setWireValues(table,denied) {
        const values=wireArray();
        primordialApply(primordialSetForEach,table,[value=>{
            if (!denied || !primordialApply(primordialSetHas,denied,[value]))
                values[values.length]=value;
        }]);
        return values;
    }
    function recordMetaCSP(node) {
        if (metaCSPOverflow) return;
        const s=state(node);
        if (s.tag!=="meta" || !s.connected || s.owner!==document ||
                !s.parent || state(s.parent).tag!=="head") return;
        const equiv=s.attrs["http-equiv"], content=s.attrs.content;
        if (typeof equiv!=="string" || lower(asciiTrim(equiv))!=="content-security-policy" ||
                typeof content!=="string" || !content) return;
        if (primordialApply(primordialSetHas,metaCSPSeen,[content])) return;
        const size=utf8Bytes(content);
        if (metaCSPPolicies.length===32 || size>65536-metaCSPBytes) {
            metaCSPOverflow=true;
            return;
        }
        primordialApply(primordialSetAdd,metaCSPSeen,[content]);
        metaCSPPolicies[metaCSPPolicies.length]=content;
        metaCSPBytes+=size;
    }
    function connect(node, on, owner, reactions=null) {
        const root = !reactions && definitions.size>0;
        if (root) reactions=[];
        const s = state(node), wasConnected=s.connected;
        s.connected = on;
        s.owner = owner;
        // Process a fully configured meta only at insertion. Attribute edits
        // while connected do not activate CSP; reinsertion evaluates the
        // current raw content and can only tighten this monotonic log.
        if (on && owner===document && s.type===1) recordMetaCSP(node);
        if (!on && s.popoverOpen) dropPopover(node);
        if (!on && s.tag==="video") mediaSources.detach(s);
        if (s.type === 1 && owner===document && (on || wasConnected)) {
            if (on) byId.set(s.id,node); else byId.delete(s.id);
            indexId(node,s.attrs.id,on);
            if (on && (s.tag==="video" || s.tag==="audio") && !s.namespace && s.attrs.src &&
                (initializing || (s.tag==="video" && mediaSources.registered(s.attrs.src))))
                selectMedia(node);
            if (on && s.tag==="source" && !s.namespace) {
                const parent=state(s.parent);
                if ((parent?.tag==="video" || parent?.tag==="audio") && !parent.namespace &&
                    parent.attrs.src===undefined && !parent.mediaChoice.active) {
                    s.emptyNotified=false;
                    selectMedia(s.parent);
                }
            }
            if (!initializing && node.localName==="iframe") scheduleFrame(node);
        }
        if (reactions && s.type===1 && on!==wasConnected && (s.definition || definitions.has(node.localName)))
            reactions.push(node);
        for (const child of s.kids) connect(child,on,owner,reactions);
        // Finish indexing the entire subtree before calling page code that may mutate it.
        if (root) for (const n of reactions) {
            const item=state(n);
            if (item.connected!==on) continue;
            if (item.definition) react(n,on ? "connectedCallback" : "disconnectedCallback");
            else if (on && owner===document) upgradeElement(n,definitions.get(n.localName));
        }
    }
    const selectorCache=new Map();
    // Conservative declaration queries for the subset the painter handles.
    // No styles are installed and no URLs are resolved during feature tests.
    function supports(property,value) {
        if (!arguments.length) throw new TypeError("Expected a CSS condition");
        property=String(property);
        if (arguments.length===1) {
            if (property.length>512) return false;
            const declaration=/^\s*\(\s*([-\w]+)\s*:\s*([^;{}]+)\)\s*$/.exec(property);
            if (!declaration) return false;
            [,property,value]=declaration;
        }
        value=String(value).trim();
        if (!value || property.length>128 || value.length>128) return false;
        if (/^--[\w-]+$/.test(property))
            return /^[#\w.%+\- \t]+$/.test(value);
        if (property.toLowerCase()==="display")
            return /^(none|block|inline|flex|grid)$/i.test(value);
        if (/^(color|background-color)$/i.test(property))
            return /^(#[0-9a-f]{3}|#[0-9a-f]{6}|var\(\s*--[\w-]+\s*\))$/i.test(value);
        return false;
    }
    // CSSOM: serialize an identifier, not a quoted string or a URL.
    function escape(value) {
        if (!arguments.length) throw new TypeError("Expected an identifier");
        const s=""+value;
        if (s==="-") return "\\-";
        let out="";
        for (let i=0;i<s.length;i++) {
            const c=s.charCodeAt(i);
            if (!c) out+="\uFFFD";
            else if (c<32 || c===127 || (c>=48 && c<=57 && (!i || (i===1 && s[0]==="-"))))
                out+="\\"+c.toString(16)+" ";
            else if (c>=128 || /[\w-]/.test(s[i])) out+=s[i];
            else out+="\\"+s[i];
        }
        return out;
    }
    Object.defineProperty(globalThis,"CSS",{value:{supports,escape},writable:true,configurable:true});

    // CSS Syntax 4.3.7–4.3.11. Consume escapes within an identifier so
    // decoded punctuation cannot become a combinator or a list delimiter.
    const trimSelectorStart=s=>s.replace(/^[ \n\t]+/,"");
    function selectorName(text) {
        if (!/^(?:--|-?(?:[A-Za-z_\\]|[^\x00-\x7f]))/.test(text))
            throw new DOMException("Invalid selector name","SyntaxError");
        let value="",offset=0;
        while (offset<text.length) {
            const plain=/^(?:[\w-]|[^\x00-\x7f])+/.exec(text.slice(offset));
            if (plain) { value+=plain[0]; offset+=plain[0].length; }
            if (text[offset]!=="\\") break;
            offset++;
            if (text[offset]==="\n") throw new DOMException("Invalid selector escape","SyntaxError");
            if (offset===text.length) { value+="\uFFFD"; break; }
            const hex=/^[0-9a-f]{1,6}/i.exec(text.slice(offset));
            if (!hex) { value+=text[offset++]; continue; }
            const code=parseInt(hex[0],16);
            value+=!code || code>0x10ffff || (code>=0xd800 && code<=0xdfff)
                ? "\uFFFD" : String.fromCodePoint(code);
            offset+=hex[0].length;
            if (offset<text.length && /[ \t\n]/.test(text[offset])) offset++;
        }
        return [value,text.slice(offset)];
    }
    function selectorList(rest,depth,name,inHas) {
        const relative=name==="has";
        if (relative && inHas) throw new DOMException("Nested :has selector","SyntaxError");
        // A comma in an attribute string or nested list is not a separator.
        let level=1, quote="", start=0, functional=false;
        const groups=[];
        for (let i=0;i<rest.length;i++) {
            const c=rest[i];
            if (quote) {
                if (c==="\\") i++;
                else if (c===quote) quote="";
            } else if (c==="\\") i++;
            else if (c==='"' || c==="'") quote=c;
            else if (c==="(") {
                level++;
                if (depth+level>6) throw new DOMException("Selector nesting limit","SyntaxError");
            } else if ((c===")" && --level===0) || (c==="," && level===1)) {
                try {
                    const branch=trimSelectorStart(rest.slice(start,i));
                    const leading=relative && /^[>+~]/.test(branch) ? branch[0] : "";
                    const plan=compileSelector(leading ? branch.slice(1) : branch,depth+1,inHas || relative);
                    if (leading===">") plan.groups[0][0].direct=true;
                    else if (leading) plan.groups[0][0].sibling=leading;
                    groups.push(...plan.groups);
                    functional ||= plan.functional;
                } catch (error) {
                    // :not and :has are strict. :is and :where ignore bad branches.
                    if (relative || name==="not" || !(error instanceof DOMException) || error.name!=="SyntaxError") throw error;
                }
                if (!level) return {groups,functional,relative,length:i+1};
                start=i+1;
            }
        }
        throw new DOMException("Unclosed selector","SyntaxError");
    }
    // Parse An+B without stripping spaces inside numbers, signs or units.
    // "of <selector-list>" requires filtered positions and is not accepted.
    function progression(source) {
        const s=source.replace(/^[ \t\n]+|[ \t\n]+$/g,"").toLowerCase();
        if (s==="odd" || s==="even") return [2,s==="odd" ? 1 : 0];
        let a=0, b;
        if (/^[+-]?\d+$/.test(s)) b=Number(s);
        else {
            const m=/^([+-]?)(\d*)n(?:[ \t\n]*([+-])[ \t\n]*(\d+))?$/.exec(s);
            if (!m) throw new DOMException("Invalid child position","SyntaxError");
            a=(m[1]==="-" ? -1 : 1)*Number(m[2] || 1);
            b=m[3] ? Number(m[3]+m[4]) : 0;
        }
        if (!Number.isSafeInteger(a) || !Number.isSafeInteger(b))
            throw new DOMException("Child position out of range","SyntaxError");
        return [a,b];
    }
    function compileSelector(value,depth=0,inHas=false) {
        const source=String(value);
        if (depth>6) throw new DOMException("Selector nesting limit","SyntaxError");
        if (!depth && selectorCache.has(source)) return selectorCache.get(source);
        if (!source || source.length>2048) throw new DOMException("Invalid selector","SyntaxError");
        const groups=[];
        let functional=false;
        let rest=trimSelectorStart(depth ? source :
            source.replace(/\r\n?|\f/g,"\n").replace(/[\0\ud800-\udfff]/gu,"\uFFFD"));
        if (!rest) throw new DOMException("Empty selector","SyntaxError");
        let parts=[], direct=false, sibling="", structural=false;
        while (rest) {
            const tests=[];
            if (rest[0]==="*") { tests.push(["tag","*"]); rest=rest.slice(1); }
            else if (!/^[.#:\[]/.test(rest)) {
                const [name,tail]=selectorName(rest);
                // An escaped asterisk is a literal type name, not a wildcard.
                tests.push([name==="*" ? "literal" : "tag",name.toLowerCase()]); rest=tail;
            }
            while (rest && !/^[ \t\n>,+~]/.test(rest)) {
                let m;
                if (rest[0]==="." || rest[0]==="#") {
                    const [name,tail]=selectorName(rest.slice(1));
                    tests.push([rest[0],name]); rest=tail;
                    continue;
                } else if ((m=/^:(not|is|where|has)\(/i.exec(rest))) {
                    const name=m[1].toLowerCase();
                    const list=selectorList(rest.slice(m[0].length),depth,name,inHas);
                    tests.push(["list",list,name==="not"]);
                    functional=true;
                    rest=rest.slice(m[0].length+list.length);
                    continue;
                }
                else if ((m=/^:nth(-last)?-(child|of-type)\(([^()]*)\)/i.exec(rest))) {
                    tests.push(["nth",!!m[1],m[2].toLowerCase()==="of-type",...progression(m[3])]);
                    structural=true;
                }
                else if ((m=/^:(scope|root|first-child|last-child|checked|enabled|disabled|popover-open|hover)(?![\w-])/i.exec(rest))) tests.push([":",m[1].toLowerCase()]);
                else if ((m=/^\[\s*([\w:-]+)\s*(?:(~=|\|=|\^=|\$=|\*=|=)\s*(?:"([^"]*)"|'([^']*)'|([\w-]+))\s*(?:\s+([is]))?)?\s*\]/i.exec(rest))) {
                    tests.push(["attr",m[1].toLowerCase(),m[2]||"",m[3]??m[4]??m[5]??"",m[6]?.toLowerCase()==="i"]);
                } else throw new DOMException("Unsupported selector","SyntaxError");
                rest=rest.slice(m[0].length);
            }
            if (!tests.length || parts.length>=8) throw new DOMException("Invalid selector","SyntaxError");
            parts.push({tests,direct,sibling});
            rest=trimSelectorStart(rest); direct=false; sibling="";
            if (!rest) break;
            if (rest.startsWith(",")) { groups.push(parts); parts=[]; rest=trimSelectorStart(rest.slice(1)); }
            else if (rest.startsWith(">")) { direct=true; rest=trimSelectorStart(rest.slice(1)); }
            else if (rest[0]==="+" || rest[0]==="~") {
                structural=true;
                sibling=rest[0]; rest=trimSelectorStart(rest.slice(1));
            }
            if (!rest) throw new DOMException("Missing selector","SyntaxError");
        }
        groups.push(parts);
        const plan={groups, functional, structural, id:/^#[\w-]+$/.test(source) ? source.slice(1) : null};
        if (depth) return plan;
        if (selectorCache.size>=128) selectorCache.delete(selectorCache.keys().next().value);
        selectorCache.set(source,plan);
        return plan;
    }
    // HTML tokens are separated by ASCII whitespace. In particular NBSP is
    // part of the class name. Avoid splitting every class on every miss.
    const tokenSpaces=/[\t\n\f\r ]+/;
    function hasToken(value,want) {
        return value===want ? !tokenSpaces.test(want) :
            !!value && value.includes(want) && value.split(tokenSpaces).includes(want);
    }
    function attributeMatches(value,op,want,insensitive) {
        if (value==null) return false;
        if (!op) return true;
        if (insensitive) {
            const lower=s=>s.replace(/[A-Z]/g,c=>c.toLowerCase());
            value=lower(value); want=lower(want);
        }
        if (op==="=") return value===want;
        if (op==="|=") return value===want || value.startsWith(want+"-");
        if (!want) return false;
        if (op==="~=") return !tokenSpaces.test(want) && hasToken(value,want);
        if (op==="^=") return value.startsWith(want);
        if (op==="$=") return value.endsWith(want);
        return value.includes(want);
    }
    // Node positions belong to one query only. Index a parent on first use
    // so a long result list is not rescanned for every row. Ignore text.
    function position(node,work) {
        const positions=work.positions ??= new WeakMap();
        if (!positions.has(node)) {
            const parent=state(node).parent, peers=[], counts=new Map();
            for (const child of parent ? children(parent) : [node]) {
                if (--work.remaining<0) throw new RangeError("Selector work limit");
                if (!element(child)) continue;
                const type=child.localName, ordinal=(counts.get(type) ?? 0)+1;
                counts.set(type,ordinal);
                positions.set(child,{peers,index:peers.length,counts,ordinal});
                peers.push(child);
            }
        }
        return positions.get(node);
    }
    function compoundMatches(n,tests,scope,lists,work) {
        const attrs=state(n).attrs;
        for (const [kind,key,op,value,flag] of tests) {
            if (kind==="tag" && key!=="*" && n.localName!==key) return false;
            if (kind==="literal" && n.localName!==key) return false;
            if (kind==="#" && attrs.id!==key) return false;
            if (kind==="." && !hasToken(attrs.class,key)) return false;
            if (kind==="attr" && !attributeMatches(attrs[key],op,value,flag)) return false;
            if (kind==="list" && lists.get(key)(n)===op) return false;
            if (kind==="nth") {
                const {peers,index,counts,ordinal}=position(n,work);
                let i=op ? ordinal : index+1;
                if (key) i=(op ? counts.get(n.localName) : peers.length)+1-i;
                const diff=i-flag;
                if (value===0 ? diff!==0 : diff%value!==0 || diff/value<0) return false;
            }
            if (kind===":") {
                if (key==="root") {
                    if (!(state(n).parent instanceof Document)) return false;
                    continue;
                }
                if (key==="scope" && n!==scope) return false;
                if (key==="hover") {
                    if (!primordialApply(primordialSetHas,pointerPath,[n])) return false;
                } else if (key==="popover-open") {
                    if (!state(n).popoverOpen) return false;
                } else if (key==="checked") {
                    if (n.localName==="option" ? !(n.selected ?? n.hasAttribute("selected")) :
                            !(isCheckable(n) && n.checked)) return false;
                } else if (key==="enabled" || key==="disabled") {
                    if (disabledState(n)!==(key==="disabled")) return false;
                } else if (key!=="scope") {
                    const kids=n.parentNode?.children || [n];
                    if (n!==(key==="first-child" ? kids[0] : kids.at(-1))) return false;
                }
            }
        }
        return true;
    }
    function relativeTester(group,scope,lists,work) {
        // Follow each relative path from its anchor. Cache the remaining
        // suffix per subtree, never the outer query's result or a DOM node
        // in the shared parse plan. Only the bounded selector steps recurse.
        const memo=group.map(()=>new WeakMap());
        function from(root,i) {
            const seen=memo[i], part=group[i];
            if (seen.has(root)) return seen.get(root);
            if (part.sibling) {
                const {peers,index}=position(root,work);
                let j=index, ok=false;
                for (;j+1<peers.length;j++) {
                    if (--work.remaining<0) throw new RangeError("Relative selector work limit");
                    if (seen.has(peers[j])) { ok=seen.get(peers[j]); break; }
                    const next=peers[j+1];
                    ok=compoundMatches(next,part.tests,scope,lists,work) &&
                        (i+1===group.length || from(next,i+1));
                    if (ok || part.sibling==="+") break;
                }
                for (let k=index;k<=j;k++) seen.set(peers[k],ok);
                return ok;
            }
            const path=[root], offsets=[0];
            while (path.length) {
                const d=path.length-1, n=path[d], kids=children(n);
                if (offsets[d]>=kids.length) {
                    seen.set(n,false);
                    path.pop(); offsets.pop();
                    continue;
                }
                if (--work.remaining<0) throw new RangeError("Relative selector work limit");
                const child=kids[offsets[d]++];
                if (!element(child)) continue;
                if ((!part.direct && seen.get(child)) ||
                    (compoundMatches(child,part.tests,scope,lists,work) &&
                     (i+1===group.length || from(child,i+1)))) {
                    for (const ancestor of path) seen.set(ancestor,true);
                    return true;
                }
                if (!part.direct && !seen.has(child)) {
                    path.push(child); offsets.push(0);
                }
            }
            return false;
        }
        return n=>from(n,0);
    }
    function predicate(tests,scope,lists,work) {
        // Bind a single predicate once. Always read live attributes.
        if (tests.length===1) {
            const [kind,key,op,value,flag]=tests[0];
            if (kind===".") return n=>hasToken(state(n).attrs.class,key);
            if (kind==="tag") return n=>key==="*" || n.localName===key;
            if (kind==="attr") return n=>attributeMatches(state(n).attrs[key],op,value,flag);
        }
        return n=>compoundMatches(n,tests,scope,lists,work);
    }
    function tester(plan,scope,work,single=false) {
        if (scope instanceof Document) scope=scope.documentElement;
        // Only the syntax tree is cached. Rebind :scope and ancestor caches
        // for nested lists on every query, including queries after mutation.
        let lists;
        if (plan.functional || plan.structural) work ??= {remaining:131072};
        if (plan.functional) {
            lists=new Map();
            for (const group of plan.groups) for (const part of group)
                for (const [kind,list] of part.tests)
                    if (kind==="list") lists.set(list,tester(list,scope,work,single && group.length===1));
        }
        const groups=plan.groups.map(group=>{
            // Element.matches has just one anchor until an ancestor or path
            // combinator introduces more. A one-step :has on this anchor will
            // never read a subtree cache. Stop at the first matching child.
            if (plan.relative && (!single || group.length!==1 || group[0].sibling))
                return relativeTester(group,scope,lists,work);
            if (group.length===1) {
                const match=predicate(group[0].tests,scope,lists,work);
                return plan.relative ? n=>descendants(n,match,true,work,group[0].direct)!==null : match;
            }
            // Share ancestor matches within this traversal, then discard them on return.
            const memo=group.map(()=>new WeakMap());
            // For A ~ B only the first matching A matters. Each element
            // before a B is tested at most once, even if no A ever matches.
            const prefixes=group.map(part=>part.sibling==="~" ? new WeakMap() : null);
            function fits(n,i) {
                if (!n) return false;
                if (memo[i].has(n)) return memo[i].get(n);
                let ok=compoundMatches(n,group[i].tests,scope,lists,work);
                if (ok && i && group[i].sibling) {
                    const {peers,index}=position(n,work);
                    if (group[i].sibling==="+") ok=index>0 && fits(peers[index-1],i-1);
                    else {
                        let first=prefixes[i].get(peers) ?? 0;
                        while (first<index) {
                            if (--work.remaining<0) throw new RangeError("Selector work limit");
                            if (fits(peers[first],i-1)) break;
                            first++;
                        }
                        prefixes[i].set(peers,first);
                        ok=first<index;
                    }
                } else if (ok && i) {
                    ok=false;
                    for (let p=n.parentElement;p;p=p.parentElement) {
                        if (fits(p,i-1)) { ok=true; break; }
                        if (group[i].direct) break;
                    }
                }
                memo[i].set(n,ok);
                return ok;
            }
            return n=>fits(n,group.length-1);
        });
        return groups.length===1 ? groups[0] : n=>groups.some(match=>match(n));
    }
    function select(root,selector,first) {
        const plan=compileSelector(selector);
        if (plan.id && root.isConnected && state(root).owner===document) {
            const hit=ids.get(plan.id);
            if (hit!==null) {
                const child=hit && hit!==root && (root===document || root.contains(hit)) ? hit : null;
                return first ? child : child ? [child] : [];
            }
        }
        return descendants(root,tester(plan,root),first);
    }
    function descendants(root,match,first,work,direct=false) {
        // Iterative preorder avoids suspending a generator at every ancestor.
        // Keep only this traversal's path. No document index can go stale.
        const found=[], path=[];
        let kids=children(root), i=0;
        for (;;) {
            if (i>=kids.length) {
                if (!path.length) break;
                i=path.pop(); kids=path.pop();
                continue;
            }
            // Charge every examined child, including text, just as on the
            // memoized path. Alternatives draw from the same query budget.
            if (work && --work.remaining<0) throw new RangeError("Relative selector work limit");
            const node=kids[i++];
            if (!element(node)) continue;
            if (match(node)) {
                if (first) return node;
                found.push(node);
            }
            if (direct) continue;
            const nested=children(node);
            if (nested.length) {
                path.push(kids,i);
                kids=nested; i=0;
            }
        }
        return first ? null : found;
    }
    const dispatching=new WeakMap(), uninitializedEvents=new WeakSet();
    const beginDispatch=bind(WeakMap.prototype.set,dispatching);
    const endDispatch=bind(WeakMap.prototype.delete,dispatching);
    function initializeEvent(event,type,bubbles,cancelable) {
        if (weakGet(dispatching,event)) return false;
        event.type=type;
        event.bubbles=!!bubbles;
        event.cancelable=!!cancelable;
        event.target=null;
        event.defaultPrevented=event.cancelBubble=event.immediate=false;
        uninitializedEvents.delete(event);
        return true;
    }
    class Event {
        constructor(type, options = {}) {
            initializeEvent(this,tokenString(type),options?.bubbles,options?.cancelable);
            this.currentTarget=null;
            this.composed=!!options?.composed;
            primordialDefine(this,"isTrusted",{value:false,enumerable:true});
        }
        initEvent(type, bubbles=false, cancelable=false) {
            if (!arguments.length) throw new TypeError("Event requires a type");
            initializeEvent(this,tokenString(type),bubbles,cancelable);
        }
        get eventPhase() { return weakGet(dispatching,this)?.phase ?? 0; }
        composedPath() {
            const active=weakGet(dispatching,this);
            return active ? [...active.path] : [];
        }
        preventDefault() { if (this.cancelable) this.defaultPrevented = true; }
        stopPropagation() { this.cancelBubble = true; }
        stopImmediatePropagation() { this.cancelBubble = this.immediate = true; }
    }
    for (const [key,value] of Object.entries({NONE:0,CAPTURING_PHASE:1,AT_TARGET:2,BUBBLING_PHASE:3})) {
        primordialDefine(Event,key,{value,enumerable:true});
        primordialDefine(Event.prototype,key,{value,enumerable:true});
    }
    class CustomEvent extends Event {
        #detail;
        constructor(type, options={}) {
            if (!arguments.length) throw new TypeError("CustomEvent requires a type");
            if (options!=null && typeof options!=="object" && typeof options!=="function")
                throw new TypeError("Expected an event options dictionary");
            super(`${type}`,options ?? {});
            // Components may pass the original click event or cyclic page objects.
            // Keep the value in this realm and preserve object identity.
            this.#detail=options?.detail ?? null;
        }
        get detail() { return this.#detail; }
        initCustomEvent(type, bubbles=false, cancelable=false, detail=null) {
            if (!arguments.length) throw new TypeError("CustomEvent requires a type");
            if (initializeEvent(this,tokenString(type),bubbles,cancelable)) this.#detail=detail;
        }
    }
    Object.defineProperty(CustomEvent.prototype,Symbol.toStringTag,{value:"CustomEvent",configurable:true});
    Object.defineProperty(globalThis,"CustomEvent",{value:CustomEvent,writable:true,configurable:true});
    function eventView(value) {
        if (value!=null && value!==globalThis) throw new TypeError("Expected this window");
        return value ?? null;
    }
    class UIEvent extends Event {
        #view;
        #detail;
        constructor(type,options={}) {
            if (!arguments.length) throw new TypeError("UIEvent requires a type");
            if (options!=null && typeof options!=="object" && typeof options!=="function")
                throw new TypeError("Expected an event options dictionary");
            super(type,options);
            this.#view=eventView(options?.view);
            this.#detail=options?.detail|0;
        }
        get view() { return this.#view; }
        get detail() { return this.#detail; }
        initUIEvent(type,bubbles=false,cancelable=false,view=null,detail=0) {
            if (!arguments.length) throw new TypeError("UIEvent requires a type");
            type=tokenString(type);
            view=eventView(view);
            detail=detail|0;
            if (initializeEvent(this,type,bubbles,cancelable)) {
                this.#view=view;
                this.#detail=detail;
            }
        }
    }
    const mouseEvents=new WeakMap();
    function mouseData(options) {
        const relatedTarget=options.relatedTarget ?? null;
        if (relatedTarget!==null && relatedTarget!==globalThis && !(relatedTarget instanceof EventTarget))
            throw new TypeError("Expected an event target");
        return {
            screenX:options.screenX|0, screenY:options.screenY|0,
            clientX:options.clientX|0, clientY:options.clientY|0,
            ctrlKey:!!options.ctrlKey, altKey:!!options.altKey,
            shiftKey:!!options.shiftKey, metaKey:!!options.metaKey,
            button:options.button<<16>>16, buttons:options.buttons&65535, relatedTarget
        };
    }
    class MouseEvent extends UIEvent {
        constructor(type,options={}) {
            if (!arguments.length) throw new TypeError("MouseEvent requires a type");
            super(type,options);
            mouseEvents.set(this,mouseData(options ?? {}));
        }
        get x() { return this.clientX; }
        get y() { return this.clientY; }
        getModifierState(key) {
            if (!arguments.length) throw new TypeError("Expected a modifier");
            switch (tokenString(key)) {
                case "Control": return this.ctrlKey;
                case "Shift": return this.shiftKey;
                case "Alt": return this.altKey;
                case "Meta": return this.metaKey;
                default: return false;
            }
        }
        initMouseEvent(type,bubbles=false,cancelable=false,view=null,detail=0,
                       screenX=0,screenY=0,clientX=0,clientY=0,ctrlKey=false,
                       altKey=false,shiftKey=false,metaKey=false,button=0,relatedTarget=null) {
            if (!arguments.length) throw new TypeError("MouseEvent requires a type");
            const data=mouseData({screenX,screenY,clientX,clientY,ctrlKey,altKey,
                                  shiftKey,metaKey,button,buttons:0,relatedTarget});
            if (weakGet(dispatching,this)) return;
            super.initUIEvent(type,bubbles,cancelable,view,detail);
            mouseEvents.set(this,data);
        }
    }
    for (const key of ["screenX","screenY","clientX","clientY","ctrlKey","altKey",
                       "shiftKey","metaKey","button","buttons","relatedTarget"])
        primordialDefine(MouseEvent.prototype,key,{enumerable:true,configurable:true,
            get() { return weakGet(mouseEvents,this)[key]; }});
    for (const ctor of [UIEvent,MouseEvent]) {
        primordialDefine(ctor.prototype,Symbol.toStringTag,{value:ctor.name,configurable:true});
        primordialDefine(globalThis,ctor.name,{value:ctor,writable:true,configurable:true});
    }
    class ToggleEvent extends Event {
        constructor(type,options={}) {
            super(type,options ?? {});
            this.oldState=String(options?.oldState ?? "");
            this.newState=String(options?.newState ?? "");
            this.source=options?.source ?? null;
        }
    }
    Object.defineProperty(globalThis,"ToggleEvent",{value:ToggleEvent,writable:true,configurable:true});
    function removeListener(group,row) {
        const index=group.indexOf(row);
        if (index<0) return;
        group.splice(index,1);
        row.removed=true;
        if (row.detach) row.detach();
    }
    // A snapshot of possible recipients, not evidence that a handler was
    // present earlier. Resource events do not bubble. Never run on* getters.
    function observesResource(target,type) {
        const prop=primordialDescriptor(target,"on"+type);
        if (prop && typeof primordialDescriptor(prop,"value")?.value==="function") return true;
        for (let n=target; n; n=n===document ? dataGlobal : state(n)?.parent) {
            const table=weakGet(listeners,n), group=table && mapGet(table,type);
            if (!group) continue;
            for (let i=0;i<group.length;i++) {
                const row=group[i];
                if (!row.removed && (n===target || row.capture)) return true;
            }
        }
        return false;
    }
    function deliver(node,type,event,row) {
        const previous=lastLookup, previousHistory=lastIdHistory;
        lastLookup="";
        lastIdHistory=undefined;
        try {
            if (row) {
                const fn=row.fn;
                if (typeof fn==="function") primordialApply(fn,node,[event]);
                else primordialApply(fn.handleEvent,fn,[event]);
            } else {
                const handler=node["on"+type];
                if (typeof handler==="function" && primordialApply(handler,node,[event])===false)
                    event.preventDefault();
            }
        } catch (error) { callbackFailed(eventPhase(type),error,lastLookup,lastIdHistory); }
        finally { lastLookup=previous; lastIdHistory=previousHistory; }
    }
    class EventTarget {
        addEventListener(type, fn, options) {
            const signal=options?.signal;
            const control=signal===undefined ? null : signalState(signal);
            if (control?.aborted) return;
            if (fn == null) return;
            if (typeof fn !== "function" && typeof fn !== "object") throw new TypeError("Expected a listener");
            if (!listeners.has(this)) listeners.set(this,new Map());
            const table = listeners.get(this);
            if (!table.has(type)) table.set(type,[]);
            const group = table.get(type);
            const capture = typeof options === "boolean" ? options : !!options?.capture;
            if (!group.some(row => row.fn === fn && row.capture === capture)) {
                const row={fn, capture, once:!!options?.once, removed:false, detach:null};
                if (control?.aborted) return;
                if (control) row.detach=onAbort(control,()=>removeListener(group,row));
                group.push(row);
            }
        }
        removeEventListener(type, fn, options) {
            const group = listeners.get(this)?.get(type);
            const capture = typeof options === "boolean" ? options : !!options?.capture;
            const i = group?.findIndex(row => row.fn === fn && row.capture === capture) ?? -1;
            if (i >= 0) removeListener(group,group[i]);
        }
        dispatchEvent(event) {
            if (!(event instanceof Event)) throw new TypeError("Expected an Event");
            if (uninitializedEvents.has(event) || weakGet(dispatching,event))
                throw new DOMException("Event not ready for dispatch","InvalidStateError");
            const path = [this];
            for (let p = this.parentNode; p; p = p.parentNode) path.push(p);
            if (path.at(-1) === document) path.push(globalThis);
            event.target = this;
            // The path is fixed before listeners can detach or reparent the target.
            const active={path,phase:0};
            function invoke(n, capture) {
                active.phase=n===path[0] ? 2 : capture ? 1 : 3;
                event.currentTarget = n;
                const type=event.type, group=listeners.get(n)?.get(type) ?? [];
                for (const row of [...group]) {
                    if (row.removed || row.capture !== capture) continue;
                    if (row.once) removeListener(group,row);
                    deliver(n,type,event,row);
                    if (event.immediate) return;
                }
                if (!capture) deliver(n,type,event);
            }
            beginDispatch(event,active);
            try {
                for (const n of path.slice(1).reverse()) { invoke(n,true); if (event.cancelBubble) return !event.defaultPrevented; }
                invoke(this,true);
                if (!event.immediate) invoke(this,false);
                if (event.bubbles && !event.cancelBubble) {
                    for (const n of path.slice(1)) { invoke(n,false); if (event.cancelBubble) break; }
                }
                return !event.defaultPrevented;
            } finally {
                endDispatch(event);
                event.currentTarget=null;
                event.cancelBubble=event.immediate=false;
            }
        }
    }
    const dispatchResource = EventTarget.prototype.dispatchEvent;
    // Transport cancellation is private state, never a public "abort" listener.
    // Synthetic events and stopImmediatePropagation cannot change a fetch.
    const signals=new WeakMap(), signalKey={}, AbortException=DOMException;
    function signalState(signal) {
        const state=signals.get(signal);
        if (!state) throw new TypeError("Expected an AbortSignal");
        return state;
    }
    function onAbort(state,step) {
        state.steps.add(step);
        return ()=>state.steps.delete(step);
    }
    function abortSignal(signal,reason) {
        const root=signalState(signal);
        if (root.aborted) return;
        if (reason===undefined) reason=new AbortException("The operation was aborted","AbortError");
        // All dependent signals must reflect the change before listeners run.
        const affected=[signal,...root.followers];
        for (const item of affected) {
            const state=signalState(item);
            state.aborted=true;
            state.reason=reason;
            for (const source of state.sources) source.followers.delete(item);
            state.sources.clear();
        }
        for (const item of affected) {
            const state=signalState(item);
            for (const step of state.steps) step(reason);
            state.steps.clear();
            EventTarget.prototype.dispatchEvent.call(item,new Event("abort"));
        }
    }
    function dependentSignal(sources) {
        const signal=new AbortSignal(signalKey), state=signalState(signal);
        for (const source of sources) {
            if (source.aborted) {
                state.aborted=true;
                state.reason=source.reason;
                return signal;
            }
        }
        // Flatten chains of requests and composite signals without recursion.
        for (const source of sources) {
            if (source.sources.size) {
                for (const parent of source.sources) state.sources.add(parent);
            } else state.sources.add(source);
        }
        for (const parent of state.sources) parent.followers.add(signal);
        return signal;
    }
    class AbortSignal extends EventTarget {
        constructor(key) {
            super();
            if (key!==signalKey) throw new TypeError("Illegal constructor");
            signals.set(this,{aborted:false,reason:undefined,handler:null,steps:new Set(),
                              sources:new Set(),followers:new Set()});
        }
        get aborted() { return signalState(this).aborted; }
        get reason() { return signalState(this).reason; }
        get onabort() { return signalState(this).handler; }
        set onabort(fn) { signalState(this).handler=typeof fn==="function" ? fn : null; }
        throwIfAborted() {
            const state=signalState(this);
            if (state.aborted) throw state.reason;
        }
        static abort(reason=undefined) {
            const signal=new AbortSignal(signalKey);
            abortSignal(signal,reason);
            return signal;
        }
        static any(iterable) {
            const sources=[];
            for (const signal of iterable) sources.push(signalState(signal));
            return dependentSignal(sources);
        }
    }
    class AbortController {
        #signal=new AbortSignal(signalKey);
        get signal() { return this.#signal; }
        abort(reason=undefined) { abortSignal(this.#signal,reason); }
    }
    for (const type of [AbortController,AbortSignal]) {
        Object.defineProperty(type.prototype,Symbol.toStringTag,{value:type.name,configurable:true});
        Object.defineProperty(globalThis,type.name,{value:type,writable:true,configurable:true});
    }
    function sibling(node,step,elementsOnly=false) {
        const parent=state(node).parent;
        if (!parent) return null;
        const kids=children(parent), index=kids.indexOf(node);
        if (index<0) return null;
        for (let i=index+step; i>=0 && i<kids.length; i+=step) {
            if (!elementsOnly || element(kids[i])) return kids[i];
        }
        return null;
    }
    const walkerKey={}, NodeFilter={};
    for (const [name,value] of Object.entries({
        FILTER_ACCEPT:1,FILTER_REJECT:2,FILTER_SKIP:3,SHOW_ALL:0xffffffff,
        SHOW_ELEMENT:1,SHOW_ATTRIBUTE:2,SHOW_TEXT:4,SHOW_CDATA_SECTION:8,
        SHOW_ENTITY_REFERENCE:16,SHOW_ENTITY:32,SHOW_PROCESSING_INSTRUCTION:64,
        SHOW_COMMENT:128,SHOW_DOCUMENT:256,SHOW_DOCUMENT_TYPE:512,
        SHOW_DOCUMENT_FRAGMENT:1024,SHOW_NOTATION:2048
    })) primordialDefine(NodeFilter,name,{value,enumerable:true});
    const {FILTER_ACCEPT,FILTER_REJECT,FILTER_SKIP}=NodeFilter;
    function edgeChild(node,step) {
        const kids=children(node);
        return kids[step>0 ? 0 : kids.length-1] ?? null;
    }
    class TreeWalker {
        #root;
        #current;
        #mask;
        #filter;
        #active=false;
        constructor(key,root,mask,filter) {
            if (key!==walkerKey || !state(root)) throw new TypeError("Expected a root node");
            this.#root=this.#current=root;
            this.#mask=mask>>>0;
            if (filter!==null && typeof filter!=="function" && typeof filter!=="object")
                throw new TypeError("Expected a node filter");
            this.#filter=filter;
        }
        get root() { return this.#root; }
        get whatToShow() { return this.#mask; }
        get filter() { return this.#filter; }
        get currentNode() { return this.#current; }
        set currentNode(node) {
            if (!state(node)) throw new TypeError("Expected a node");
            this.#current=node;
        }
        #test(node) {
            if (this.#active) throw new DOMException("Filter already active","InvalidStateError");
            if (!(this.#mask & 1<<(state(node).type-1))) return FILTER_SKIP;
            const filter=this.#filter;
            if (!filter) return FILTER_ACCEPT;
            this.#active=true;
            try {
                return (typeof filter==="function" ? filter(node) : filter.acceptNode(node)) & 65535;
            } finally { this.#active=false; }
        }
        parentNode() {
            let node=this.#current;
            while (node!==this.#root && (node=state(node).parent))
                if (this.#test(node)===FILTER_ACCEPT) return this.#current=node;
            return null;
        }
        #child(step) {
            let node=edgeChild(this.#current,step);
            while (node) {
                const result=this.#test(node);
                if (result===FILTER_ACCEPT) return this.#current=node;
                const child=result===FILTER_SKIP && edgeChild(node,step);
                if (child) { node=child; continue; }
                let next;
                while (!(next=sibling(node,step))) {
                    node=state(node).parent;
                    if (!node || node===this.#root || node===this.#current) return null;
                }
                node=next;
            }
            return null;
        }
        firstChild() { return this.#child(1); }
        lastChild() { return this.#child(-1); }
        #sibling(step) {
            let node=this.#current;
            while (node!==this.#root) {
                let next=sibling(node,step);
                while (next) {
                    node=next;
                    const result=this.#test(node);
                    if (result===FILTER_ACCEPT) return this.#current=node;
                    next=(result!==FILTER_REJECT && edgeChild(node,step)) || sibling(node,step);
                }
                node=state(node).parent;
                if (!node || node===this.#root || this.#test(node)===FILTER_ACCEPT) return null;
            }
            return null;
        }
        nextSibling() { return this.#sibling(1); }
        previousSibling() { return this.#sibling(-1); }
        nextNode() {
            let node=this.#current, result=FILTER_ACCEPT;
            while (node) {
                let next=result!==FILTER_REJECT && edgeChild(node,1);
                while (!next) {
                    if (!node || node===this.#root) return null;
                    next=sibling(node,1);
                    if (!next) node=state(node).parent;
                }
                node=next;
                result=this.#test(node);
                if (result===FILTER_ACCEPT) return this.#current=node;
            }
            return null;
        }
        previousNode() {
            let node=this.#current;
            while (node!==this.#root) {
                let previous;
                while ((previous=sibling(node,-1))) {
                    node=previous;
                    let result=this.#test(node), child;
                    while (result!==FILTER_REJECT && (child=edgeChild(node,-1))) {
                        node=child;
                        result=this.#test(node);
                    }
                    if (result===FILTER_ACCEPT) return this.#current=node;
                }
                if (node===this.#root || !(node=state(node).parent)) return null;
                if (this.#test(node)===FILTER_ACCEPT) return this.#current=node;
            }
            return null;
        }
    }
    primordialDefine(TreeWalker.prototype,Symbol.toStringTag,{value:"TreeWalker",configurable:true});
    primordialDefine(globalThis,"TreeWalker",{value:TreeWalker,writable:true,configurable:true});
    primordialDefine(globalThis,"NodeFilter",{value:NodeFilter,writable:true,configurable:true});
    // Per-document registrations. Nothing is serialized or sent to the host.
    const observers=new WeakMap(), pendingObservers=new Set(), recordKey={};
    let observing=false, scheduled=false, rounds=0, queuedRecords=0;
    function observerOptions(o) {
        const attrs=o?.attributes, chars=o?.characterData, filter=o?.attributeFilter;
        const old=o?.attributeOldValue, previous=o?.characterDataOldValue;
        const attributes=attrs===undefined ? filter!==undefined || old!==undefined : !!attrs;
        const characterData=chars===undefined ? previous!==undefined : !!chars;
        const childList=!!o?.childList;
        if (!(attributes || characterData || childList) || (!attributes && (old || filter!==undefined)) ||
                (!characterData && previous)) throw new TypeError("Invalid observer options");
        let names;
        if (filter!==undefined) {
            if (filter===null || !["object","function"].includes(typeof filter))
                throw new TypeError("Expected a sequence of attribute names");
            names=new Set();
            for (const name of filter) names.add(`${name}`);
        }
        return {attributes,characterData,childList,subtree:!!o.subtree,names,
                attributeOldValue:!!old,characterDataOldValue:!!previous};
    }
    function drain(data) {
        const rows=data.records;
        queuedRecords-=rows.length;
        data.records=[];
        return rows;
    }
    class MutationObserver {
        constructor(callback) {
            if (typeof callback!=="function") throw new TypeError("Expected a callback");
            observers.set(this,{callback,targets:new Set(),records:[]});
        }
        observe(node,options) {
            const s=state(node), {targets}=observers.get(this);
            if (!s) throw new TypeError("Expected a Node");
            const settings=observerOptions(options);
            const registrations=s.observers ??= new Map();
            if (!targets.has(node) && (targets.size>=512 || registrations.size>=128))
                throw new DOMException("Observer registration limit reached","QuotaExceededError");
            targets.add(node);
            registrations.set(this,settings);
            observing=true;
        }
        takeRecords() { return drain(observers.get(this)); }
        disconnect() {
            const data=observers.get(this);
            for (const node of data.targets) state(node).observers.delete(this);
            data.targets.clear();
            drain(data);
            pendingObservers.delete(this);
        }
    }
    function nodeList(items) {
        Object.defineProperty(items,"item",{value:index=>items[index>>>0] ?? null});
        return Object.freeze(items);
    }
    class MutationRecord {
        constructor(key,fields) {
            if (key!==recordKey) throw new TypeError("Illegal constructor");
            Object.assign(this,fields);
            Object.freeze(this);
        }
    }
    // No polling or host calls. Read every observed block from the same
    // layout before running any author callback for this rendering step.
    const resizeData=new WeakMap(), activeResizes=new Set(), sizeKey={};
    let resizeTargets=0;
    class ResizeObserverSize {
        constructor(key,inlineSize,blockSize) {
            if (key!==sizeKey) throw new TypeError("Illegal constructor");
            this.inlineSize=inlineSize;
            this.blockSize=blockSize;
            Object.freeze(this);
        }
    }
    function sizes(w,h) {
        return Object.freeze([new ResizeObserverSize(sizeKey,w,h)]);
    }
    class ResizeObserverEntry {
        constructor(key,target,box,w,h) {
            if (key!==sizeKey) throw new TypeError("Illegal constructor");
            this.target=target;
            this.contentRect=Object.freeze(new geometry.DOMRect(box?.padding[3] ?? 0,box?.padding[0] ?? 0,w,h));
            this.contentBoxSize=sizes(w,h);
            this.borderBoxSize=sizes(box?.w ?? 0,box?.h ?? 0);
            // The script viewport currently exposes one device unit per CSS pixel.
            this.devicePixelContentBoxSize=sizes(Math.round(w),Math.round(h));
            Object.freeze(this);
        }
    }
    function resizeRegistrations(receiver) {
        const data=resizeData.get(receiver);
        if (!data) throw new TypeError("Expected a ResizeObserver");
        return data.targets;
    }
    class ResizeObserver {
        constructor(callback) {
            if (typeof callback!=="function") throw new TypeError("Expected a callback");
            resizeData.set(this,{callback,targets:new Map()});
        }
        observe(node,options) {
            const targets=resizeRegistrations(this);
            if (state(node)?.type!==1) throw new TypeError("Expected an Element");
            const value=options?.box;
            const mode=value===undefined ? "content-box" : `${value}`;
            if (mode!=="content-box" && mode!=="border-box" && mode!=="device-pixel-content-box")
                throw new TypeError("Invalid observed box");
            if (!targets.has(node)) {
                if (resizeTargets>=512 || (!targets.size && activeResizes.size>=128))
                    throw new DOMException("Observer registration limit reached","QuotaExceededError");
                resizeTargets++;
            }
            targets.set(node,{mode,w:-1,h:-1});
            activeResizes.add(this);
        }
        unobserve(node) {
            const targets=resizeRegistrations(this);
            if (state(node)?.type!==1) throw new TypeError("Expected an Element");
            if (targets.delete(node)) resizeTargets--;
            if (!targets.size) activeResizes.delete(this);
        }
        disconnect() {
            const targets=resizeRegistrations(this);
            resizeTargets-=targets.size;
            targets.clear();
            activeResizes.delete(this);
        }
    }
    function deliverResizes() {
        if (!activeResizes.size) return false;
        const batches=[];
        for (const observer of activeResizes) {
            const {callback,targets}=resizeData.get(observer), rows=[];
            for (const [node,record] of targets) {
                const measured=geometry.box(node);
                const box=measured?.line ? undefined : measured;
                const cw=box?.innerW ?? 0, ch=box?.innerH ?? 0;
                const border=record.mode==="border-box", device=record.mode==="device-pixel-content-box";
                const w=border ? box?.w ?? 0 : device ? Math.round(cw) : cw;
                const h=border ? box?.h ?? 0 : device ? Math.round(ch) : ch;
                if (record.w===w && record.h===h) continue;
                record.w=w;
                record.h=h;
                rows.push(new ResizeObserverEntry(sizeKey,node,box,cw,ch));
            }
            if (rows.length) batches.push([observer,callback,rows]);
        }
        for (const [observer,callback,rows] of batches) {
            try { invoke(callback,observer,[rows,observer]); }
            catch (error) { callbackFailed("resize",error); }
        }
        return batches.length>0;
    }
    for (const ctor of [MutationObserver,MutationRecord,ResizeObserver,ResizeObserverEntry,ResizeObserverSize]) {
        Object.defineProperty(ctor.prototype,Symbol.toStringTag,{value:ctor.name,configurable:true});
        Object.defineProperty(globalThis,ctor.name,{value:ctor,configurable:true,writable:true});
    }
    async function deliverMutations() {
        scheduled=true;
        await 0; // A single QuickJS microtask for all observers in this batch.
        scheduled=false;
        const current=[...pendingObservers];
        pendingObservers.clear();
        // Stop feedback loops well before exhausting the realm's job budget.
        if (++rounds>128) {
            for (const observer of current) drain(observers.get(observer));
            callbackFailed("mutation-limit");
        } else for (const observer of current) {
            const data=observers.get(observer), rows=drain(data);
            if (rows.length) {
                try { invoke(data.callback,observer,[rows,observer]); }
                catch (error) { callbackFailed("mutation",error); }
            }
        }
        if (!scheduled) rounds=0;
    }
    function mutation(target,type,attributeName=null,oldValue=null,change=null) {
        if (!observing) return;
        let interested;
        for (let n=target; n; n=state(n).parent) {
            const registrations=state(n).observers;
            if (!registrations) continue;
            for (const [observer,o] of registrations) {
                if (!o[type] || (n!==target && !o.subtree) ||
                    (attributeName!==null && o.names && !o.names.has(attributeName))) continue;
                interested ??= new Map();
                const keep=type==="attributes" ? o.attributeOldValue : o.characterDataOldValue;
                if (keep || !interested.has(observer)) interested.set(observer,keep ? oldValue : null);
            }
        }
        if (!interested) return;
        const addedNodes=nodeList(change?.added ?? []), removedNodes=nodeList(change?.removed ?? []);
        for (const [observer,value] of interested) {
            if (queuedRecords>=4096) { callbackFailed("queue-limit"); break; }
            observers.get(observer).records.push(new MutationRecord(recordKey,{
                target,type,attributeName,attributeNamespace:null,oldValue:value,addedNodes,removedNodes,
                previousSibling:change?.previous ?? null,nextSibling:change?.next ?? null
            }));
            queuedRecords++;
            pendingObservers.add(observer);
            if (!scheduled) deliverMutations();
        }
    }
    // Compound operations expose one static list, including fragment removal.
    function childBatch(target,previous,next,apply) {
        const s=state(target);
        if (!observing || s.batch) return apply();
        const group=s.batch={previous,next,added:[],removed:[]};
        try { return apply(); }
        finally {
            s.batch=null;
            if (group.added.length || group.removed.length) mutation(target,"childList",null,null,group);
        }
    }
    function childChange(target,node,key,index) {
        const s=state(target);
        if (s.batch) { s.batch[key].push(node); return; }
        mutation(target,"childList",null,null,{[key]:[node],previous:s.kids[index-1],
            next:s.kids[index+(key==="added" ? 1 : 0)]});
    }
    class Node extends EventTarget {
        constructor(type) { super(); nodes.set(this,{type,kids:[],parent:null,connected:type === 9,
            owner:type===9 ? this : document,serial:nextNodeSerial++}); }
        cloneNode(deep=false) {
            const s=state(this);
            if (s.type===9) throw new Error("NotSupportedError");
            const copy=s.type===10 ? new DocumentType(docToken) : s.type===3 ? new TextNode(s.data) :
                s.type===8 ? new Comment(s.data) :
                s.type===7 ? new ProcessingInstruction(textToken,s.target,s.data) :
                s.type===11 ? new DocumentFragment() : makeElement(this.localName,undefined,false,s.namespace);
            state(copy).owner=s.owner;
            if (s.type===1) {
                if (s.namespace) state(copy).namespace=s.namespace;
                for (const [k,v] of Object.entries(s.attrs)) writeAttribute(copy,k,v);
                if (s.value!==undefined) state(copy).value=s.value;
                if (this instanceof HTMLInputElement)
                    Object.assign(state(copy),{checked:s.checked,dirtyChecked:s.dirtyChecked,indeterminate:s.indeterminate});
                if (deep && s.content) for (const child of children(s.content))
                    copy.content.appendChild(child.cloneNode(true));
            }
            if (deep) for (const child of s.kids) copy.appendChild(child.cloneNode(true));
            return copy;
        }
        get isConnected() { return state(this).connected; }
        contains(other) {
            for (let n=other; n instanceof Node; n=n.parentNode) if (n===this) return true;
            return false;
        }
        compareDocumentPosition(other) {
            if (!state(this) || !state(other)) throw new TypeError("Expected a Node");
            if (this===other) return 0;

            // Walk private parent links. Public parentNode, childNodes and
            // Array prototype methods can all be replaced by page code and
            // must not decide document order.
            const left=wireArray(), right=wireArray();
            for (let node=this; node; node=state(node).parent) left[left.length]=node;
            for (let node=other; node; node=state(node).parent) right[right.length]=node;
            const leftRoot=left[left.length-1], rightRoot=right[right.length-1];
            if (leftRoot!==rightRoot) {
                const direction=state(leftRoot).serial<state(rightRoot).serial
                    ? Node.DOCUMENT_POSITION_FOLLOWING : Node.DOCUMENT_POSITION_PRECEDING;
                return Node.DOCUMENT_POSITION_DISCONNECTED |
                    Node.DOCUMENT_POSITION_IMPLEMENTATION_SPECIFIC | direction;
            }

            let a=left.length-1, b=right.length-1;
            while (a>=0 && b>=0 && left[a]===right[b]) { a--; b--; }
            if (a<0)
                return Node.DOCUMENT_POSITION_FOLLOWING | Node.DOCUMENT_POSITION_CONTAINED_BY;
            if (b<0)
                return Node.DOCUMENT_POSITION_PRECEDING | Node.DOCUMENT_POSITION_CONTAINS;

            const siblings=children(left[a+1]);
            let leftIndex=-1, rightIndex=-1;
            for (let i=0;i<siblings.length && (leftIndex<0 || rightIndex<0);i++) {
                if (siblings[i]===left[a]) leftIndex=i;
                if (siblings[i]===right[b]) rightIndex=i;
            }
            // Both divergent nodes have the same private parent, so the
            // indices must exist. Fail closed if internal state is damaged.
            if (leftIndex<0 || rightIndex<0) throw new TypeError("Invalid DOM tree");
            return leftIndex<rightIndex ? Node.DOCUMENT_POSITION_FOLLOWING
                : Node.DOCUMENT_POSITION_PRECEDING;
        }
        get previousSibling() { return sibling(this,-1); }
        get nextSibling() { return sibling(this,1); }
        get nodeType() { return state(this).type; }
        get parentNode() { return state(this).parent; }
        get parentElement() { return element(this.parentNode) ? this.parentNode : null; }
        get childNodes() { return children(this).slice(); }
        get firstChild() { return children(this)[0] ?? null; }
        get lastChild() { return children(this).at(-1) ?? null; }
        get ownerDocument() { return this.nodeType===9 ? null : state(this).owner; }
        get textContent() {
            return children(this).map(x=>state(x).type===7 || state(x).type===8 ? "" : x.textContent).join("");
        }
        set textContent(value) {
            if (lockedSinks && state(this).tag==="script") rejectString();
            this.replaceChildren(...(value == null || value === "" ? [] : [String(value)]));
        }
        appendChild(node) { return this.insertBefore(node,null); }
        insertBefore(node, ref) {
            if (!(node instanceof Node) || node.nodeType === 9 || node===this ||
                    this instanceof CharacterData || this.nodeType === 10 ||
                    (node.nodeType===10 && (this.nodeType!==9 || this===document || this.doctype ||
                                            (this.documentElement && ref!==this.documentElement))))
                throw new Error("HierarchyRequestError");
            // A leaf cannot be an ancestor. For a subtree, use the actual
            // parent chain even when a page overrides contains().
            if (children(node).length) {
                for (let p=this; p; p=state(p).parent)
                    if (p===node) throw new Error("HierarchyRequestError");
            }
            if (ref != null && ref.parentNode !== this) throw new Error("NotFoundError");
            if (node === ref) return node;
            if (node.nodeType === 11) {
                const previous=ref==null ? this.lastChild : ref.previousSibling;
                childBatch(this,previous,ref,()=>childBatch(node,null,null,()=>{
                    for (const child of node.childNodes) this.insertBefore(child,ref);
                }));
                return node;
            }
            node.remove();
            const kids = children(this);
            const index=ref==null ? kids.length : kids.indexOf(ref);
            if (ref == null) kids.push(node); else kids.splice(index,0,node);
            state(node).parent = this;
            if (observing) childChange(this,node,"added",index);
            controlsRevision++; collectionRevision++; geometry.invalidate(this);
            const parent=state(this);
            if (parent.connected || parent.owner!==state(node).owner) connect(node,parent.connected,parent.owner);
            if (!initializing && hasRadios && element(node)) {
                if (state(node).checked) selectRadio(node);
                for (const child of walk(node)) if (state(child).checked) selectRadio(child);
            }
            return node;
        }
        replaceChild(node, old) {
            if (old.parentNode !== this) throw new Error("NotFoundError");
            if (node !== old) childBatch(this,old.previousSibling,old.nextSibling,()=>{
                this.insertBefore(node,old); this.removeChild(old);
            });
            return old;
        }
        append(...items) {
            const apply=()=>{ for (const x of items) this.appendChild(x instanceof Node ? x : new TextNode(String(x))); };
            if (observing && items.length>1) childBatch(this,this.lastChild,null,apply);
            else apply();
        }
        removeChild(node) {
            const i = children(this).indexOf(node);
            if (i < 0) throw new Error("NotFoundError");
            children(this).splice(i,1); state(node).parent = null;
            if (observing) childChange(this,node,"removed",i);
            controlsRevision++; collectionRevision++; geometry.invalidate(this);
            if (state(node).connected) connect(node,false,state(node).owner);
            return node;
        }
        remove() { if (this.parentNode) this.parentNode.removeChild(this); }
        replaceChildren(...items) {
            childBatch(this,null,null,()=>{ for (const c of this.childNodes) c.remove(); this.append(...items); });
        }
        querySelectorAll(selector) { return select(this,selector,false); }
        querySelector(selector) { return observeLookup("selector",select(this,selector,true)); }
        getElementsByTagName(tag) {
            const name=String(tag).replace(/[A-Z]/g,c=>c.toLowerCase());
            return liveDescendants(this,n=>name==="*" || n.localName===name);
        }
        getElementsByClassName(names) {
            const tokens=String(names).split(tokenSpaces).filter(Boolean);
            return liveDescendants(this,n=>{
                const value=state(n).attrs.class;
                return tokens.length>0 && tokens.every(name=>hasToken(value,name));
            });
        }
    }
    for (const [name,value] of Object.entries({
        ELEMENT_NODE:1, ATTRIBUTE_NODE:2, TEXT_NODE:3, CDATA_SECTION_NODE:4,
        ENTITY_REFERENCE_NODE:5, ENTITY_NODE:6, PROCESSING_INSTRUCTION_NODE:7,
        COMMENT_NODE:8, DOCUMENT_NODE:9, DOCUMENT_TYPE_NODE:10, DOCUMENT_FRAGMENT_NODE:11, NOTATION_NODE:12,
        DOCUMENT_POSITION_DISCONNECTED:1,
        DOCUMENT_POSITION_PRECEDING:2,
        DOCUMENT_POSITION_FOLLOWING:4,
        DOCUMENT_POSITION_CONTAINS:8,
        DOCUMENT_POSITION_CONTAINED_BY:16,
        DOCUMENT_POSITION_IMPLEMENTATION_SPECIFIC:32
    })) {
        primordialDefine(Node,name,{value,enumerable:true});
        primordialDefine(Node.prototype,name,{value,enumerable:true});
    }
    const textToken=Symbol();
    function textAt(node,offset) {
        const data=state(node)?.data;
        if (typeof data!=="string") throw new TypeError("Expected character data");
        if (offset>data.length) throw new DOMException("Offset exceeds text length","IndexSizeError");
        return data;
    }
    function replaceText(node,offset,count,value) {
        const old=textAt(node,offset);
        state(node).data=old.slice(0,offset)+value+old.slice(offset+count);
        geometry.invalidate(node);
        mutation(node,"characterData",null,old);
    }
    class CharacterData extends Node {
        constructor(token,value,type=3) {
            if (token!==textToken) throw new TypeError("Illegal constructor");
            super(type);
            state(this).data=value;
        }
        get data() { return state(this).data; }
        set data(value) { replaceText(this,0,Infinity,tokenString(value ?? "")); }
        get length() { return state(this).data.length; }
        get nodeValue() { return this.data; }
        set nodeValue(value) { this.data=value; }
        get textContent() { return this.data; }
        set textContent(value) { this.data=value; }
        substringData(offset,count) {
            if (arguments.length<2) throw new TypeError("Expected offset and count");
            offset>>>=0; count>>>=0;
            return textAt(this,offset).slice(offset,offset+count);
        }
        appendData(value) {
            if (!arguments.length) throw new TypeError("Expected data");
            const text=tokenString(value);
            replaceText(this,state(this).data.length,0,text);
        }
        insertData(offset,value) {
            if (arguments.length<2) throw new TypeError("Expected offset and data");
            replaceText(this,offset>>>0,0,tokenString(value));
        }
        deleteData(offset,count) {
            if (arguments.length<2) throw new TypeError("Expected offset and count");
            replaceText(this,offset>>>0,count>>>0,"");
        }
        replaceData(offset,count,value) {
            if (arguments.length<3) throw new TypeError("Expected offset, count and data");
            replaceText(this,offset>>>0,count>>>0,tokenString(value));
        }
    }
    const TextNode=class Text extends CharacterData {
        constructor(value="") { super(textToken,tokenString(value)); }
        get nodeName() { return "#text"; }
        splitText(offset) {
            if (!arguments.length) throw new TypeError("Expected offset");
            offset>>>=0;
            const data=textAt(this,offset), tail=new TextNode(data.slice(offset)), s=state(this);
            state(tail).owner=s.owner;
            if (s.parent) s.parent.insertBefore(tail,sibling(this,1));
            replaceText(this,offset,Infinity,"");
            return tail;
        }
    };
    class Comment extends CharacterData {
        constructor(value="") { super(textToken,tokenString(value),8); }
        get nodeName() { return "#comment"; }
    }
    class ProcessingInstruction extends CharacterData {
        constructor(token,target,data) {
            super(token,data,7);
            state(this).target=target;
        }
        get nodeName() { return state(this).target; }
        get target() { return state(this).target; }
    }
    class CDATASection extends TextNode {
        constructor() { throw new TypeError("Illegal constructor"); }
    }
    const xmlNameStart=/^[:A-Z_a-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u02ff\u0370-\u037d\u037f-\u1fff\u200c-\u200d\u2070-\u218f\u2c00-\u2fef\u3001-\ud7ff\uf900-\ufdcf\ufdf0-\ufffd\u{10000}-\u{effff}]$/u;
    function validXMLName(name) {
        let first=true;
        for (const c of name) {
            if (!xmlNameStart.test(c) && (first || !/[.0-9\u00b7\u0300-\u036f\u203f-\u2040-]/.test(c))) return false;
            first=false;
        }
        return !first;
    }
    function cssStyle(node) {
        const read = () => Object.fromEntries((node.getAttribute("style") || "").split(";").flatMap(d=>{
            const i=d.indexOf(":"); return i<1 ? [] : [[d.slice(0,i).trim(),d.slice(i+1).trim()]];
        }));
        const key = name => String(name).replace(/[A-Z]/g,c=>"-"+c.toLowerCase());
        const set = (k,v) => {const props=read(); if (v === "") delete props[k]; else props[k]=v;
            node.setAttribute("style",Object.entries(props).map(([a,b])=>a+": "+b).join("; "));};
        return new Proxy({},{
            get(_,p) { if (p==="setProperty") return set;
                if (p==="getPropertyValue") return k=>read()[k] || "";
                if (p==="removeProperty") return k=>{const old=read()[k] || ""; set(k,""); return old;};
                if (p==="cssText") return node.getAttribute("style") || ""; return read()[key(p)] || ""; },
            set(_,p,v) { if(p==="cssText") node.setAttribute("style",v); else set(key(p),String(v)); return true; }
        });
    }
    // HTML folds ASCII capitals only. Other letters in data-* names are significant.
    const attributeName = key => String(key).replace(/[A-Z]/g,c=>c.toLowerCase());
    const invalidAttributeChars = /[\x00\t\n\f\r />=]/;
    function dataMap(node) {
        const attrs = state(node).attrs;
        const name = key => "data-" + key.replace(/[A-Z]/g,c=>"-"+c.toLowerCase());
        const read = key => /-[a-z]/.test(key) ? undefined : attrs[name(key)];
        function write(key,value) {
            if (/-[a-z]/.test(key)) throw new DOMException("Use camelCase for dataset keys","SyntaxError");
            if (invalidAttributeChars.test(key)) throw new DOMException("Invalid attribute name","InvalidCharacterError");
            node.setAttribute(name(key),value);
            return true;
        }
        // A live view of this element's attributes, including keys such as __proto__.
        // Keep both the backing store and the proxy target free of inherited keys.
        return new Proxy(Object.create(null),{
            get(target,key) { return typeof key==="symbol" ? target[key] : read(key); },
            has(target,key) { return typeof key==="symbol" ? key in target : read(key)!==undefined; },
            set(target,key,value) {
                return typeof key==="symbol" ? Reflect.set(target,key,value) : write(key,value);
            },
            deleteProperty(target,key) {
                if (typeof key==="symbol") return Reflect.deleteProperty(target,key);
                if (read(key)!==undefined) node.removeAttribute(name(key));
                return true;
            },
            ownKeys(target) {
                const keys = Object.keys(attrs).filter(k=>k.startsWith("data-") && !/[A-Z]/.test(k))
                    .map(k=>k.slice(5).replace(/-([a-z])/g,(_,c)=>c.toUpperCase()));
                return keys.concat(Object.getOwnPropertySymbols(target));
            },
            getOwnPropertyDescriptor(target,key) {
                if (typeof key==="symbol") return Reflect.getOwnPropertyDescriptor(target,key);
                const value = read(key);
                if (value!==undefined) return {value,writable:true,enumerable:true,configurable:true};
            },
            defineProperty(target,key,descriptor) {
                if (typeof key==="symbol") return Reflect.defineProperty(target,key,descriptor);
                return descriptor.configurable!==false && "value" in descriptor && write(key,descriptor.value);
            },
            setPrototypeOf(_,proto) { return proto===null; },
            preventExtensions() { return false; }
        });
    }
    // A small formatting vocabulary for result titles and snippets. Only
    // structural elements can have quoted id, class and aria-hidden attributes.
    function fragmentContainer(name) {
        return name==="div" || name==="section" || name==="span" || name==="ol" || name==="ul" || name==="li";
    }
    function fragmentFormatting(name) {
        return name==="b" || name==="strong" || name==="em" || name==="i" || name==="mark" || name==="br";
    }
    function rawText(name) {
        return ["style","script","xmp","iframe","noembed","noframes","plaintext"].includes(name);
    }
    const entities={amp:"&",lt:"<",gt:">",quot:'"',apos:"'",nbsp:"\u00a0",hellip:"…",
        ndash:"–",mdash:"—",aring:"å",Aring:"Å",auml:"ä",Auml:"Ä",ouml:"ö",Ouml:"Ö"};
    function decodeText(text) {
        return text.replace(/&(#(?:[xX][\da-fA-F]+|\d+)|[a-zA-Z]+);/g,(raw,name)=>{
            if (name[0]!=="#") return Object.hasOwn(entities,name) ? entities[name] : raw;
            const n=Number(name.slice(1).replace(/^[xX]/,"0x"));
            return n>0 && n<=0x10ffff && !(n>=0xd800 && n<=0xdfff) ? String.fromCodePoint(n) : "\ufffd";
        });
    }
    // A separate document may also describe the structure of a results page.
    // Never enable these extra tags or link attributes on innerHTML sinks.
    const parsedContainers=new Set(["html","head","title","body","main","nav","header","footer",
        "article","aside","p","h1","h2","h3","h4","h5","h6","a","small","time"]);
    function textFragment(source, markup, inert=false, context="", parsing=false) {
        if (source.length>65536) throw new RangeError("Fragment too large");
        if (markup && source) {
            if (rawText(context)) return new TextNode(source);
            if (context==="title" || context==="textarea") return new TextNode(decodeText(source));
        }
        const root=new DocumentFragment();
        let parent=root, count=0, depth=0, pos=0;
        function add(node) {
            if (++count>512) throw new RangeError("Too many fragment nodes");
            parent.appendChild(node);
        }
        // On unsupported markup keep the entire original as a single text node.
        // No partial parse is visible to the document, even on a budget error.
        const literal=()=>new TextNode(decodeText(source));
        // Most snippets only contain formatting. Finish plain tags in the
        // same scan and allocate attribute storage only if a name follows.
        const tag=/<(\/?)([a-zA-Z][a-zA-Z0-9]*)(?:[\t\n\f\r ]*(\/?)>)?/y;
        const attribute=/[\t\n\f\r ]+(id|class|aria-hidden|href|lang)[\t\n\f\r ]*=[\t\n\f\r ]*(?:"([^"<\0]*)"|'([^'<\0]*)')/iy;
        const end=/[\t\n\f\r ]*(\/?)>/y;
        while (pos<source.length) {
            let at=source.indexOf(markup ? "<" : "\n",pos);
            if (at<0) at=source.length;
            if (at>pos) {
                const text=source.slice(pos,at);
                add(new TextNode(markup ? decodeText(text) : text));
            }
            if (at===source.length) break;
            if (!markup) {
                add(new Element("br"));
                pos=at+1;
                continue;
            }
            tag.lastIndex=at;
            const match=tag.exec(source);
            if (!match) return literal();
            pos=tag.lastIndex;
            const name=match[2].toLowerCase();
            const container=fragmentContainer(name) || (parsing && parsedContainers.has(name));
            if (!container && !fragmentFormatting(name) && !(inert && name==="form")) return literal();
            let attrs;
            if (match[3]===undefined) {
                if (!container || match[1]) return literal();
                attrs=[];
                for (;;) {
                    attribute.lastIndex=pos;
                    const pair=attribute.exec(source);
                    if (!pair) break;
                    const key=pair[1].toLowerCase();
                    if ((key==="href" && (!parsing || name!=="a")) || (key==="lang" && !parsing) ||
                            attrs.some(pair=>pair[0]===key)) return literal();
                    attrs.push([key,decodeText(pair[2] ?? pair[3])]);
                    pos=attribute.lastIndex;
                }
                end.lastIndex=pos;
                const close=end.exec(source);
                if (!close || close[1]) return literal();
                pos=end.lastIndex;
            } else if (match[3] && name!=="br") return literal();
            if (match[1]) {
                if (parent.localName!==name) return literal();
                parent=parent.parentNode;
                depth--;
            } else if (name==="br") {
                add(new Element("br"));
            } else {
                if (name==="form" && parent.closest?.("form")) return literal();
                if (name==="a" && parent.closest?.("a")) return literal();
                if (++depth>16) throw new RangeError("Fragment nested too deeply");
                const child=makeElement(name);
                if (attrs) for (const [k,v] of attrs) writeAttribute(child,k,v);
                add(child);
                parent=child;
                if (name==="title") {
                    const close=/<\/title[\t\n\f\r ]*>/ig;
                    close.lastIndex=pos;
                    const match=close.exec(source);
                    if (!match) return literal();
                    if (match.index>pos) add(new TextNode(decodeText(source.slice(pos,match.index))));
                    pos=close.lastIndex;
                    parent=child.parentNode;
                    depth--;
                }
            }
        }
        return parent===root ? root : literal();
    }
    function fragmentEscape(value) {
        return value.replace(/&/g,"&amp;").replace(/</g,"&lt;")
            .replace(/>/g,"&gt;").replace(/\u00a0/g,"&nbsp;");
    }
    function fragmentText(node, markup) {
        return children(node).map(child=>{
            if (state(child).type===8) return markup ? "<!--"+child.data+"-->" : "";
            if (state(child).type===7) return markup ? "<?"+child.target+" "+child.data+">" : "";
            if (child.nodeType===3) return markup && !rawText(node.localName) ? fragmentEscape(child.data) : child.data;
            const name=child.localName;
            if (name==="br") return markup ? "<br>" : "\n";
            const text=fragmentText(child,markup);
            if (!markup) return text;
            let attrs="";
            if (fragmentContainer(name) || (state(node).owner!==document && parsedContainers.has(name))) {
                for (const [key,value] of Object.entries(state(child).attrs))
                    if (key==="id" || key==="class" || key==="aria-hidden" || (state(node).owner!==document &&
                            (key==="lang" || (key==="href" && name==="a"))))
                        attrs+=' '+key+'="'+fragmentEscape(value).replace(/"/g,"&quot;")+'"';
            } else if (!fragmentFormatting(name) &&
                !(state(node).owner!==document && (name==="form" || name==="title"))) return text;
            return "<"+name+attrs+">"+text+"</"+name+">";
        }).join("");
    }
    // Namespace-aware operations preserve case. Both entry points must
    // notify the same indexes, listeners and observers, even on clones.
    function writeAttribute(node,k,v) {
        const s=state(node);
        if (lockedSinks) {
            const name=lower(k);
            if (primordialApply(primordialSlice,name,[0,2])==="on" ||
                (s.tag==="script" && (name==="src" || name==="href")) ||
                (s.tag==="iframe" && name==="srcdoc")) rejectString();
        }
        if (k==="id" && s.connected) { indexId(node,s.attrs.id,false); indexId(node,v,true); }
        const old=s.attrs[k] ?? null;
        s.attrs[k]=v;
        if (!initializing && (k==="id" || k==="class")) s.changedNames=true;
        if (observing) mutation(node,"attributes",k,old);
        if (!restrictedScripts && s.owner===document && ["onclick","onload"].includes(k)) {
            try { node[k]=Function("event",String(v)); } catch (_) { node[k]=null; }
        }
        changed(node,k,old,v);
        if (!initializing && k==="src" && (s.tag==="video" || s.tag==="audio") && !s.namespace) selectMedia(node);
        if (!initializing && k==="src" && s.tag==="source" && !s.namespace) {
            s.emptyNotified=false;
            const parent=state(s.parent);
            if ((parent?.tag==="video" || parent?.tag==="audio") && !parent.namespace &&
                parent.attrs.src===undefined) selectMedia(s.parent);
        }
        if (!initializing && (k==="src" || k==="srcdoc") && node.localName==="iframe") scheduleFrame(node);
    }
    function deleteAttribute(node,k) {
        const s=state(node);
        const old=s.attrs[k];
        // A handler assigned through a property need not have an attribute.
        if (old===undefined) return;
        if (k==="id" && s.connected) indexId(node,old,false);
        delete s.attrs[k];
        if (k==="onclick" || k==="onload") node[k]=null;
        if (observing) mutation(node,"attributes",k,old);
        changed(node,k,old,null);
        if (k==="src" && s.tag==="video") mediaSources.detach(s);
        if (!initializing && (k==="src" || k==="srcdoc") && node.localName==="iframe") scheduleFrame(node);
    }
    function exactAttribute(node,args,count) {
        if (!state(node)?.attrs || args.length<count)
            throw new TypeError("Expected an element and attribute arguments");
        const ns=args[0]==null ? "" : tokenString(args[0]);
        return [ns,tokenString(args[1])];
    }
    let pendingScroll;
    // DOM local names permit a wider suffix after an ASCII letter.
    // https://dom.spec.whatwg.org/#valid-element-local-name
    const validElementName=/^(?:[A-Za-z][^\0\t\n\f\r />]*|[:_\u0080-\u{10ffff}][A-Za-z0-9._:\u0080-\u{10ffff}-]*)$/u;
    const tagNames=new Map(), htmlNamespace="http://www.w3.org/1999/xhtml";
    const svgNamespace="http://www.w3.org/2000/svg", mathNamespace="http://www.w3.org/1998/Math/MathML";
    const svgGeometry=new Set(["svg","g","path","rect","circle","ellipse","line","polyline","polygon"]);
    function tagInfo(name,validate=false) {
        const known=tagNames.get(name);
        if (known) return known;
        const valid=validElementName.test(name);
        if (validate && !valid) throw new DOMException("Invalid element name","InvalidCharacterError");
        const info=/[^\x00-\x7f]/.test(name)
            ? {local:attributeName(name),upper:name.replace(/[a-z]/g,c=>c.toUpperCase())}
            : {local:name.toLowerCase(),upper:name.toUpperCase()};
        // Store only short, valid spellings in this realm. Never retain nodes.
        if (valid && name.length<=48 && tagNames.size<128) tagNames.set(name,info);
        return info;
    }
    class Element extends Node {
        constructor(tag,id) {
            const def=constructors.get(new.target);
            const frame=def?.stack.at(-1);
            if (frame) {
                if (frame.used) throw new TypeError("Already constructed");
                frame.used=true;
                return Object.setPrototypeOf(frame.node,new.target.prototype);
            }
            if (def) tag=def.name;
            if (def || id===undefined) id=nextId++;
            super(1);
            const info=tagInfo(String(tag));
            // DOM names are immutable. Besides matching the platform API this
            // gives security hooks a stable identity that page code cannot
            // rewrite with assignment or Object.defineProperty.
            primordialDefines(this,{
                localName:{value:info.local,enumerable:true},
                tagName:{value:new.target===SVGElement ? info.local : info.upper,enumerable:true}
            });
            const own=state(this);
            own.id=id;
            own.tag=info.local;
            own.attrs=primordialCreate(null);
            this.style=cssStyle(this);
            if (def) state(this).definition=def;
            if (this.localName==="template") {
                const content=new DocumentFragment();
                state(this).content=content;
                Object.defineProperty(this,"content",{value:content});
            }
        }
        get innerText() { return fragmentText(this,false); }
        set innerText(value) {
            if (lockedSinks && state(this).tag==="script") rejectString();
            this.replaceChildren(textFragment(String(value).replace(/\r\n?/g,"\n"),false));
        }
        get innerHTML() { return fragmentText(state(this).content ?? this,true); }
        set innerHTML(value) {
            if (lockedSinks) rejectString();
            const target=state(this).content ?? this;
            target.replaceChildren(textFragment(value===null ? "" : String(value),true,
                state(this).owner!==document,this.localName));
        }
        getBoundingClientRect() { return geometry.rect(geometry.box(this)); }
        getClientRects() {
            const box=geometry.box(this);
            const list=box ? [geometry.rect(box)] : [];
            Object.defineProperty(list,"item",{value:i=>list[i>>>0] ?? null});
            return list;
        }
        get clientWidth() { return Math.round(geometry.box(this)?.clientW ?? 0); }
        get clientHeight() { return Math.round(geometry.box(this)?.clientH ?? 0); }
        get offsetWidth() { return Math.round(geometry.box(this)?.w ?? 0); }
        get offsetHeight() { return Math.round(geometry.box(this)?.h ?? 0); }
        scrollIntoView() {
            const s=state(this);
            if (s.connected && s.owner===document && byId.get(s.id)===this) { geometry.cancel(); pendingScroll=s.id; }
        }
        attachInternals() {
            const s=state(this);
            if ((!s.definition && !constructors.has(this.constructor)) || s.internals)
                throw new Error("NotSupportedError");
            return s.internals=Object.freeze({states:new Set()});
        }
        get nodeName() { return this.tagName; }
        get namespaceURI() { return state(this).namespace ?? htmlNamespace; }
        get prefix() { return null; }
        get dataset() { return state(this).dataset ??= dataMap(this); }
        getAttribute(k) { return state(this).attrs[attributeName(k)] ?? null; }
        hasAttribute(k) { return this.getAttribute(k)!==null; }
        toggleAttribute(k,force=undefined) {
            const attrs=state(this)?.attrs;
            if (!attrs || !arguments.length || typeof k==="symbol") throw new TypeError("Expected an element and attribute name");
            k=attributeName(k);
            if (!k || invalidAttributeChars.test(k)) throw new DOMException("Invalid attribute name","InvalidCharacterError");
            const present=attrs[k]!==undefined, wanted=force===undefined ? !present : !!force;
            if (wanted!==present) {
                if (wanted) invoke(setAttribute,this,[k,""]);
                else invoke(removeAttribute,this,[k]);
            }
            return wanted;
        }
        setAttribute(k,v) { writeAttribute(this,attributeName(k),String(v)); }
        removeAttribute(k) { deleteAttribute(this,attributeName(k)); }
        getAttributeNS(namespace,name) {
            const [ns,key]=exactAttribute(this,arguments,2);
            return ns ? null : state(this).attrs[key] ?? null;
        }
        hasAttributeNS(namespace,name) {
            const [ns,key]=exactAttribute(this,arguments,2);
            return !ns && state(this).attrs[key]!==undefined;
        }
        removeAttributeNS(namespace,name) {
            const [ns,key]=exactAttribute(this,arguments,2);
            if (!ns) deleteAttribute(this,key);
        }
        setAttributeNS(namespace,name,value) {
            const [ns,key]=exactAttribute(this,arguments,3);
            const text=tokenString(value);
            if (!key || invalidAttributeChars.test(key) || key.startsWith(":") || key.endsWith(":"))
                throw new DOMException("Invalid attribute name","InvalidCharacterError");
            // Never project a foreign name into the ordinary attributes
            // used for navigation, events and layout.
            if (ns) throw new DOMException("Foreign attributes unavailable","NotSupportedError");
            if (key.includes(":") || key==="xmlns")
                throw new DOMException("Missing attribute namespace","NamespaceError");
            writeAttribute(this,key,text);
        }
        get onload() { return this.localName === "body" && state(this).owner===document ? globalThis.onload : state(this).onload; }
        set onload(fn) { if (this.localName === "body" && state(this).owner===document) globalThis.onload = fn; else state(this).onload = fn; }
        get value() { return state(this).value ?? (this.localName==="textarea" ? this.textContent : this.getAttribute("value") ?? ""); }
        set value(v) { state(this).value = String(v); }
        get href() { return this.getAttribute("href") || ""; }
        set href(v) { this.setAttribute("href", v); }
        focus() {
            if (state(this).owner===document && this.isConnected && !inactiveForUser(this))
                document.activeElement = this;
        }
        blur() {
            if (state(this).owner===document && document.activeElement===this)
                document.activeElement=document.body;
        }
        get id() { return state(this).attrs.id ?? ""; }
        set id(v) { this.setAttribute("id",v); }
        get className() { return this.getAttribute("class") || ""; }
        set className(v) { this.setAttribute("class",v); }
        get popover() { return popoverMode(state(this).attrs.popover); }
        set popover(v) { if (v===null) this.removeAttribute("popover"); else this.setAttribute("popover",v); }
        showPopover(options) { changePopover(this,true,options?.source ?? null); }
        hidePopover() { changePopover(this,false,null); }
        togglePopover(options) {
            const force=options && typeof options==="object" ? options.force : options;
            return changePopover(this,force===undefined ? !state(this).popoverOpen : !!force,options?.source ?? null);
        }
        get hidden() { return this.hasAttribute("hidden"); }
        set hidden(v) { if (v) this.setAttribute("hidden",""); else this.removeAttribute("hidden"); }
        get inert() { return this.hasAttribute("inert"); }
        set inert(v) { if (v) this.setAttribute("inert",""); else this.removeAttribute("inert"); }
        get classList() { return state(this).classList ??= tokenList(this,"class"); }
        set classList(value) { this.classList.value=value; }
        matches(s) { return tester(compileSelector(s),this,undefined,true)(this); }
        closest(s) { const match=tester(compileSelector(s),this); for (let n=this;n;n=n.parentElement) if(match(n)) return n; return null; }
        insertAdjacentHTML(position,markup) {
            if (state(this)?.type!==1 || arguments.length<2) throw new TypeError("Expected position and markup");
            if (lockedSinks) rejectString();
            const where=lower(tokenString(position)), source=tokenString(markup);
            let parent=this, reference=null;
            if (where==="beforebegin" || where==="afterend") {
                parent=state(this).parent;
                if (!parent || state(parent).type===9)
                    throw new DOMException("No writable parent","NoModificationAllowedError");
                reference=where==="beforebegin" ? this : sibling(this,1);
            } else if (where==="afterbegin") reference=children(this)[0] ?? null;
            else if (where!=="beforeend") throw new DOMException("Invalid insertion position","SyntaxError");
            // Use the same bounded, non-fetching vocabulary as innerHTML.
            const context=state(parent);
            const fragment=textFragment(source,true,context.owner!==document,context.tag);
            invoke(nodeInsertBefore,parent,[fragment,reference]);
        }
        insertAdjacentElement(position,newElement) {
            if (state(this)?.type!==1) throw new TypeError("Invalid Element receiver");
            // Web IDL converts the position before validating the Element
            // argument. Keep that observable order for Symbols and proxies.
            const where=lower(tokenString(position));
            if (state(newElement)?.type!==1) throw new TypeError("Expected an Element");
            let parent, reference;
            if (where==="beforebegin") {
                parent=state(this).parent;
                if (!parent) return null;
                reference=this;
            } else if (where==="afterbegin") {
                parent=this;
                reference=children(this)[0] ?? null;
            } else if (where==="beforeend") {
                parent=this;
                reference=null;
            } else if (where==="afterend") {
                parent=state(this).parent;
                if (!parent) return null;
                reference=sibling(this,1);
            } else throw new DOMException("Invalid insertion position","SyntaxError");
            // A document already owns the context element. Inserting another
            // element beside it (including itself) violates its hierarchy.
            if (state(parent).type===9)
                throw new DOMException("Only one document element is permitted","HierarchyRequestError");
            for (let ancestor=parent; ancestor; ancestor=state(ancestor).parent)
                if (ancestor===newElement)
                    throw new DOMException("The node contains the insertion point","HierarchyRequestError");
            // Browsers perform a remove+insert even when the reference is the
            // node itself. Capture the following sibling before removal.
            if (newElement===reference) reference=sibling(newElement,1);
            invoke(nodeInsertBefore,parent,[newElement,reference]);
            return newElement;
        }
        click() { activate(this); }
    }

    // Attribute toggling uses the original DOM operations even on custom elements
    // that override the public methods.
    const {insertBefore:nodeInsertBefore}=Node.prototype;
    const {setAttribute,removeAttribute}=Element.prototype;

    // Parse an attribute only when its raw value changes. Iteration and indexed
    // reads stay live, including edits made via setAttribute or className.
    const lists=new WeakMap();
    function listValues(list) {
        const data=lists.get(list), raw=state(data.node).attrs[data.name] ?? "";
        if (data.raw!==raw) {
            data.raw=raw;
            data.tokens=[...new Set(raw.split(tokenSpaces).filter(Boolean))];
        }
        return data.tokens;
    }
    function writeTokens(list,tokens) {
        const {node,name}=lists.get(list);
        if (tokens.length || state(node).attrs[name]!==undefined)
            invoke(setAttribute,node,[name,tokens.join(" ")]);
    }
    function tokenString(value) {
        if (typeof value==="symbol") throw new TypeError("Expected a string");
        return String(value);
    }
    function validateTokens(values) {
        for (const token of values) {
            if (!token) throw new DOMException("Empty token","SyntaxError");
            if (tokenSpaces.test(token)) throw new DOMException("Whitespace in token","InvalidCharacterError");
        }
    }
    class DOMTokenList {
        constructor() { throw new TypeError("Illegal constructor"); }
        get length() { return listValues(this).length; }
        get value() {
            const {node,name}=lists.get(this);
            return state(node).attrs[name] ?? "";
        }
        set value(value) {
            const {node,name}=lists.get(this);
            invoke(setAttribute,node,[name,tokenString(value)]);
        }
        toString() { return this.value; }
        item(index) {
            if (!arguments.length) throw new TypeError("Missing index");
            const i=index>>>0, tokens=listValues(this);
            return i<tokens.length ? tokens[i] : null;
        }
        contains(token) {
            if (!arguments.length) throw new TypeError("Missing token");
            const value=tokenString(token);
            return listValues(this).includes(value);
        }
        supports(token) {
            if (!arguments.length) throw new TypeError("Missing token");
            const {node,name}=lists.get(this), key=attributeName(tokenString(token));
            if (name!=="rel") throw new TypeError("No supported tokens for this attribute");
            // Only advertise relations the host processes. No speculation requests.
            return node.localName==="link" && key==="stylesheet";
        }
        add(...values) {
            const tokens=values.map(tokenString);
            validateTokens(tokens);
            writeTokens(this,[...new Set([...listValues(this),...tokens])]);
        }
        remove(...values) {
            const tokens=values.map(tokenString);
            validateTokens(tokens);
            const remove=new Set(tokens);
            writeTokens(this,listValues(this).filter(t=>!remove.has(t)));
        }
        toggle(token,force=undefined) {
            if (!arguments.length) throw new TypeError("Missing token");
            token=tokenString(token);
            validateTokens([token]);
            const tokens=listValues(this), present=tokens.includes(token);
            const wanted=force===undefined ? !present : !!force;
            if (wanted!==present)
                writeTokens(this,wanted ? [...tokens,token] : tokens.filter(t=>t!==token));
            return wanted;
        }
        replace(token,replacement) {
            if (arguments.length<2) throw new TypeError("Missing token");
            token=tokenString(token); replacement=tokenString(replacement);
            if (!replacement) throw new DOMException("Empty token","SyntaxError");
            validateTokens([token,replacement]);
            const tokens=listValues(this);
            if (!tokens.includes(token)) return false;
            writeTokens(this,[...new Set(tokens.map(t=>t===token ? replacement : t))]);
            return true;
        }
    }
    for (const key of ["entries","keys","values","forEach",Symbol.iterator])
        Object.defineProperty(DOMTokenList.prototype,key,{value:Array.prototype[key],writable:true,configurable:true});
    Object.defineProperty(DOMTokenList.prototype,Symbol.toStringTag,{value:"DOMTokenList",configurable:true});

    const tokenIndex=k=>typeof k==="string" && /^(0|[1-9]\d*)$/.test(k) && Number(k)<0xffffffff;
    const tokenProperties={
        get(t,k,r) {
            if (!tokenIndex(k)) return Reflect.get(t,k,r);
            const tokens=listValues(t);
            return Number(k)<tokens.length ? tokens[k] : undefined;
        },
        has(t,k) { return tokenIndex(k) ? Number(k)<listValues(t).length : Reflect.has(t,k); },
        ownKeys(t) { return [...listValues(t).map((_,i)=>String(i)), ...Reflect.ownKeys(t)]; },
        getOwnPropertyDescriptor(t,k) {
            if (!tokenIndex(k)) return Reflect.getOwnPropertyDescriptor(t,k);
            const tokens=listValues(t);
            if (Number(k)<tokens.length) return {value:tokens[k],enumerable:true,configurable:true,writable:false};
        },
        set(t,k,v,r) { return !tokenIndex(k) && Reflect.set(t,k,v,r); },
        defineProperty(t,k,d) { return !tokenIndex(k) && Reflect.defineProperty(t,k,d); },
        deleteProperty(t,k) { return !(tokenIndex(k) && Number(k)<listValues(t).length) && Reflect.deleteProperty(t,k); },
        preventExtensions() { return false; }
    };
    function tokenList(node,name) {
        const target=Object.create(DOMTokenList.prototype), proxy=new Proxy(target,tokenProperties);
        const data={node,name};
        lists.set(target,data);
        lists.set(proxy,data);
        return proxy;
    }
    class RelationElement extends Element {
        get rel() { return state(this).attrs.rel ?? ""; }
        set rel(value) { invoke(setAttribute,this,["rel",tokenString(value)]); }
        get relList() { return state(this).relList ??= tokenList(this,"rel"); }
        set relList(value) { this.relList.value=value; }
    }

    // Content attributes carry the defaults. Script and user edits live in the
    // input's private state, including when a filter is cloned or moved.
    let initializing=true, hasRadios=false, hasMixed=false, readyPhase=0;
    const isCheckable=n=>n instanceof HTMLInputElement && (n.type==="checkbox" || n.type==="radio");
    function treeRoot(node) {
        while (state(node).parent) node=state(node).parent;
        return node;
    }
    function sameGroup(a,b) {
        return b instanceof HTMLInputElement && b.type==="radio" && a.type==="radio" &&
            !!a.name && a.name===b.name && a.form===b.form && treeRoot(a)===treeRoot(b);
    }
    function selectRadio(input) {
        if (input.type!=="radio" || !input.name) return;
        hasRadios=true;
        if (initializing) return;
        let previous;
        for (const n of walk(treeRoot(input))) {
            if (n!==input && state(n).checked && sameGroup(input,n)) {
                state(n).checked=false;
                previous=n;
            }
        }
        return previous;
    }
    // Resolve the initial document once in tree order after all form IDs are
    // indexed. A later checked radio supersedes an earlier one in the same group.
    function initialRadios() {
        const owners=new Map();
        for (const n of walk(document)) {
            if (!state(n).checked || n.type!=="radio" || !n.name) continue;
            const form=n.form;
            if (!owners.has(form)) owners.set(form,new Map());
            const group=owners.get(form), prior=group.get(n.name);
            if (prior) state(prior).checked=false;
            group.set(n.name,n);
        }
    }
    // A non-control matches neither :enabled nor :disabled.
    function disabledState(n) {
        if (n.localName==="option") return n.hasAttribute("disabled") ||
            (n.parentElement?.localName==="optgroup" && n.parentElement.hasAttribute("disabled"));
        if (n.localName==="optgroup") return n.hasAttribute("disabled");
        if (!["input","button","textarea","select","fieldset"].includes(n.localName)) return null;
        if (n.hasAttribute("disabled")) return true;
        for (let p=n.parentElement;p;p=p.parentElement)
            if (p.localName==="fieldset" && p.hasAttribute("disabled") &&
                !p.children.find(child=>child.localName==="legend")?.contains(n)) return true;
        return false;
    }
    function formOwner(n) {
        if (!n.hasAttribute("form")) return n.closest("form");
        const id=n.getAttribute("form");
        if (!id) return null;
        let owner;
        if (n.isConnected) owner=n.ownerDocument.getElementById(id);
        else {
            const root=treeRoot(n);
            if (root.id===id) owner=root;
            else for (const candidate of walk(root)) if (candidate.id===id) { owner=candidate; break; }
        }
        return owner?.localName==="form" ? owner : null;
    }
    // A held collection stays live across subtree moves and reassociation by
    // form ID. Only rescan the tree after a mutation, not per numeric lookup.
    function controlsOf(form) {
        let version=-1, controls;
        function current() {
            if (version!==controlsRevision) {
                controls=[];
                for (const n of walk(treeRoot(form))) {
                    if (!["button","fieldset","input","object","output","select","textarea"].includes(n.localName)) continue;
                    if (n.localName==="input" && n.type==="image") continue;
                    if (formOwner(n)===form) controls.push(n);
                }
                version=controlsRevision;
            }
            return controls;
        }
        function namedItem(key) {
            key=String(key);
            if (!key) return null;
            const matches=()=>current().filter(n=>n.id===key || n.getAttribute("name")===key);
            const items=matches();
            if (items.length<2) return items[0] ?? null;
            return collection(matches,{
                get value() { return matches().find(n=>n.type==="radio" && n.checked)?.value ?? ""; },
                set value(v) {
                    const value=String(v);
                    const radio=matches().find(n=>n.type==="radio" && n.value===value);
                    if (radio) radio.checked=true;
                }
            });
        }
        return collection(current,{namedItem},namedItem);
    }
    // Unlike querySelectorAll, held getElementsBy* results follow mutations.
    // The collection owns its cache. Never retain a list in the document.
    function liveDescendants(root,match) {
        let version=-1, items;
        function current() {
            if (version!==collectionRevision) {
                items=descendants(root,match,false);
                version=collectionRevision;
            }
            return items;
        }
        function namedItem(name) {
            name=String(name);
            if (!name) return null;
            return current().find(node=>{
                const attrs=state(node).attrs;
                return attrs.id===name || attrs.name===name;
            }) ?? null;
        }
        return collection(current,{namedItem},namedItem);
    }
    function collection(read, methods, named) {
        Object.defineProperties(methods,{
            item:{value:index=>read()[Number(index)>>>0] ?? null},
            length:{get:()=>read().length},
            [Symbol.iterator]:{value:()=>read()[Symbol.iterator]()}
        });
        const index=k=>typeof k==="string" && /^(0|[1-9]\d*)$/.test(k);
        return new Proxy(methods,{
            get(target,key) {
                if (index(key)) return read()[key];
                if (key in target || !named || typeof key!=="string") return target[key];
                return named(key) ?? undefined;
            },
            has(target,key) {
                if (index(key)) return Number(key)<read().length;
                return key in target || !!(named && typeof key==="string" && named(key));
            }
        });
    }
    const inputToken=Symbol();
    class HTMLFormElement extends RelationElement {
        constructor(token,id) {
            if (token!==inputToken) throw new TypeError("Illegal constructor");
            super("form",id);
        }
        get elements() { return state(this).controls ??= controlsOf(this); }
        get length() { return this.elements.length; }
    }
    class HTMLInputElement extends Element {
        constructor(token,id) {
            if (token!==inputToken) throw new TypeError("Illegal constructor");
            super("input",id);
        }
        get checked() { return !!state(this).checked; }
        set checked(v) {
            const s=state(this);
            s.dirtyChecked=true;
            s.checked=!!v;
            if (s.checked) selectRadio(this);
        }
        get defaultChecked() { return this.hasAttribute("checked"); }
        set defaultChecked(v) { if (v) this.setAttribute("checked",""); else this.removeAttribute("checked"); }
        get indeterminate() { return !!state(this).indeterminate; }
        set indeterminate(v) {
            state(this).indeterminate=!!v;
            if (v) hasMixed=true;
        }
        get disabled() { return this.hasAttribute("disabled"); }
        set disabled(v) { if (v) this.setAttribute("disabled",""); else this.removeAttribute("disabled"); }
        get type() { return (this.getAttribute("type") || "text").toLowerCase(); }
        set type(v) { this.setAttribute("type",v); }
        get name() { return this.getAttribute("name") ?? ""; }
        set name(v) { this.setAttribute("name",v); }
        get value() { return isCheckable(this) ? this.getAttribute("value") ?? "on" : super.value; }
        set value(v) { if (isCheckable(this)) this.setAttribute("value",v); else super.value=v; }
        get form() { return formOwner(this); }
    }
    function mediaURL(node,name) {
        const value=state(node).attrs[name];
        if (value===undefined) return "";
        try { return new PageURL(value,state(node).owner.baseURI).href; }
        catch (_) { return value; }
    }
    class HTMLCanvasElement extends Element {
        constructor(token,id) {
            if (token!==inputToken) throw new TypeError("Illegal constructor");
            super("canvas",id);
        }
        get width() { return imageDimension(state(this).attrs.width,300); }
        set width(value) { invoke(setAttribute,this,["width",value>>>0]); }
        get height() { return imageDimension(state(this).attrs.height,150); }
        set height(value) { invoke(setAttribute,this,["height",value>>>0]); }
        getContext(contextId) {
            if (!arguments.length || !(this instanceof HTMLCanvasElement))
                throw new TypeError("Expected canvas and context identifier");
            tokenString(contextId);
            // No canvas bitmap backend is available in this realm.
            return null;
        }
    }
    // Report only the MP4 path backed by the native H.264/AAC player.
    // Format support never authorizes a request or implies autoplay.
    function mediaSupport(type,audioOnly=false) {
        if (type.length>256) return "";
        const [essence,...params]=type.split(";");
        if (lower(essence.trim())!==(audioOnly ? "audio/mp4" : "video/mp4")) return "";
        let codecs;
        for (const param of params) {
            if (!param.trim()) continue;
            const key=param.indexOf("=");
            if (key<1) return "";
            if (lower(param.slice(0,key).trim())!=="codecs") continue;
            if (codecs!==undefined) return "";
            codecs=param.slice(key+1).trim();
            if (codecs.startsWith('"')) {
                if (codecs.length<2 || !codecs.endsWith('"')) return "";
                codecs=codecs.slice(1,-1);
            } else if (!/^[a-zA-Z0-9.]+$/.test(codecs)) return "";
        }
        if (!codecs) return "maybe";
        let video=false, audio=false;
        for (const part of codecs.split(",")) {
            const codec=part.trim();
            if (!audio && codec==="mp4a.40.2") audio=true;
            else {
                // Baseline, Main and High profiles through H.264 level 5.2.
                const avc=/^avc1\.(?:42|4[dD]|64)[a-fA-F0-9]{2}([a-fA-F0-9]{2})$/.exec(codec);
                if (video || !avc || ![10,11,12,13,20,21,22,30,31,32,40,41,42,50,51,52].includes(parseInt(avc[1],16)))
                    return "";
                video=true;
            }
        }
        if (audioOnly && (video || !audio)) return "";
        return "probably";
    }
    // Resolve only the source proposal for the script. The host still checks
    // the live element and policy before exposing playback to a user gesture.
    const dispatchMediaEvent=EventTarget.prototype.dispatchEvent;
    let topLevelMedia=false, mediaUserActivation=false, mediaRequest=null, nextMediaRequest=0;
    const mediaQueue=wireArray();
    let emptySourceErrors=0;
    function mediaSelectionAllowed(s) {
        return topLevelMedia && !metaCSPOverflow && !metaCSPPolicies.length && s.owner===document;
    }
    function mediaChoice(s,notify=false) {
        if (!mediaSelectionAllowed(s)) return "";
        function resolve(attrs) {
            const src=attrs.src?.trim(), type=attrs.type?.trim();
            if (!src || src.length>8192 || /[\x00-\x1f\x7f\\]/.test(src) ||
                (type && !mediaSupport(type,s.tag==="audio"))) return "";
            try {
                const url=new PageURL(src,document.baseURI);
                if (url.href.length<=8192 && url.protocol==="https:" &&
                    url.hostname===loadURL.hostname && url.port===loadURL.port &&
                    (type || lower(url.pathname).endsWith(".mp4") ||
                        (s.tag==="audio" && lower(url.pathname).endsWith(".m4a")))) return url.href;
            } catch (_) {}
            return "";
        }
        if (s.tag==="video" && mediaSources.select(s,notify)) return s.attrs.src;
        if (s.attrs.src!==undefined) return resolve(s.attrs);
        let hasSource=false;
        for (const child of s.kids) {
            const item=state(child);
            if (item.tag!=="source" || item.namespace) continue;
            hasSource=true;
            if (!item.attrs.src) {
                // A failed child can have its own fallback listener. Playback
                // validation also calls mediaChoice and must stay side-effect free.
                if (notify && !item.emptyNotified && documentTasks.length<32) {
                    documentTasks.push(()=>{
                        if (!item.connected || state(item.parent)!==s || item.attrs.src ||
                            s.attrs.src!==undefined || s.mediaChoice.pending || !mediaSelectionAllowed(s)) return;
                        item.emptyNotified=true;
                        emptySourceErrors++;
                        invoke(dispatchMediaEvent,child,[new Event("error")]);
                    });
                }
                continue;
            }
            const query=item.attrs.media?.trim();
            if (query && (query.length>2048 || !matchesWidth(query))) continue;
            const url=resolve(item.attrs);
            if (url) return url;
        }
        // No source elements at all retains the last selected URL for
        // script inspection. A rejected replacement must still clear it.
        return hasSource ? "" : null;
    }
    function selectMedia(node,explicit=false) {
        const s=state(node);
        if ((s?.tag!=="video" && s?.tag!=="audio") || s.namespace) throw new TypeError("Expected media element");
        const choice=s.mediaChoice;
        if (choice.pending || !mediaSelectionAllowed(s)) return;
        if (documentTasks.length>=32) {
            if (explicit) throw new DOMException("Task limit reached","QuotaExceededError");
            return;
        }
        if (explicit) for (const child of s.kids) {
            const item=state(child);
            if (item.tag==="source" && !item.namespace) item.emptyNotified=false;
        }
        choice.pending=true;
        documentTasks.push(()=>{
            if (choice.active) {
                s.mediaState.ended=false;
                s.mediaState.currentTime=0;
                s.mediaState.paused=true;
                choice.active=false;
                invoke(dispatchMediaEvent,node,[new Event("emptied")]);
            }
            choice.pending=false;
            const url=mediaChoice(s,true);
            if (url===null) return;
            choice.url=url;
            choice.active=!!url;
            if (choice.active) invoke(dispatchMediaEvent,node,[new Event("loadstart")]);
        });
    }
    function mediaDenied() {
        return new DOMException("Playback requires a user action","NotAllowedError");
    }
    function requestMedia(node,operation,seconds) {
        const s=state(node), choice=s?.mediaChoice, playback=s?.mediaState;
        if ((s?.tag!=="audio" && s?.tag!=="video") || s.namespace || !node.isConnected || inactiveForUser(node) ||
            s.attrs.hidden!==undefined ||
            (s.tag==="audio" && s.attrs.controls===undefined) ||
            (choice.pending && operation!=="play") || nextMediaRequest>=64 ||
            !mediaSelectionAllowed(s) || mediaQueue.length+(mediaRequest ? 1 : 0)>=4) return null;
        const url=mediaChoice(s);
        if (!url || (operation==="play" ? !mediaUserActivation || mediaRequest || mediaQueue.length :
                playback.url!==url)) return null;
        // A click can set src and request play together. Pin the requested
        // URL now, but let the queued selection own currentSrc and loadstart.
        if (!choice.pending) {
            choice.url=url;
            choice.active=true;
        }
        const id=++nextMediaRequest, action=wireRecord(), request=wireRecord();
        action.id=id;
        action.node=s.id;
        action.operation=operation;
        action[s.tag==="video" ? "videoURL" : "audioURL"]=url;
        if (operation==="seek") action.currentTime=seconds;
        request.id=id;
        request.node=node;
        request.operation=operation;
        request.url=url;
        request.action=action;
        request.sent=false;
        if (mediaRequest || mediaQueue.length) mediaQueue[mediaQueue.length]=request;
        else mediaRequest=request;
        return request;
    }
    // A seek can wait behind a pause. Read the bounded queue directly so
    // discarding a request also clears the corresponding pending state.
    function seekingMedia(node) {
        const s=state(node), url=s.mediaState.url;
        if (!url || !s.connected || s.mediaChoice.pending || s.mediaChoice.url!==url) return false;
        for (let i=-1;i<mediaQueue.length;i++) {
            const request=i<0 ? mediaRequest : mediaQueue[i];
            if (request?.operation==="seek" && request.node===node && request.url===url) return true;
        }
        return false;
    }
    function clearMediaQueue() {
        mediaQueue.length=0;
    }
    function nextMediaAction() {
        if (!mediaRequest && mediaQueue.length) {
            mediaRequest=mediaQueue[0];
            for (let i=1;i<mediaQueue.length;i++) mediaQueue[i-1]=mediaQueue[i];
            mediaQueue.length--;
        }
        if (!mediaRequest || mediaRequest.sent) return null;
        mediaRequest.sent=true;
        if (mediaRequest.operation==="play") {
            const s=state(mediaRequest.node);
            // An ID without a destination asks the host to settle the
            // rejected promise before painting the page's fallback.
            if (s.mediaChoice.pending || s.mediaChoice.url!==mediaRequest.url ||
                !s.connected || !mediaSelectionAllowed(s)) {
                const denied=wireRecord();
                denied.id=mediaRequest.id;
                return denied;
            }
        }
        return mediaRequest.action;
    }
    class HTMLMediaElement extends Element {
        constructor(token,tag,id) {
            if (token!==inputToken) throw new TypeError("Illegal constructor");
            super(tag,id);
            primordialDefine(state(this),"muted",{value:undefined,writable:true});
            primordialDefine(state(this),"mediaChoice",{value:wireRecord()});
            const playback=wireRecord();
            playback.paused=true;
            playback.ended=false;
            playback.currentTime=0;
            playback.url="";
            primordialDefine(state(this),"mediaState",{value:playback});
        }
        load() { selectMedia(this,true); }
        get currentSrc() {
            const s=state(this);
            if ((s?.tag!=="video" && s?.tag!=="audio") || s.namespace) throw new TypeError("Expected media element");
            return mediaSelectionAllowed(s) ? s.mediaChoice.url ?? "" : "";
        }
        canPlayType(type) {
            const s=state(this);
            if (!arguments.length || (s?.tag!=="video" && s?.tag!=="audio") || s.namespace)
                throw new TypeError("Expected media element and content type");
            return mediaSupport(tokenString(type),s.tag==="audio");
        }
        play() {
            const s=state(this);
            if ((s?.tag!=="video" && s?.tag!=="audio") || s.namespace)
                throw new TypeError("Expected media element");
            let resolve, reject;
            const promise=new Promise((ok,fail)=>{ resolve=ok; reject=fail; });
            const request=requestMedia(this,"play");
            if (request===null) reject(mediaDenied());
            else { request.resolve=resolve; request.reject=reject; }
            return promise;
        }
        pause() {
            const s=state(this);
            if ((s?.tag!=="video" && s?.tag!=="audio") || s.namespace)
                throw new TypeError("Expected media element");
            // The player has not seen this request yet, so there is nothing to stop there.
            if (mediaRequest?.node===this && mediaRequest.operation==="play" && !mediaRequest.sent) {
                const pending=mediaRequest;
                mediaRequest=null;
                pending.reject(new AbortException("Playback interrupted by pause","AbortError"));
            }
            if (s.mediaState.paused) return;
            requestMedia(this,"pause");
        }
        get ended() {
            const s=state(this);
            if ((s?.tag!=="video" && s?.tag!=="audio") || s.namespace)
                throw new TypeError("Expected media element");
            return s.mediaState.ended;
        }
        get paused() {
            const s=state(this);
            if ((s?.tag!=="video" && s?.tag!=="audio") || s.namespace)
                throw new TypeError("Expected media element");
            return s.mediaState.paused;
        }
        get currentTime() {
            const s=state(this);
            if ((s?.tag!=="video" && s?.tag!=="audio") || s.namespace)
                throw new TypeError("Expected media element");
            return s.mediaState.currentTime;
        }
        get seeking() {
            const s=state(this);
            if ((s?.tag!=="video" && s?.tag!=="audio") || s.namespace)
                throw new TypeError("Expected media element");
            return seekingMedia(this);
        }
        set currentTime(value) {
            const s=state(this), seconds=Number(value);
            if ((s?.tag!=="video" && s?.tag!=="audio") || s.namespace)
                throw new TypeError("Expected media element");
            if (!Number.isFinite(seconds) || seconds<0 || seconds>86400)
                throw new TypeError("Invalid media time");
            const pending=seekingMedia(this);
            if (requestMedia(this,"seek",seconds)===null)
                throw new DOMException("Media is not playing","InvalidStateError");
            if (!pending && documentTasks.length<32) documentTasks.push(()=>{
                if (seekingMedia(this)) invoke(dispatchMediaEvent,this,[new Event("seeking")]);
            });
        }
        get src() { return mediaURL(this,"src"); }
        set src(value) { invoke(setAttribute,this,["src",tokenString(value)]); }
        get preload() {
            const hint=lower(state(this).attrs.preload ?? "metadata");
            return hint==="" || hint==="auto" ? "auto" : hint==="none" ? "none" : "metadata";
        }
        set preload(value) { invoke(setAttribute,this,["preload",tokenString(value)]); }
        get defaultMuted() { return state(this).attrs.muted!==undefined; }
        set defaultMuted(value) {
            if (value) invoke(setAttribute,this,["muted",""]);
            else invoke(removeAttribute,this,["muted"]);
        }
        get muted() {
            const s=state(this);
            return s.muted ?? (s.attrs.muted!==undefined);
        }
        set muted(value) { state(this).muted=!!value; }
        get controls() { return state(this).attrs.controls!==undefined; }
        set controls(value) {
            if (value) invoke(setAttribute,this,["controls",""]);
            else invoke(removeAttribute,this,["controls"]);
        }
    }
    class HTMLVideoElement extends HTMLMediaElement {
        constructor(token,id) {
            super(token,"video",id);
        }
        get poster() { return mediaURL(this,"poster"); }
        set poster(value) { invoke(setAttribute,this,["poster",tokenString(value)]); }
        get width() { return imageDimension(state(this).attrs.width); }
        set width(value) { invoke(setAttribute,this,["width",value>>>0]); }
        get height() { return imageDimension(state(this).attrs.height); }
        set height(value) { invoke(setAttribute,this,["height",value>>>0]); }
    }
    class HTMLAudioElement extends HTMLMediaElement {
        constructor(token,id) {
            super(token,"audio",id);
        }
    }
    function Audio(src=undefined) {
        if (!new.target) throw new TypeError("Expected new Audio()");
        const sound=new HTMLAudioElement(inputToken);
        invoke(setAttribute,sound,["preload","auto"]);
        if (src!==undefined) invoke(setAttribute,sound,["src",tokenString(src)]);
        return sound;
    }
    Audio.prototype=HTMLAudioElement.prototype;
    class HTMLSourceElement extends Element {
        constructor(token,id) {
            if (token!==inputToken) throw new TypeError("Illegal constructor");
            super("source",id);
            primordialDefine(state(this),"emptyNotified",{value:false,writable:true});
        }
        get src() { return mediaURL(this,"src"); }
        set src(value) { invoke(setAttribute,this,["src",tokenString(value)]); }
        get media() { return state(this).attrs.media ?? ""; }
        set media(value) { invoke(setAttribute,this,["media",tokenString(value)]); }
        get srcset() { return state(this).attrs.srcset ?? ""; }
        set srcset(value) { invoke(setAttribute,this,["srcset",tokenString(value)]); }
        get sizes() { return state(this).attrs.sizes ?? ""; }
        set sizes(value) { invoke(setAttribute,this,["sizes",tokenString(value)]); }
        get type() { return state(this).attrs.type ?? ""; }
        set type(value) { invoke(setAttribute,this,["type",tokenString(value)]); }
    }
    // The host selects a visible candidate and applies its normal image policy.
    class HTMLImageElement extends Element {
        constructor(token,id) {
            if (token!==inputToken) throw new TypeError("Illegal constructor");
            super("img",id);
        }
        get src() { return mediaURL(this,"src"); }
        set src(value) { invoke(setAttribute,this,["src",tokenString(value)]); }
        get srcset() { return state(this).attrs.srcset ?? ""; }
        set srcset(value) { invoke(setAttribute,this,["srcset",tokenString(value)]); }
        get sizes() { return state(this).attrs.sizes ?? ""; }
        set sizes(value) { invoke(setAttribute,this,["sizes",tokenString(value)]); }
        get fetchPriority() {
            const hint=(state(this).attrs.fetchpriority ?? "").toLowerCase();
            return hint==="high" || hint==="low" ? hint : "auto";
        }
        set fetchPriority(value) { invoke(setAttribute,this,["fetchpriority",tokenString(value)]); }
        get alt() { return state(this).attrs.alt ?? ""; }
        set alt(value) { invoke(setAttribute,this,["alt",tokenString(value)]); }
        get width() { return imageDimension(state(this).attrs.width); }
        set width(value) { invoke(setAttribute,this,["width",value>>>0]); }
        get height() { return imageDimension(state(this).attrs.height); }
        set height(value) { invoke(setAttribute,this,["height",value>>>0]); }
    }
    function imageDimension(value,fallback=0) {
        const n=parseInt(value,10);
        return n>=0 && n<=4294967295 ? n : fallback;
    }
    function Image(width=undefined,height=undefined) {
        if (!new.target) throw new TypeError("Expected new Image()");
        const image=new HTMLImageElement(inputToken);
        if (width!==undefined) image.width=width;
        if (height!==undefined) image.height=height;
        return image;
    }
    Image.prototype=HTMLImageElement.prototype;
    // URL reflection only. A src attribute never authorizes a request or
    // creates a child realm, and no synthetic load event is dispatched.
    class HTMLIFrameElement extends Element {
        constructor(token,id) {
            if (token!==inputToken) throw new TypeError("Illegal constructor");
            super("iframe",id);
        }
        get src() {
            const value=this.getAttribute("src");
            if (value===null) return "";
            try { return new PageURL(value,this.ownerDocument.baseURI).href; }
            catch (_) { return value; }
        }
        set src(value) { this.setAttribute("src",tokenString(value)); }
        get srcdoc() { return this.getAttribute("srcdoc") ?? ""; }
        set srcdoc(value) { this.setAttribute("srcdoc",tokenString(value)); }
        // A child process is deliberately not exposed as a fake synchronous
        // object. Cross-process WindowProxy/Document identity is a separate
        // security boundary; null fails closed until that bridge exists.
        get contentDocument() { return null; }
        get contentWindow() { return null; }
    }
    // URL reflection only. The parser and host remain the sole authorities
    // for fetching and admitting executable source.
    class HTMLScriptElement extends Element {
        constructor(token,id) {
            if (token!==inputToken) throw new TypeError("Illegal constructor");
            super("script",id);
        }
        get src() {
            const value=state(this)?.attrs?.src;
            if (value===undefined) return "";
            try { return new PageURL(value,state(this).owner.baseURI).href; }
            catch (_) { return value; }
        }
        set src(value) { invoke(setAttribute,this,["src",tokenString(value)]); }
    }
    class DialogElement extends Element {
        get open() { return this.hasAttribute("open"); }
        set open(v) { if (v) this.setAttribute("open",""); else this.removeAttribute("open"); }
    }
    class LockedScriptElement extends Element {
        get src() { return mediaURL(this,"src"); }
        set src(_) { rejectString(); }
        get text() { return this.textContent; }
        set text(_) { rejectString(); }
    }
    class SVGElement extends Element {
        constructor(token,tag,id) {
            if (token!==inputToken) throw new TypeError("Illegal constructor");
            super(tag,id);
            state(this).namespace=svgNamespace;
        }
        get ownerSVGElement() {
            for (let n=state(this).parent;n;n=state(n).parent)
                if (state(n).namespace===svgNamespace && state(n).tag==="svg") return n;
            return null;
        }
    }
    function makeElement(tag,id,validate=false,namespace=htmlNamespace) {
        tag=tagInfo(String(tag),validate).local;
        if (tag==="script" && lockParserSinks) return new LockedScriptElement(tag,id);
        if (namespace===svgNamespace) return new SVGElement(inputToken,tag,id);
        if (tag==="canvas") return new HTMLCanvasElement(inputToken,id);
        if (tag==="video") return new HTMLVideoElement(inputToken,id);
        if (tag==="audio") return new HTMLAudioElement(inputToken,id);
        if (tag==="source") return new HTMLSourceElement(inputToken,id);
        if (tag==="img") return new HTMLImageElement(inputToken,id);
        if (tag==="input") return new HTMLInputElement(inputToken,id);
        if (tag==="form") return new HTMLFormElement(inputToken,id);
        if (tag==="iframe") return new HTMLIFrameElement(inputToken,id);
        if (tag==="script") return new HTMLScriptElement(inputToken,id);
        if (tag==="link" || tag==="a" || tag==="area") return new RelationElement(tag,id);
        if (tag==="dialog") return new DialogElement(tag,id);
        return new Element(tag,id);
    }
    const openPopovers=new Set();
    function popoverMode(value) {
        if (value==null) return null;
        const mode=value.toLowerCase();
        return mode==="" || mode==="auto" ? "auto" : mode==="hint" ? "hint" : "manual";
    }
    function dropPopover(n) {
        const s=state(n);
        if (!s.popoverOpen) return;
        openPopovers.delete(n);
        s.popoverOpen=false;
        geometry.invalidate(n);
    }
    function changePopover(n,show,source) {
        const s=state(n), mode=popoverMode(s.attrs.popover);
        if (!mode) throw new DOMException("Missing popover attribute","NotSupportedError");
        if (show===!!s.popoverOpen || s.changingPopover) return !!s.popoverOpen;
        if (!s.connected || s.owner!==document)
            throw new DOMException("Disconnected popover","InvalidStateError");
        if (source!==null && state(source)?.type!==1) throw new TypeError("Expected Element source");
        const oldState=show ? "closed" : "open", newState=show ? "open" : "closed";
        s.changingPopover=true;
        try {
            const event=new ToggleEvent("beforetoggle",{oldState,newState,source,cancelable:show});
            if (!n.dispatchEvent(event) || !s.connected || popoverMode(s.attrs.popover)!==mode)
                return !!s.popoverOpen;
            if (show && mode!=="manual") {
                for (const other of [...openPopovers].reverse()) {
                    const kind=popoverMode(state(other).attrs.popover);
                    if (kind && kind!=="manual" && (mode==="auto" || kind==="hint") &&
                            !other.contains(n) && !(source && other.contains(source)))
                        changePopover(other,false,null);
                }
                if (!s.connected || popoverMode(s.attrs.popover)!==mode) return false;
            }
            if (show) {
                openPopovers.add(n);
                s.popoverOpen=true;
                geometry.invalidate(n);
            } else dropPopover(n);
            // Coalesce changes before the next task. The author sees their
            // own attributes throughout, including while the panel is open.
            const first=s.toggleTask?.first ?? oldState;
            if (s.toggleTask) clearTimeout(s.toggleTask.id);
            const id=setTimeout(()=>{
                s.toggleTask=null;
                n.dispatchEvent(new ToggleEvent("toggle",{oldState:first,newState,source}));
            });
            s.toggleTask={id,first};
            return !!s.popoverOpen;
        } finally { s.changingPopover=false; }
    }
    function popoverButton(n) {
        if (state(n).attrs.popovertarget===undefined) return false;
        if (n.localName==="input") return n.type==="button";
        return n.localName==="button" && (n.getAttribute("type")?.toLowerCase()==="button" || !formOwner(n));
    }
    function inactiveForUser(n) {
        for (;n;n=n.parentElement) {
            if (n.hasAttribute("popover") && !state(n).popoverOpen) return true;
            if (n.hasAttribute("inert") || (n.localName==="dialog" && !n.hasAttribute("open"))) return true;
        }
        return false;
    }
    function editInput(input,value) {
        if (!input || input.localName!=="input" || input.value===value) return;
        input.value=value;
        input.dispatchEvent(new Event("input",{bubbles:true}));
        input.dispatchEvent(new Event("change",{bubbles:true}));
    }
    function activate(n,fromCanvas=false) {
        const previous=mediaUserActivation;
        mediaUserActivation=fromCanvas;
        try { return activateInternal(n,fromCanvas); }
        finally { mediaUserActivation=previous; }
    }
    function activateInternal(n,fromCanvas=false) {
        // A label can be outside an inactive panel. Check again when
        // forwarding native clicks, while preserving scripted .click().
        if (fromCanvas && inactiveForUser(n)) return false;
        const event=new MouseEvent("click",{bubbles:true,cancelable:true,composed:true,
                                            view:globalThis,detail:fromCanvas ? 1 : 0});
        if (!isCheckable(n)) {
            const button=n.closest?.("button,input");
            if (button && popoverButton(button)) {
                if (disabledState(button) || !n.dispatchEvent(event)) return false;
                if (!button.isConnected || !popoverButton(button) || disabledState(button)) return true;
                const panel=document.getElementById(button.getAttribute("popovertarget"));
                if (!panel?.hasAttribute("popover")) return true;
                const action=button.getAttribute("popovertargetaction")?.toLowerCase();
                changePopover(panel,action==="show" || (action!=="hide" && !state(panel).popoverOpen),button);
                return true;
            }
            const label=n.closest?.("label");
            if (!label || n.closest("a,button,input,select,textarea,summary,video,audio")) return n.dispatchEvent(event);
            if (!n.dispatchEvent(event)) return false;
            let control;
            if (label.hasAttribute("for")) control=label.ownerDocument.getElementById(label.getAttribute("for"));
            else for (const child of walk(label)) {
                if (child.localName==="input" && child.type==="hidden") continue;
                if (["input","button","meter","output","progress","select","textarea"].includes(child.localName)) {
                    control=child;
                    break;
                }
            }
            if (isCheckable(control) && control.isConnected && label.isConnected) activate(control,fromCanvas);
            return true;
        }
        const s=state(n);
        if (disabledState(n) || s.activating) return false;
        const radio=n.type==="radio", before=n.checked, mixed=n.indeterminate;
        s.activating=true;
        try {
            s.checked=radio || !before;
            const former=radio && !before ? selectRadio(n) : null;
            if (!radio) s.indeterminate=false;
            if (!n.dispatchEvent(event)) {
                s.checked=before;
                if (!radio) s.indeterminate=mixed;
                else if (former && sameGroup(n,former)) {
                    state(former).checked=true;
                    selectRadio(former);
                }
                return false;
            }
            if (!radio || !before) {
                s.dirtyChecked=true;
                if (s.connected) {
                    n.dispatchEvent(new Event("input",{bubbles:true}));
                    n.dispatchEvent(new Event("change",{bubbles:true}));
                }
            }
            return true;
        } finally { s.activating=false; }
    }
    class DocumentFragment extends Node {
        constructor() { super(11); }
        getElementById(id) {
            id=String(id);
            if (id) for (const n of walk(this)) if (n.id === id) return observeLookup("id",n);
            return observeLookup("id",null);
        }
    }
    const docToken=Symbol();
    class DocumentType extends Node {
        constructor(token) {
            if (token!==docToken) throw new TypeError("Illegal constructor");
            super(10);
        }
        get name() { return "html"; }
        get nodeName() { return this.name; }
        get publicId() { return ""; }
        get systemId() { return ""; }
        get textContent() { return null; }
        set textContent(_) {}
    }
    class DOMImplementation {
        constructor(token) {
            if (token!==docToken) throw new TypeError("Illegal constructor");
        }
        createHTMLDocument(title) {
            // No browsing context, navigation, shared ID index or parser-run scripts.
            const doc=new Document();
            doc.readyState="complete";
            const html=doc.createElement("html"), head=doc.createElement("head");
            doc.append(new DocumentType(docToken),html);
            html.append(head,doc.createElement("body"));
            if (title!==undefined) {
                const node=doc.createElement("title");
                node.appendChild(doc.createTextNode(String(title)));
                head.appendChild(node);
            }
            doc.activeElement=doc.body;
            return doc;
        }
    }
    function createHTMLElement(owner,tag) {
        const n=makeElement(tag,undefined,true);
        state(n).owner=owner;
        if (owner===document) upgradeElement(n,definitions.get(n.localName));
        return n;
    }
    class Document extends Node {
        constructor() {super(9); this.readyState="loading";}
        get implementation() { return state(this).implementation ??= new DOMImplementation(docToken); }
        get images() { return state(this).images ??= liveDescendants(this,n=>n.localName==="img"); }
        get doctype() { return children(this).find(n=>n.nodeType===10) ?? null; }
        get defaultView() { return this===document ? globalThis : null; }
        get location() { return null; }
        get URL() { return state(this).parsedURL ?? "about:blank"; }
        get documentURI() { return this.URL; }
        // The network jar is host-only and navigations omit Referer.
        get referrer() { return ""; }
        get cookie() { return ""; }
        set cookie(value) { tokenString(value); }
        get baseURI() { return this.URL; }
        get contentType() { return "text/html"; }
        get currentScript() { return this===document ? activeScript : null; }
        get nodeName() { return "#document"; }
        get documentElement() { return this.children.find(x=>x.localName==="html") ?? null; }
        get head() { return this.documentElement?.children.find(x=>x.localName==="head") ?? null; }
        get body() { return this.documentElement?.children.find(x=>x.localName==="body") ?? null; }
        get title() { return (this.querySelector("title")?.textContent ?? "").replace(/[\t\n\f\r ]+/g," ").replace(/^ | $/g,""); }
        set title(v) { let t=this.querySelector("title"); if (!t) {t=this.createElement("title"); this.head.appendChild(t);} t.textContent=v; }
        getElementById(id) {
            id=typeof id==="string" ? id : String(id);
            if (this!==document) {
                if (id) for (const n of walk(this)) if (n.id===id) return observeLookup("id",n);
                return observeLookup("id",null);
            }
            const hit=ids.get(id);
            if (hit!==null) return observeLookup("id",hit ?? null,
                hit===undefined ? idHistory(id) : undefined);
            const group=duplicates.get(id);
            // Duplicate IDs resolve in document order, including after a move.
            for (const n of walk(this)) if (group.has(n)) return observeLookup("id",n);
            return observeLookup("id",null,idHistory(id));
        }
        createDocumentFragment() { const n=new DocumentFragment(); state(n).owner=this; return n; }
        createTreeWalker(root,whatToShow=NodeFilter.SHOW_ALL,filter=null) {
            return new TreeWalker(walkerKey,root,whatToShow,filter);
        }
        createEvent(name) {
            if (!arguments.length) throw new TypeError("Expected an event interface");
            let event;
            switch (attributeName(tokenString(name))) {
                case "event": case "events": case "htmlevents": event=new Event(""); break;
                case "customevent": event=new CustomEvent(""); break;
                case "uievent": case "uievents": event=new UIEvent(""); break;
                case "mouseevent": case "mouseevents": event=new MouseEvent(""); break;
                default: throw new DOMException("Unsupported event interface","NotSupportedError");
            }
            uninitializedEvents.add(event);
            return event;
        }
        createElement(tag) {
            if (!arguments.length) throw new TypeError("Expected an element name");
            return createHTMLElement(this,tokenString(tag));
        }
        createElementNS(namespace,qualifiedName) {
            if (arguments.length<2) throw new TypeError("Expected a namespace and element name");
            const ns=namespace==null ? "" : tokenString(namespace);
            const name=tokenString(qualifiedName), colon=name.indexOf(":");
            if (!validElementName.test(name) || colon===0 || name.endsWith(":"))
                throw new DOMException("Invalid element name","InvalidCharacterError");
            const prefix=colon<0 ? null : name.slice(0,colon);
            if ((prefix && !ns) || (prefix==="xml" && ns!=="http://www.w3.org/XML/1998/namespace") ||
                    ((name==="xmlns" || prefix==="xmlns") !== (ns==="http://www.w3.org/2000/xmlns/")))
                throw new DOMException("Invalid namespace","NamespaceError");
            if (ns===svgNamespace && primordialApply(primordialSetHas,svgGeometry,[name])) {
                const n=new SVGElement(inputToken,name);
                state(n).owner=this;
                return n;
            }
            // The snapshot transports unqualified, ASCII-folded HTML names.
            // Never project a foreign or case-sensitive name onto an active HTML tag.
            if (ns!==htmlNamespace || prefix || /[A-Z]/.test(name))
                throw new DOMException("Unsupported element namespace or spelling","NotSupportedError");
            return createHTMLElement(this,name);
        }
        createTextNode(s) {
            if (!arguments.length) throw new TypeError("Expected text");
            const n=new TextNode(tokenString(s));
            state(n).owner=this;
            return n;
        }
        createComment(data) {
            if (!arguments.length) throw new TypeError("Expected a comment");
            const n=new Comment(tokenString(data));
            state(n).owner=this;
            return n;
        }
        createProcessingInstruction(target,data) {
            if (arguments.length<2) throw new TypeError("Expected target and data");
            target=tokenString(target);
            data=tokenString(data);
            if (!validXMLName(target) || data.includes("?>"))
                throw new DOMException("Invalid processing instruction","InvalidCharacterError");
            const n=new ProcessingInstruction(textToken,target,data);
            state(n).owner=this;
            return n;
        }
        createCDATASection(data) {
            if (!arguments.length) throw new TypeError("Expected data");
            tokenString(data);
            throw new DOMException("CDATA is unavailable in HTML documents","NotSupportedError");
        }
    }
    const parsers=new WeakSet();
    class DOMParser {
        constructor() { parsers.add(this); }
        parseFromString(input,type) {
            if (lockedSinks) rejectString();
            if (!parsers.has(this)) throw new TypeError("Invalid DOMParser receiver");
            if (arguments.length<2) throw new TypeError("Expected markup and content type");
            const source=tokenString(input);
            type=tokenString(type);
            if (type!=="text/html") {
                if (["text/xml","application/xml","application/xhtml+xml","image/svg+xml"].includes(type))
                    throw new DOMException("XML parsing is not supported","NotSupportedError");
                throw new TypeError("Invalid content type");
            }
            if (source.length>65536) throw new RangeError("Document too large");
            const doc=new DOMImplementation(docToken).createHTMLDocument();
            state(doc).parsedURL=loadURL.href;
            const doctype=/^[\t\n\f\r ]*<!doctype[\t\n\f\r ]+html[\t\n\f\r ]*>/i.exec(source);
            if (!doctype) doc.doctype.remove();
            const html=source.slice(doctype?.[0].length ?? 0).replace(/\r\n?/g,"\n").replace(/\0/g,"\ufffd");
            const fragment=textFragment(html,true,true,"",true);
            // Only install a completed parse. On unsupported markup the
            // fragment is one literal text node and has no side effects.
            const body=doc.body, head=doc.head;
            if (fragment.nodeType===3) {
                body.appendChild(fragment);
                return doc;
            }
            let inBody=false;
            function install(parent) {
                for (const node of parent.childNodes) {
                    const name=node.localName;
                    if (name==="html" || name==="head" || name==="body") {
                        const target=name==="html" ? doc.documentElement : name==="head" ? head : body;
                        for (const [key,value] of Object.entries(state(node).attrs))
                            if (!target.hasAttribute(key)) writeAttribute(target,key,value);
                        if (name==="body") inBody=true;
                        install(node);
                    } else if (!inBody && name==="title") head.appendChild(node);
                    else if (inBody || node.nodeType!==3 || /[^\t\n\f\r ]/.test(node.data)) {
                        inBody=true;
                        body.appendChild(node);
                    }
                }
            }
            install(fragment);
            return doc;
        }
    }
    // ParentNode and NonDocumentTypeChildNode have different sets of receivers.
    const parentTraversal=Object.getOwnPropertyDescriptors({
        prepend(...items) {
            if (!items.length) return;
            const parent=state(this);
            if (lockedSinks && parent.tag==="script") rejectString();
            const parts=items.map(x=>x instanceof Node ? x : new TextNode(tokenString(x)));
            for (const part of parts) {
                if (state(part).type===9 || state(part).type===10)
                    throw new DOMException("Invalid child","HierarchyRequestError");
                for (let p=this; p; p=state(p).parent)
                    if (p===part) throw new DOMException("Cycle","HierarchyRequestError");
            }
            if (parent.type===9) {
                const incoming=parts.flatMap(n=>state(n).type===11 ? children(n) : [n]);
                if (!incoming.length) return;
                if (children(this).length || incoming.length!==1 || !element(incoming[0]))
                    throw new DOMException("Invalid document element","HierarchyRequestError");
            }
            if (parts.length===1) {
                this.insertBefore(parts[0],this.firstChild);
                return;
            }
            // Moving existing children can change the insertion point.
            const fragment=new DocumentFragment();
            state(fragment).owner=parent.owner;
            for (const part of parts) fragment.appendChild(part);
            this.insertBefore(fragment,this.firstChild);
        },
        get children() { return children(this).filter(element); },
        get firstElementChild() { return children(this).find(element) ?? null; },
        get lastElementChild() { return children(this).findLast(element) ?? null; },
        get childElementCount() {
            let count=0;
            for (const child of children(this)) if (element(child)) count++;
            return count;
        }
    });
    for (const ctor of [Element,Document,DocumentFragment])
        Object.defineProperties(ctor.prototype,parentTraversal);
    const siblingTraversal=Object.getOwnPropertyDescriptors({
        get previousElementSibling() { return sibling(this,-1,true); },
        get nextElementSibling() { return sibling(this,1,true); }
    });
    for (const ctor of [Element,CharacterData])
        Object.defineProperties(ctor.prototype,siblingTraversal);
    function unpack(row,namespace=htmlNamespace) {
        if(typeof row==="string") return new TextNode(row);
        const [id,tag,attrs,kids]=row;
        if (namespace===htmlNamespace) {
            if (tag==="svg") namespace=svgNamespace;
            if (tag==="math") namespace=mathNamespace;
        }
        const n=makeElement(tag,id,false,namespace);
        if (namespace!==htmlNamespace) state(n).namespace=namespace;
        if (namespace===svgNamespace && (tag==="foreignobject" || tag==="title" || tag==="desc"))
            namespace=htmlNamespace;
        nextId=Math.max(nextId,id+1);
        if (tag==="script") parserScripts.set(id,n);
        for(const [k,v] of Object.entries(attrs)) n.setAttribute(k,v);
        for(const k of kids) (state(n).content ?? n).appendChild(unpack(k,namespace));
        // Collect candidates without spending the actual navigation queue.
        // Connection and srcdoc are only authoritative after the complete
        // parser tree, including template contents, has been reconstructed.
        if (tag==="iframe" && state(n).attrs.src && state(n).attrs.srcdoc==null)
            initialFrames.add(n);
        return n;
    }
    function snapshotFindId(node,id) {
        const kids=children(node);
        for (let i=0;i<kids.length;i++) {
            const child=kids[i], current=state(child);
            if (current.type===1 && current.attrs.id===id) return child;
            const found=snapshotFindId(child,id);
            if (found) return found;
        }
        return null;
    }
    function snapshotPopoverButton(n,s) {
        if (s.attrs.popovertarget===undefined) return false;
        const type=lower(s.attrs.type ?? (s.tag==="button" ? "submit" : "text"));
        if (s.tag==="input") return type==="button";
        if (s.tag!=="button") return false;
        if (type==="button") return true;
        if (s.attrs.form!==undefined) {
            const owner=s.attrs.form ? snapshotFindId(document,s.attrs.form) : null;
            return state(owner)?.tag!=="form";
        }
        for (let parent=s.parent;parent;parent=state(parent).parent)
            if (state(parent).tag==="form") return false;
        return true;
    }
    function packChildren(n) {
        const kids=children(n), packed=wireArray();
        for (let i=0;i<kids.length;i++) {
            const type=state(kids[i]).type;
            if (type===1 || type===3) packed[packed.length]=pack(kids[i]);
        }
        return packed;
    }
    function pack(n) {
        const s=state(n);
        if(s.type===3) return s.data;
        const table=weakGet(listeners,n), clickable=!!(table && mapGet(table,"click")?.length) || dataFunction(n,"onclick");
        // The host serializes form requests from the snapshot. Reflect live
        // checkedness there without modifying the page's [checked] selector.
        const inputType=s.tag==="input" ? lower(s.attrs.type ?? "text") : "";
        const checkable=inputType==="checkbox" || inputType==="radio";
        let attrs=s.attrs;
        if (checkable && !!s.checked!==(s.attrs.checked!==undefined)) {
            attrs=wireRecord();
            for (const key in s.attrs) attrs[key]=s.attrs[key];
            if (s.checked) attrs.checked=""; else delete attrs.checked;
        }
        const packed=packChildren(n);
        let value=null;
        if (s.tag==="input") value=checkable ? s.attrs.value ?? "on" : s.value ?? s.attrs.value ?? "";
        // Keep the live property separate from the attribute used by CSS.
        if ((s.tag==="video" || s.tag==="audio") && !s.namespace && s.muted!==undefined)
            value=s.muted ? "muted" : "audible";
        return wireArray([s.id,s.tag,attrs,packed,clickable || snapshotPopoverButton(n,s),value]);
    }
    // Each realm owns only its live document's entries. State objects never
    // cross into the host or a subsequently loaded document.
    const PageURL=URL;
    function scheduleFrame(node) {
        const s=state(node);
        if (s.namespace || !s.connected || s.owner!==document || !s.attrs.src || s.attrs.srcdoc!=null) {
            pendingFrames.delete(node);
            s.frameURL=undefined;
            return;
        }
        let url;
        try { url=new PageURL(s.attrs.src,document.baseURI).href; }
        catch (_) {
            // The realm's deliberately small URL implementation is not the
            // network authority and may reject a valid IDN. Preserve the raw
            // bounded proposal; the host resolves and validates the final DOM
            // snapshot before any request.
            url=s.attrs.src;
        }
        if (!url || url.length>8192) { pendingFrames.delete(node); s.frameURL=undefined; return; }
        if (url===s.frameURL) { pendingFrames.delete(node); return; }
        if (pendingFrames.has(node) || pendingFrames.size<MAX_FRAME_REQUESTS)
            pendingFrames.set(node,url);
    }
    function takeFrameRequests() {
        const result=[];
        for (const [node,url] of pendingFrames) {
            const s=state(node);
            if (!s.connected || s.owner!==document || s.attrs.src==null) continue;
            let current;
            try { current=new PageURL(s.attrs.src,document.baseURI).href; }
            catch (_) { current=s.attrs.src; }
            if (current!==url || current===s.frameURL) continue;
            s.frameURL=current;
            s.frameRevision=(s.frameRevision ?? 0)+1;
            result.push({node:s.id,generation:s.frameRevision,url:current});
        }
        pendingFrames.clear();
        return result;
    }
    function cloneHistory(value) {
        const seen=new Map();
        let budget=65536, count=0;
        function reject() { throw new DOMException("Unsupported or oversized history state","DataCloneError"); }
        function copy(item, depth) {
            if (++count>2048 || depth>32) reject();
            if (typeof item==="string" && (budget-=item.length)<0) reject();
            if (item===null || ["string","number","boolean","undefined"].includes(typeof item)) return item;
            if (typeof item!=="object") reject();
            if (seen.has(item)) return seen.get(item);
            const array=Array.isArray(item);
            if (array ? item.length>2048 : ![null,Object.prototype].includes(Object.getPrototypeOf(item))) reject();
            const result=array ? new Array(item.length) : {};
            seen.set(item,result);
            for (const key of Object.keys(item)) {
                if ((budget-=key.length)<0) reject();
                Object.defineProperty(result,key,{value:copy(item[key],depth+1),enumerable:true,writable:true,configurable:true});
            }
            return result;
        }
        return copy(value,0);
    }
    class PopStateEvent extends Event {
        constructor(type,options={}) {
            super(type,options);
            this.state=Object.hasOwn(options,"state") ? options.state : null;
        }
    }
    class HashChangeEvent extends Event {
        constructor(type,options={}) {
            super(type,options);
            this.oldURL=tokenString(options.oldURL ?? "");
            this.newURL=tokenString(options.newURL ?? "");
        }
    }
    const documentTasks=[];
    let mediaOrigin;
    const responseBytes=globalThis.__qhBufferBytes;
    const mediaSources=globalThis.__qhMediaSources({
        EventTarget,Event,origin:()=>mediaOrigin,allowed:mediaSelectionAllowed,supported:mediaSupport,
        enqueue(task) {
            if (documentTasks.length>=32) return false;
            documentTasks.push(task);
            return true;
        }
    });
    delete globalThis.__qhMediaSources;
    let replaceLocation, traverseHistory, historyPosition;
    const pointerPath=new Set();
    let captureClickNavigation=false, clickNavigation=null;
    function initHistory(initial, base) {
        loadURL=initial;
        historyURL=undefined;
        // An explicit <base> remains fixed, even if it equals the original URL.
        baseURL=base && (base!==initial.href || document.querySelector("base[href]")) ? base : null;
        // The top-level page has no parent frame. The host checks a proposed
        // replacement and may offer a link without changing the loaded origin.
        function setLocation(value) {
            // Convert exactly once and resolve inside the isolated realm. The
            // host still validates the resulting absolute address before it
            // can become a document navigation.
            const ref=tokenString(value);
            if (ref.length>8192) {
                replaceLocation=undefined;
                if (captureClickNavigation) clickNavigation=null;
                return;
            }
            let parsed, target;
            try {
                parsed=new PageURL(ref,baseURL || loadURL.href);
                target=parsed.href;
            }
            catch (_) {
                // URL support in the isolated runtime is intentionally
                // narrower than the host transport policy. Preserve the
                // bounded spelling for host validation instead of aborting a
                // click listener before it can cancel its native fallback.
                target=ref;
            }
            if (parsed && withoutFragment(target)===withoutFragment(loadURL.href)) {
                replaceLocation=undefined;
                if (captureClickNavigation) clickNavigation=null;
                setFragmentURL(parsed);
                return;
            }
            replaceLocation=target.length<=8192 ? target : undefined;
            if (captureClickNavigation) clickNavigation=replaceLocation ?? null;
        }
        const location={toString:()=>loadURL.href,assign(value) {
            if (!arguments.length) throw new TypeError("Missing address");
            setLocation(value);
        },replace(value) {
            if (!arguments.length) throw new TypeError("Missing address");
            const ref=String(value);
            replaceLocation=ref.length<=8192 ? ref : undefined;
        }};
        for (const key of Object.keys(initial)) {
            const descriptor={get:()=>loadURL[key],enumerable:true};
            if (key==="hash") descriptor.set=setHash;
            if (key==="href") descriptor.set=setLocation;
            Object.defineProperty(location,key,descriptor);
        }
        Object.freeze(location);
        Object.defineProperty(globalThis,"location",{
            get:()=>location,set:setLocation,enumerable:true
        });
        Object.defineProperties(document,{
            location:{get:()=>location,set:setLocation},URL:{get:()=>loadURL.href},documentURI:{get:()=>loadURL.href},
            baseURI:{get:()=>baseURL || loadURL.href}
        });
        let saved=null, position=0, revision=0;
        const entries=[{url:initial,data:null}];
        historyPosition=()=>entries.length===1 ? {} :
            {documentIndex:position,documentLength:entries.length,documentRevision:revision};
        function checkedURL(target) {
            if (initial.protocol!=="https:" || target.protocol!=="https:" ||
                    target.hostname!==initial.hostname || target.port!==initial.port || target.href.length>8192)
                throw new DOMException("History must stay on the loaded origin","SecurityError");
            return {...initial,href:target.href,pathname:target.pathname,search:target.search,hash:target.hash};
        }
        function quota() {
            throw new DOMException("Same-document history limit reached","QuotaExceededError");
        }
        function push(url,data) {
            if (position>=31 || revision>=0x7fffffff) quota();
            entries[position].scroll=geometry.y;
            position++;
            entries.length=position;
            entries.push({url,data});
            revision++;
        }
        function change(data,unused,url,append) {
            tokenString(unused); // The title is converted even though it is ignored.
            const ref=url==null ? "" : tokenString(url);
            // Never expose the copy retained for future traversals to script.
            const snapshot=cloneHistory(data), next=cloneHistory(snapshot);
            let target=loadURL;
            if (ref) {
                try {
                    if (ref.length>8192) throw new TypeError();
                    target=new PageURL(ref,baseURL || loadURL.href);
                } catch (_) {
                    throw new DOMException("Invalid history URL","SecurityError");
                }
            }
            target=checkedURL(target);
            if (append) push(target,snapshot);
            else entries[position]={url:target,data:snapshot};
            saved=next;
            loadURL=target;
            if (append || ref) historyURL=target.href;
        }
        function hashChange(oldURL,newURL) {
            globalThis.dispatchEvent(new HashChangeEvent("hashchange",{oldURL,newURL}));
        }
        function fragment(url) {
            const i=primordialApply(primordialIndexOf,url,["#"]);
            return i===-1 ? null : primordialApply(primordialSlice,url,[i+1]);
        }
        function withoutFragment(url) {
            const i=primordialApply(primordialIndexOf,url,["#"]);
            return i===-1 ? url : primordialApply(primordialSlice,url,[0,i]);
        }
        function setHash(value) {
            const ref=tokenString(value);
            if (ref.length>8192) throw new DOMException("Invalid fragment","SecurityError");
            const target=new PageURL(loadURL.href);
            // Location.hash keeps an empty fragment, unlike URL.hash.
            target.hash=ref || "#";
            setFragmentURL(target);
        }
        function setFragmentURL(target) {
            const next=checkedURL(target), oldURL=loadURL.href;
            if (next.href===oldURL) return;
            if (documentTasks.length>=32) quota();
            push(next,null);
            loadURL=next;
            historyURL=next.href;
            saved=null;
            documentTasks.push(()=>hashChange(oldURL,next.href));
            let id=next.hash.slice(1);
            try { id=decodeURIComponent(id); } catch (_) {}
            if (!id) scroll(0,false);
            else document.getElementById(id)?.scrollIntoView();
            globalThis.dispatchEvent(new PopStateEvent("popstate",{state:null}));
        }
        traverseHistory=delta=>{
            const index=position+delta;
            if (!Number.isInteger(index) || !delta || index<0 || index>=entries.length) return false;
            const oldURL=loadURL.href, entry=entries[index];
            const restored=cloneHistory(entry.data);
            entries[position].scroll=geometry.y;
            position=index;
            saved=restored;
            loadURL=entry.url;
            const newURL=historyURL=entry.url.href;
            globalThis.dispatchEvent(new PopStateEvent("popstate",{state:saved}));
            if (entry.scroll!==undefined && entry===entries[position]) scroll(entry.scroll,false);
            if (fragment(oldURL)!==fragment(newURL))
                hashChange(oldURL,newURL);
            return true;
        };
        function go(delta) {
            // Do not synthesize a reload or leave this document for out-of-range requests.
            if (!delta || Math.abs(delta)>=32) return;
            if (documentTasks.length>=32) quota();
            documentTasks.push(()=>traverseHistory(delta));
        }
        const history={
            get state() { return saved; },
            get length() { return entries.length; },
            back() { go(-1); },
            forward() { go(1); },
            go(delta=0) { go(delta|0); },
            pushState(data,unused,url=null) {
                if (arguments.length<2) throw new TypeError("Missing history arguments");
                change(data,unused,url,true);
            },
            replaceState(data,unused,url=null) {
                if (arguments.length<2) throw new TypeError("Missing history arguments");
                change(data,unused,url,false);
            }
        };
        Object.assign(globalThis,{PopStateEvent,HashChangeEvent});
        Object.defineProperty(globalThis,"history",{value:history,enumerable:true});
    }
    let baseURL, nextRequest=0;
    const outgoing=[], pending=new Map(), requestState=new WeakMap(), responseState=new WeakMap();
    const responseHeaderState=new WeakMap();
    function absoluteURL(ref) {
        if (/^[A-Za-z][A-Za-z0-9+.-]*:/.test(ref)) return ref;
        if (ref.startsWith("//")) return loadURL.protocol+ref;
        const base=baseURL || loadURL.href;
        if (!ref) return base.split("#")[0];
        if (ref.startsWith("#")) return base.split("#")[0]+ref;
        if (ref.startsWith("?")) return base.split(/[?#]/)[0]+ref;
        const match=/^(https?:\/\/[^/?#]+)([^?#]*)/i.exec(base);
        if (!match) throw new TypeError("Invalid base URL");
        const split=ref.search(/[?#]/);
        const path=split<0 ? ref : ref.slice(0,split), suffix=split<0 ? "" : ref.slice(split);
        const joined=path.startsWith("/") ? path : (match[2] || "/").replace(/[^/]*$/,"")+path;
        const segments=[];
        for (const part of joined.slice(1).split("/")) {
            if (part==="..") segments.pop();
            else if (part!==".") segments.push(part);
        }
        if (joined.endsWith("/.") || joined.endsWith("/..")) segments.push("");
        return match[1]+"/"+segments.join("/")+suffix;
    }
    const base64Alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    function btoa(value) {
        const input=String(value);
        if (input.length>65536) throw new DOMException("String is too large","QuotaExceededError");
        let output="";
        for (let i=0;i<input.length;i+=3) {
            const a=input.charCodeAt(i), hasB=i+1<input.length, hasC=i+2<input.length;
            const b=hasB ? input.charCodeAt(i+1) : 0, c=hasC ? input.charCodeAt(i+2) : 0;
            if (a>255 || b>255 || c>255)
                throw new DOMException("String contains an invalid character","InvalidCharacterError");
            output += base64Alphabet[a>>2]+base64Alphabet[(a&3)<<4|b>>4]+
                (hasB ? base64Alphabet[(b&15)<<2|c>>6] : "=")+
                (hasC ? base64Alphabet[c&63] : "=");
        }
        return output;
    }
    function atob(value) {
        const input=String(value).replace(/[\t\n\f\r ]/g,"");
        if (input.length>87384 || input.length%4===1 || /[^A-Za-z0-9+/=]/.test(input))
            throw new DOMException("Invalid base64 data","InvalidCharacterError");
        const padding=input.endsWith("==") ? 2 : input.endsWith("=") ? 1 : 0;
        if (padding && input.length%4 || input.slice(0,input.length-padding).includes("="))
            throw new DOMException("Invalid base64 data","InvalidCharacterError");
        const core=input.slice(0,input.length-padding), remainder=core.length%4;
        if (remainder===1) throw new DOMException("Invalid base64 data","InvalidCharacterError");
        let output="", bits=0, count=0;
        for (const character of core) {
            bits=bits<<6|base64Alphabet.indexOf(character); count+=6;
            if (count>=8) { count-=8; output+=String.fromCharCode(bits>>count&255); }
        }
        if (output.length>65536) throw new DOMException("String is too large","QuotaExceededError");
        return output;
    }
    // Only three bounded author headers cross the realm boundary. The host
    // validates them again and always builds Origin, Cookie and wire framing.
    const serializeParams = URLSearchParams.prototype.toString;
    function authorHeaders(value, previous=[]) {
        if (value === undefined) return previous.map(pair=>pair.slice());
        if (!value || typeof value !== "object") throw new TypeError("Invalid headers");
        const entries=Array.isArray(value) ? value : Object.entries(value);
        if (entries.length>3) throw new TypeError("Too many request headers");
        const result=[], seen=new Set();
        let size=0;
        for (const pair of entries) {
            if (!Array.isArray(pair) || pair.length!==2) throw new TypeError("Invalid request header");
            const name=String(pair[0]).toLowerCase();
            let field=String(pair[1]).trim();
            if (!/^(accept|authorization|content-type|x-(?:[a-z0-9]{1,32}-)?api-key)$/.test(name) || seen.has(name) ||
                /[\0-\x1f\x7f]/.test(field) || field.length>2048)
                throw new TypeError("Unsupported request header");
            if (name==="content-type" && (field.length>128 ||
                !/^(?:application\/(?:json|x-www-form-urlencoded)|text\/plain)(?:[ \t]*;[ \t]*charset=utf-8)?$/i.test(field)))
                throw new TypeError("Unsupported content type");
            if (name==="content-type") {
                const charset=/;[ \t]*charset=utf-8$/i.test(field);
                field=field.split(";",1)[0].toLowerCase()+(charset ? ";charset=UTF-8" : "");
            }
            size += name.length+field.length;
            if (size>4096) throw new TypeError("Request headers are too large");
            seen.add(name); result.push([name,field]);
        }
        return result;
    }
    function headerValue(headers,name) {
        return headers.find(pair=>pair[0]===name)?.[1];
    }
    function requestBody(method, value, headers, previous) {
        if (method==="GET") {
            if (value != null || previous != null) throw new TypeError("GET cannot have a body");
            return null;
        }
        if (value == null) return previous ?? null;
        let body, type=headerValue(headers,"content-type") || "";
        if (value instanceof URLSearchParams) {
            if (type && !/^application\/x-www-form-urlencoded(?:[ \t]*;[ \t]*charset=utf-8)?$/i.test(type))
                throw new TypeError("Parameters require a form content type");
            body=serializeParams.call(value);
            if (!type) headers.push(["content-type","application/x-www-form-urlencoded;charset=UTF-8"]);
        } else if (typeof value === "string" && type) {
            body=value;
        } else {
            throw new TypeError("Unsupported request body");
        }
        if (body.length>65536) throw new TypeError("Request body is too large");
        if (/^application\/x-www-form-urlencoded/i.test(headerValue(headers,"content-type") || "") &&
            /[^a-zA-Z0-9*_.%+&=-]|%(?![\da-fA-F]{2})/.test(body))
            throw new TypeError("Invalid form body");
        return body;
    }
    class Request {
        constructor(input, options={}) {
            if (Object.keys(options).some(k=>!["method","credentials","mode","body","headers","signal"].includes(k)))
                throw new TypeError("Unsupported fetch option");
            const old=requestState.get(input);
            const signal=options.signal;
            const source=signal===undefined ? old?.source : signal===null ? null : signalState(signal);
            const method=String(options.method ?? old?.method ?? "GET").toUpperCase();
            const credentials=options.credentials ?? old?.credentials ?? "same-origin";
            const mode=options.mode ?? old?.mode ?? "cors";
            if (!["GET","POST"].includes(method) || !["omit","same-origin","include"].includes(credentials) ||
                !["cors","same-origin"].includes(mode)) throw new TypeError("Unsupported request");
            const value=options.body, headers=authorHeaders(options.headers,old?.headers);
            const transfer=old?.body != null && value == null;
            if (transfer && old.used) throw new TypeError("Request body already used");
            const url=old?.url ?? absoluteURL(String(input));
            const body=requestBody(method,value,headers,old?.body);
            if (transfer) old.used=true;
            requestState.set(this,{url,method,credentials,mode,headers,body,source,signal:null,used:false});
        }
        get signal() {
            // A Request has its own signal. Avoid retaining unobserved signal
            // copies for the temporary Request that fetch creates internally.
            const r=requestState.get(this);
            return r.signal ??= dependentSignal(r.source ? [r.source] : []);
        }
        get bodyUsed() { return requestState.get(this).used; }
        get url() { return requestState.get(this).url; }
        get method() { return requestState.get(this).method; }
        get credentials() { return requestState.get(this).credentials; }
        get mode() { return requestState.get(this).mode; }
    }
    function canonicalContentType(value) {
        const type=String(value ?? "").toLowerCase();
        return type.length<=127 && /^[!#$%&'*+.^_`|~0-9a-z-]+\/[!#$%&'*+.^_`|~0-9a-z-]+$/.test(type)
            ? type : "";
    }
    class ResponseHeaders {
        constructor(contentType="") {
            responseHeaderState.set(this,canonicalContentType(contentType));
            Object.freeze(this);
        }
        get(name) {
            const type=responseHeaderState.get(this);
            if (type===undefined) throw new TypeError("Illegal response headers receiver");
            return String(name).toLowerCase()==="content-type" && type ? type : null;
        }
        has(name) { return this.get(name)!==null; }
    }
    const encodeResponse=bind(TextEncoder.prototype.encode,new TextEncoder());
    const Bytes=Uint8Array, BufferType=ArrayBuffer, isView=ArrayBuffer.isView;
    const decodeResponse=Bytes.fromBase64;
    const decodeUTF8=globalThis.__qhDecodeUTF8;
    delete globalThis.__qhDecodeUTF8;
    function copyBody(body) {
        if (typeof body==="string") return body;
        if (isView(body)) body=responseBytes(body);
        else if (body instanceof BufferType) body=new Bytes(body);
        else return String(body ?? "");
        return new Bytes(body);
    }
    function availableResponse(receiver) {
        const state=weakGet(responseState,receiver);
        if (!state || state.used || state.locked) throw new TypeError("Response body unavailable");
        return state;
    }
    function takeBody(state,binary) {
        state.used=!state.absent;
        const {body,body64}=state;
        if (state.absent) return binary ? new Bytes() : "";
        state.body=state.body64=null;
        if (binary && body64!=null) return decodeResponse(body64);
        if (body===null) throw new TypeError("Response text exceeds budget");
        if (typeof body!=="string") return binary ? body : decodeUTF8(body).replace(/^\uFEFF/,"");
        return binary ? encodeResponse(body) : body;
    }
    function consumeResponse(receiver,binary) {
        const state=availableResponse(receiver);
        state.locked=!state.absent;
        return takeBody(state,binary);
    }
    function discardBody(state) {
        state.used=true;
        state.body=state.body64=null;
    }

    // Fetch supplies one complete, budget-checked reply. Expose one byte chunk
    // without borrowing from the network again or decoding it as text.
    const bodyToken={};
    class ReadableStreamDefaultReader {
        #state; #closed; #resolve; #reject;
        constructor(token,state) {
            if (token!==bodyToken) throw new TypeError("Illegal constructor");
            this.#state=state;
            this.#closed=new Promise((resolve,reject)=>{this.#resolve=resolve;this.#reject=reject;});
            if (state.used) this.#resolve();
        }
        get closed() { return this.#closed; }
        async read() {
            const s=this.#state;
            if (!s) throw new TypeError("Released reader");
            const bytes=s.used ? null : takeBody(s,true);
            this.#resolve();
            return bytes?.length ? {value:bytes,done:false} : {value:undefined,done:true};
        }
        async cancel() {
            if (!this.#state) throw new TypeError("Released reader");
            discardBody(this.#state);
            this.#resolve();
        }
        releaseLock() {
            const s=this.#state;
            if (!s) return;
            this.#state=null;
            s.locked=false;
            const error=new TypeError("Released reader");
            if (s.used) this.#closed=Promise.reject(error);
            else this.#reject(error);
            this.#closed.catch(()=>{});
        }
    }
    class ReadableStream {
        #state;
        constructor(token,state) {
            if (token!==bodyToken) throw new TypeError("Illegal constructor");
            this.#state=state;
        }
        get locked() { return this.#state.stream!==this || this.#state.locked; }
        getReader(options) {
            if (options?.mode!==undefined) throw new TypeError("Expected default reader");
            const s=this.#state;
            if (s.stream!==this || s.locked) throw new TypeError("Locked stream");
            s.locked=true;
            return new ReadableStreamDefaultReader(bodyToken,s);
        }
        async cancel() {
            const s=this.#state;
            if (s.stream!==this || s.locked) throw new TypeError("Locked stream");
            discardBody(s);
        }
        values(options={}) {
            // Validate the built-in receiver before reading any option getter or
            // dispatching through a page-supplied getReader property.
            const state=this.#state;
            if (state.stream!==this) throw new TypeError("Illegal ReadableStream receiver");
            const preventCancel=Boolean(options?.preventCancel), reader=this.getReader();
            let finished=false;
            const release=()=>{
                if (finished) return;
                finished=true;
                reader.releaseLock();
            };
            const iterator={
                async next() {
                    if (finished) return {value:undefined,done:true};
                    try {
                        const result=await reader.read();
                        if (result.done) release();
                        return result;
                    } catch (error) {
                        release();
                        throw error;
                    }
                },
                async return(value) {
                    if (!finished) {
                        try { if (!preventCancel) await reader.cancel(); }
                        finally { release(); }
                    }
                    return {value,done:true};
                },
                [Symbol.asyncIterator]() { return this; }
            };
            return iterator;
        }
        [Symbol.asyncIterator]() { return this.values(); }
    }
    class Response {
        constructor(body=null, init={}) {
            const status=Number(init.status ?? 200);
            if (!Number.isInteger(status) || status<200 || status>599) throw new RangeError("Invalid status");
            responseState.set(this,{body:copyBody(body),body64:null,used:false,absent:body==null,
                stream:null,locked:false,status,url:"",redirected:false,
                headers:new ResponseHeaders()});
        }
        get status() { return responseState.get(this).status; }
        get ok() { return this.status>=200 && this.status<300; }
        get url() { return responseState.get(this).url; }
        get redirected() { return responseState.get(this).redirected; }
        get headers() { return responseState.get(this).headers; }
        get bodyUsed() { return responseState.get(this).used; }
        get body() {
            const s=weakGet(responseState,this);
            return s.absent ? null : s.stream ??= new ReadableStream(bodyToken,s);
        }
        clone() {
            const state=availableResponse(this);
            const copy=new Response(state.body,{status:state.status});
            const target=weakGet(responseState,copy);
            state.stream=null;
            target.absent=state.absent;
            // Binary replies may exceed the text budget even when the bytes fit.
            if (state.body===null) target.body=null;
            target.body64=state.body64;
            target.url=state.url;
            target.redirected=state.redirected;
            target.headers=new ResponseHeaders(weakGet(responseHeaderState,state.headers));
            return copy;
        }
        async text() { return consumeResponse(this,false); }
        async arrayBuffer() { return consumeResponse(this,true).buffer; }
        async bytes() { return consumeResponse(this,true); }
        async json() { return JSON.parse(await this.text()); }
    }
    function fetch(input, options) {
        return new Promise((resolve,reject)=>{
            const r=requestState.get(new Request(input,options));
            if (r.source?.aborted) { reject(r.source.reason); return; }
            if (nextRequest>=16) throw new TypeError("Document fetch limit reached");
            const id=++nextRequest;
            const request={id,url:r.url,credentials:r.credentials,mode:r.mode,headers:r.headers,
                method:r.method,body:r.body};
            const detach=r.source && onAbort(r.source,reason=>{
                // Once the host has taken a batch we can only ignore late
                // replies. Never reuse an ID or refund the document limit.
                pending.delete(id);
                const index=outgoing.indexOf(request);
                if (index>=0) outgoing.splice(index,1);
                reject(reason);
            });
            pending.set(id,{resolve,reject,detach});
            outgoing.push(request);
        });
    }
    const xhrState=new WeakMap();
    function xhr(receiver) {
        const state=xhrState.get(receiver);
        if (!state) throw new TypeError("Illegal XMLHttpRequest receiver");
        return state;
    }
    function xhrEvent(receiver,type) {
        xhr(receiver);
        const event=new Event(type);
        try { receiver.dispatchEvent(event); }
        catch (error) { callbackFailed("xhr",error); }
    }
    function xhrReady(receiver,value) {
        xhr(receiver).readyState=value;
        xhrEvent(receiver,"readystatechange");
    }
    function xhrCurrent(state,generation,controller,active=true) {
        return state.generation===generation && state.controller===controller && (!active || state.sent);
    }
    class XMLHttpRequest extends EventTarget {
        constructor() {
            super();
            xhrState.set(this,{readyState:0,method:"",url:"",headers:new Map(),sent:false,
                controller:null,status:0,statusText:"",responseURL:"",responseType:"",
                responseText:"",response:null,responseContentType:"",withCredentials:false,generation:0});
            this.onreadystatechange=this.onload=this.onerror=this.onabort=this.onloadend=null;
        }
        open(method,url,async=true,user=null,password=null) {
            const state=xhr(this), verb=String(method).toUpperCase();
            if (!Boolean(async) || user!=null || password!=null || !["GET","POST"].includes(verb))
                throw new DOMException("Unsupported XMLHttpRequest","NotSupportedError");
            state.generation++;
            if (state.sent) state.controller.abort();
            state.method=verb; state.url=String(url); state.headers.clear(); state.sent=false;
            state.controller=null; state.status=0; state.statusText=""; state.responseURL="";
            state.responseText=""; state.response=null; state.responseContentType="";
            xhrReady(this,1);
        }
        setRequestHeader(name,value) {
            const state=xhr(this);
            if (state.readyState!==1 || state.sent) throw new DOMException("Request is not open","InvalidStateError");
            const pair=authorHeaders([[name,value]])[0];
            if (!state.headers.has(pair[0]) && state.headers.size>=3)
                throw new DOMException("Too many request headers","QuotaExceededError");
            state.headers.set(pair[0],pair[1]);
        }
        send(body=null) {
            const state=xhr(this);
            if (state.readyState!==1 || state.sent) throw new DOMException("Request is not open","InvalidStateError");
            if (state.method==="GET" && body!=null) throw new TypeError("GET cannot have a body");
            state.sent=true; state.controller=new AbortController();
            const controller=state.controller, generation=++state.generation;
            const headers=Array.from(state.headers), options={method:state.method,headers,
                credentials:state.withCredentials ? "include" : "same-origin",mode:"cors",
                signal:controller.signal};
            if (body!=null) options.body=body;
            fetch(state.url,options).then(async response=>{
                if (!xhrCurrent(state,generation,controller)) return;
                state.status=response.status; state.responseURL=response.url;
                state.responseContentType=response.headers.get("content-type") || "";
                xhrReady(this,2);
                if (!xhrCurrent(state,generation,controller)) return;
                xhrReady(this,3);
                if (!xhrCurrent(state,generation,controller)) return;
                const binary=state.responseType==="arraybuffer";
                const data=binary ? await response.arrayBuffer() : await response.text();
                if (!xhrCurrent(state,generation,controller)) return;
                state.responseText=binary ? "" : data;
                try { state.response=state.responseType==="json" ? JSON.parse(data) : data; }
                catch (_) { state.response=null; }
                state.sent=false; xhrReady(this,4);
                if (!xhrCurrent(state,generation,controller,false)) return;
                xhrEvent(this,"load");
                if (xhrCurrent(state,generation,controller,false)) xhrEvent(this,"loadend");
            }).catch(error=>{
                if (!xhrCurrent(state,generation,controller)) return;
                state.sent=false; state.status=0; state.responseURL=""; state.responseText=""; state.response=null;
                state.responseContentType="";
                xhrReady(this,4);
                if (!xhrCurrent(state,generation,controller,false)) return;
                xhrEvent(this,"error");
                if (xhrCurrent(state,generation,controller,false)) xhrEvent(this,"loadend");
            });
        }
        abort() {
            const state=xhr(this);
            if (!state.sent) return;
            const controller=state.controller, generation=++state.generation;
            state.sent=false; controller.abort(); state.status=0; state.statusText="";
            state.responseURL=""; state.responseText=""; state.response=null; state.responseContentType="";
            xhrReady(this,4);
            if (state.generation===generation) xhrEvent(this,"abort");
            if (state.generation===generation) xhrEvent(this,"loadend");
        }
        get readyState() { return xhr(this).readyState; }
        get status() { return xhr(this).status; }
        get statusText() { return xhr(this).statusText; }
        get responseURL() { return xhr(this).responseURL; }
        get response() { return xhr(this).response; }
        get responseText() {
            const state=xhr(this);
            if (state.responseType && state.responseType!=="text")
                throw new DOMException("Response is not text","InvalidStateError");
            return state.responseText;
        }
        get responseType() { return xhr(this).responseType; }
        set responseType(value) {
            const state=xhr(this), type=String(value);
            if (!["","text","json","arraybuffer"].includes(type) || state.sent)
                throw new DOMException("Unsupported response type","InvalidStateError");
            state.responseType=type;
        }
        get withCredentials() { return xhr(this).withCredentials; }
        set withCredentials(value) {
            const state=xhr(this);
            if (state.sent) throw new DOMException("Request already sent","InvalidStateError");
            state.withCredentials=Boolean(value);
        }
        getResponseHeader(name) {
            const state=xhr(this);
            if (state.readyState<2) return null;
            return String(name).toLowerCase()==="content-type" && state.responseContentType
                ? state.responseContentType : null;
        }
        getAllResponseHeaders() {
            const state=xhr(this);
            return state.readyState>=2 && state.responseContentType
                ? "content-type: "+state.responseContentType+"\r\n" : "";
        }
    }
    for (const [name,value] of Object.entries({UNSENT:0,OPENED:1,HEADERS_RECEIVED:2,LOADING:3,DONE:4})) {
        Object.defineProperty(XMLHttpRequest,name,{value});
        Object.defineProperty(XMLHttpRequest.prototype,name,{value});
    }
    // There is no background event loop. Give each host update at most two
    // rendering opportunities, including callbacks posted by fetch responses.
    // Remaining callbacks wait for a later input or resize in this same realm.
    const frames=Object.create(null), frameKeys=Object.keys, invoke=Reflect.apply;
    // The isolated process installs a private monotonic clock before
    // bootstrap. Only the standalone source-only unit harness lacks it.
    const clock=globalThis.__qhClock ?? Date.now, takeRequests=outgoing.splice.bind(outgoing,0);
    delete globalThis.__qhClock;
    let originTime=clock(), epoch=Date.now();
    let nextFrame=0, frameCount=0, frameTime=0, framesLeft=2;
    function elapsedTime() {
        const elapsed=clock()-originTime;
        // Two frames can run in one clock tick. No measurement should
        // precede the timestamp passed into the current callback.
        return elapsed<frameTime ? frameTime : elapsed;
    }
    // This timeline only covers user-created entries in the current realm.
    // Keep private values for sorting and resolving marks even if a page
    // shadows a getter on one of the public wrappers.
    const timingData=new WeakMap(), timingToken=Symbol(), lastMark=new Map();
    const timingEntries=[];
    let timingUnits=0;
    const legacyTiming=new Set(("navigationStart unloadEventStart unloadEventEnd redirectStart redirectEnd "+
        "fetchStart domainLookupStart domainLookupEnd connectStart connectEnd secureConnectionStart "+
        "requestStart responseStart responseEnd domLoading domInteractive domContentLoadedEventStart "+
        "domContentLoadedEventEnd domComplete loadEventStart loadEventEnd").split(" "));
    const legacyValues=Object.create(null);
    for (const name of legacyTiming) legacyValues[name]=0;
    let legacyTimeline;
    function timingName(value) {
        const name=tokenString(value);
        if (name.length>8192) throw new DOMException("Timing name too long","QuotaExceededError");
        return name;
    }
    function timestamp(value) {
        const t=+value;
        if (!Number.isFinite(t) || t<0) throw new TypeError("Invalid timestamp");
        return t;
    }
    function endpoint(value) {
        if (typeof value==="number") return timestamp(value);
        const name=tokenString(value);
        if (name==="navigationStart") return 0;
        if (legacyTiming.has(name)) throw new DOMException("Unavailable navigation timing","InvalidAccessError");
        if (!lastMark.has(name)) throw new DOMException("Unknown performance mark","SyntaxError");
        return lastMark.get(name);
    }
    class PerformanceEntry {
        constructor(token=undefined,name,entryType,startTime,duration,detail) {
            if (token!==timingToken) throw new TypeError("Illegal constructor");
            // Use the same bounded data clone as history. Retain no page
            // object, callback or live DOM node in a timeline record.
            timingData.set(this,{name,entryType,startTime,duration,detail:cloneHistory(detail ?? null)});
        }
        get name() { return timingData.get(this).name; }
        get entryType() { return timingData.get(this).entryType; }
        get startTime() { return timingData.get(this).startTime; }
        get duration() { return timingData.get(this).duration; }
        toJSON() {
            const {name,entryType,startTime,duration}=timingData.get(this);
            return {name,entryType,startTime,duration};
        }
    }
    class PerformanceMark extends PerformanceEntry {
        constructor(name,options={}) {
            if (!arguments.length || (options!==null && !["object","function"].includes(typeof options)))
                throw new TypeError("Expected a mark name and optional dictionary");
            name=timingName(name);
            if (legacyTiming.has(name)) throw new DOMException("Reserved performance mark","SyntaxError");
            const detail=options?.detail, start=options?.startTime;
            super(timingToken,name,"mark",start===undefined ? elapsedTime() : timestamp(start),0,detail);
        }
        get detail() {
            const data=timingData.get(this);
            if (data?.entryType!=="mark") throw new TypeError("Illegal invocation");
            return data.detail;
        }
    }
    class PerformanceMeasure extends PerformanceEntry {
        constructor(token=undefined,name,start,duration,detail) { super(token,name,"measure",start,duration,detail); }
        get detail() {
            const data=timingData.get(this);
            if (data?.entryType!=="measure") throw new TypeError("Illegal invocation");
            return data.detail;
        }
    }
    class PerformanceTiming {
        constructor() { throw new TypeError("Illegal constructor"); }
        toJSON() {
            if (this!==legacyTimeline) throw new TypeError("Illegal invocation");
            const result={};
            for (const name of legacyTiming) result[name]=legacyValues[name];
            return result;
        }
    }
    for (const name of legacyTiming) Object.defineProperty(PerformanceTiming.prototype,name,{
        enumerable:true,configurable:true,
        get() {
            if (this!==legacyTimeline) throw new TypeError("Illegal invocation");
            return legacyValues[name];
        }
    });
    function timingCost(value,seen) {
        if (typeof value==="string") return value.length+8;
        if (value===null || typeof value!=="object" || seen.has(value)) return 8;
        seen.add(value);
        let cost=64+(Array.isArray(value) ? 4*value.length : 0);
        for (const key of Object.keys(value)) cost+=key.length+16+timingCost(value[key],seen);
        return cost;
    }
    function recordTiming(entry) {
        const data=timingData.get(entry);
        const units=data.name.length+(data.detail===null ? 0 : timingCost(data.detail,new Set()));
        if (timingEntries.length>=8192 || timingUnits+units>1048576)
            throw new DOMException("User timing buffer full","QuotaExceededError");
        data.units=units;
        timingUnits+=units;
        timingEntries.push(entry);
        if (data.entryType==="mark" && data.startTime>=(lastMark.get(data.name) ?? 0))
            lastMark.set(data.name,data.startTime);
        return entry;
    }
    function clearTiming(type,name) {
        if (name!==undefined) name=tokenString(name);
        if (type==="mark") {
            if (name===undefined) lastMark.clear();
            else lastMark.delete(name);
        }
        let retained=0;
        for (const entry of timingEntries) {
            const data=timingData.get(entry);
            if (data.entryType===type && (name===undefined || data.name===name)) timingUnits-=data.units;
            else timingEntries[retained++]=entry;
        }
        timingEntries.length=retained;
    }
    function entriesFor(type,name) {
        if (type!==undefined) type=tokenString(type);
        return timingEntries.filter(entry=>{
            const data=timingData.get(entry);
            return (type===undefined || data.entryType===type) && (name===undefined || data.name===name);
        }).sort((a,b)=>timingData.get(a).startTime-timingData.get(b).startTime);
    }
    class Performance extends EventTarget {
        constructor() { throw new TypeError("Illegal constructor"); }
        get timing() {
            if (this!==timeline) throw new TypeError("Illegal invocation");
            return legacyTimeline;
        }
        get timeOrigin() {
            if (this!==timeline) throw new TypeError("Illegal invocation");
            return epoch;
        }
        now() {
            if (this!==timeline) throw new TypeError("Illegal invocation");
            return elapsedTime();
        }
        mark(name,options=undefined) {
            if (this!==timeline || !arguments.length) throw new TypeError("Invalid mark call");
            return recordTiming(new PerformanceMark(name,options));
        }
        measure(name,options=undefined,endMark=undefined) {
            if (this!==timeline || !arguments.length) throw new TypeError("Invalid measure call");
            name=timingName(name);
            let start,end,duration,detail;
            if (options!=null && (typeof options==="object" || typeof options==="function")) {
                ({detail,duration,end,start}=options);
                if (duration!==undefined) duration=timestamp(duration);
                if (start!==undefined || end!==undefined || duration!==undefined || detail!==undefined) {
                    if (endMark!==undefined || (start===undefined && end===undefined) ||
                        (start!==undefined && end!==undefined && duration!==undefined))
                        throw new TypeError("Invalid measure options");
                }
            } else if (options!=null) start=tokenString(options);
            if (endMark!==undefined) end=tokenString(endMark);
            if (end!==undefined) end=endpoint(end);
            if (start!==undefined) start=endpoint(start);
            if (end===undefined) end=duration===undefined ? elapsedTime() : start+duration;
            if (start===undefined) start=duration===undefined ? 0 : end-duration;
            if (!Number.isFinite(end-start)) throw new TypeError("Invalid duration");
            return recordTiming(new PerformanceMeasure(timingToken,name,start,end-start,detail));
        }
        clearMarks(name=undefined) {
            if (this!==timeline) throw new TypeError("Illegal invocation");
            clearTiming("mark",name);
        }
        clearMeasures(name=undefined) {
            if (this!==timeline) throw new TypeError("Illegal invocation");
            clearTiming("measure",name);
        }
        getEntries() {
            if (this!==timeline) throw new TypeError("Illegal invocation");
            return entriesFor();
        }
        getEntriesByType(type) {
            if (this!==timeline || !arguments.length) throw new TypeError("Expected an entry type");
            return entriesFor(tokenString(type));
        }
        getEntriesByName(name,type=undefined) {
            if (this!==timeline || !arguments.length) throw new TypeError("Expected an entry name");
            return entriesFor(type,tokenString(name));
        }
        toJSON() {
            if (this!==timeline) throw new TypeError("Illegal invocation");
            return {timeOrigin:epoch};
        }
    }
    const timeline=Object.create(Performance.prototype);
    legacyTimeline=Object.create(PerformanceTiming.prototype);
    for (const ctor of [Performance,PerformanceEntry,PerformanceMark,PerformanceMeasure,PerformanceTiming]) {
        for (const key of Object.getOwnPropertyNames(ctor.prototype))
            if (key!=="constructor") Object.defineProperty(ctor.prototype,key,{enumerable:true});
        Object.defineProperty(ctor.prototype,Symbol.toStringTag,{value:ctor.name,configurable:true});
        Object.defineProperty(globalThis,ctor.name,{value:ctor,writable:true,configurable:true});
    }
    Object.defineProperty(globalThis,"performance",{
        configurable:true,enumerable:true,
        get(){return timeline;},
        set(value){defineData(dataGlobal,"performance",{__proto__:null,value,writable:true,configurable:true,enumerable:true});}
    });
    function requestAnimationFrame(callback) {
        if (typeof callback!=="function") throw new TypeError("Expected a callback");
        if (frameCount>=128 || nextFrame>=0xffffffff)
            throw new DOMException("Frame callback limit reached","QuotaExceededError");
        frames[++nextFrame]=callback;
        frameCount++;
        return nextFrame;
    }
    function cancelAnimationFrame(handle) {
        if (!arguments.length) throw new TypeError("Missing frame handle");
        const id=handle>>>0;
        if (frames[id]) {
            delete frames[id];
            frameCount--;
        }
    }
    // Timers are document-local. Never sleep, start background work or
    // grant a fresh budget when the host only delivers another fetch reply.
    const timers=Object.create(null), timerLimit=32;
    let nextTimer=0, timerCount=0, timersLeft=timerLimit, beforeSearch=0;
    function setTimeout(callback,delay=0,...args) {
        if (typeof callback!=="function") throw new TypeError("Expected a callback");
        const ms=delay|0;
        if (timerCount>=128 || nextTimer>=0x7fffffff)
            throw new DOMException("Timer limit reached","QuotaExceededError");
        // The private clock truncates to whole milliseconds. Count positive
        // delays from the next tick so we never consume a partial first ms.
        // Zero-delay callbacks must remain eligible in this checkpoint.
        timers[++nextTimer]={callback,args,due:clock()+(ms>0 ? ms+1 : 0)};
        timerCount++;
        return nextTimer;
    }
    function clearTimeout(handle=0) {
        const id=handle|0;
        if (timers[id]) {
            delete timers[id];
            timerCount--;
        }
    }
    function dueTimer() {
        // Integer keys are in registration order for equal deadlines.
        const now=clock(), ids=frameKeys(timers);
        let first;
        for (let i=0;i<ids.length;i++) {
            const id=ids[i], due=timers[id].due;
            if (due<=now && (!first || due<timers[first].due)) first=id;
        }
        return first;
    }
    function searchDelay() {
        // Never ask the host to wait for timers predating this search edit.
        // Only the ordinary requests checkpoint can run a callback.
        if (!timersLeft || !timerCount) return null;
        const ids=frameKeys(timers);
        let next;
        for (let i=0;i<ids.length;i++) {
            const id=ids[i];
            if (id>beforeSearch && (next===undefined || timers[id].due<next)) next=timers[id].due;
        }
        if (next===undefined) return null;
        const remaining=next-clock();
        return remaining>0 ? remaining : 0;
    }
    function runCallbacks() {
        // Yield to the same realm after every callback. A single await
        // would interleave the next callback with nested Promise reactions.
        let ids=[], pos=0, measured=false, remaining=timerLimit+2*128;
        function step() {
            // Observer checkpoints share the native continuation allowance.
            if (!remaining--) return takeRequests();
            while (true) {
                while (pos<ids.length) {
                    const id=ids[pos++], callback=frames[id];
                    if (!callback) continue;
                    cancelAnimationFrame(id);
                    try { invoke(callback,globalThis,[frameTime]); }
                    catch (error) { callbackFailed("frame",error); }
                    return step;
                }
                if (!measured && ids.length) {
                    measured=true;
                    if (deliverResizes()) return step;
                }
                // Share the existing callback limit without creating a timer
                // ID that page code could cancel with clearTimeout.
                if (timersLeft && documentTasks.length) {
                    timersLeft--;
                    try { documentTasks.shift()(); }
                    catch (error) { callbackFailed("task",error); }
                    return step;
                }
                const timer=timersLeft && timerCount && dueTimer();
                if (timer) {
                    const {callback,args}=timers[timer];
                    clearTimeout(timer);
                    timersLeft--;
                    try { invoke(callback,globalThis,args); }
                    catch (error) { callbackFailed("timer",error); }
                    return step;
                }
                if (!framesLeft || !frameCount) {
                    if (!measured) {
                        measured=true;
                        if (deliverResizes()) return step;
                    }
                    return takeRequests();
                }
                framesLeft--;
                measured=false;
                const elapsed=clock()-originTime;
                frameTime=elapsed>frameTime ? elapsed : frameTime+1;
                ids=frameKeys(frames);
                pos=0;
            }
        }
        return step();
    }
    // The host chooses the HTTPS origin. The realm only sees two arrays of
    // string pairs. Never include these in DOM snapshots or diagnostics.
    const areas = new WeakMap(), storageToken = {};
    let localArea, sessionArea, storageChanged = false;
    function area(receiver, args, count) {
        const data = areas.get(receiver);
        if (!data || args.length<count) throw new TypeError("Invalid Storage operation");
        return data;
    }
    function writeItem(data, key, value) {
        const previous = data.items.get(key);
        if (previous===value) return;
        // The native bridge requires complete Unicode scalar values.
        if (/[\uD800-\uDFFF]/u.test(key) || /[\uD800-\uDFFF]/u.test(value))
            throw new TypeError("Invalid storage string");
        const size = data.size + value.length + (previous===undefined ? key.length : -previous.length);
        if (size>16384 || (previous===undefined && data.items.size>=128))
            throw new DOMException("Storage limit exceeded","QuotaExceededError");
        data.items.set(key,value);
        data.size = size;
        storageChanged = true;
    }
    function removeItem(data, key) {
        const value = data.items.get(key);
        if (value===undefined) return;
        data.items.delete(key);
        data.size -= key.length+value.length;
        storageChanged = true;
    }
    class Storage {
        constructor(token) {
            if (token!==storageToken) throw new TypeError("Illegal constructor");
        }
        get length() { return area(this,arguments,0).items.size; }
        key(index) {
            const data = area(this,arguments,1);
            index = index>>>0;
            for (const key of data.items.keys()) if (index--===0) return key;
            return null;
        }
        getItem(name) { return area(this,arguments,1).items.get(`${name}`) ?? null; }
        setItem(name,value) { writeItem(area(this,arguments,2),`${name}`,`${value}`); }
        removeItem(name) { removeItem(area(this,arguments,1),`${name}`); }
        clear() {
            const data = area(this,arguments,0);
            if (!data.items.size) return;
            data.items.clear();
            data.size = 0;
            storageChanged = true;
        }
    }
    Object.defineProperty(Storage.prototype,Symbol.toStringTag,{value:"Storage"});
    function createArea(rows) {
        const data = {items:new Map(rows),size:0};
        for (const [k,v] of rows) data.size += k.length+v.length;
        const named = (target,k) => typeof k==="string" && !Reflect.has(target,k) && data.items.has(k);
        const proxy = new Proxy(new Storage(storageToken), {
            get(t,k,r) { return named(t,k) ? data.items.get(k) : Reflect.get(t,k,r); },
            has(t,k) { return Reflect.has(t,k) || data.items.has(k); },
            ownKeys(t) { return [...Reflect.ownKeys(t), ...Array.from(data.items.keys()).filter(k=>named(t,k))]; },
            getOwnPropertyDescriptor(t,k) {
                if (!named(t,k)) return Reflect.getOwnPropertyDescriptor(t,k);
                return {value:data.items.get(k),writable:true,enumerable:true,configurable:true};
            },
            set(t,k,v) {
                if (typeof k!=="string") return Reflect.set(t,k,v);
                writeItem(data,k,`${v}`);
                return true;
            },
            defineProperty(t,k,d) {
                if (typeof k!=="string") return Reflect.defineProperty(t,k,d);
                if (!("value" in d) || d.configurable===false) return false;
                writeItem(data,k,`${d.value}`);
                return true;
            },
            deleteProperty(t,k) {
                if (typeof k!=="string") return Reflect.deleteProperty(t,k);
                removeItem(data,k);
                return true;
            },
            setPrototypeOf() { return false; },
            preventExtensions() { return false; }
        });
        areas.set(proxy,data);
        return proxy;
    }
    Object.assign(globalThis,{requestAnimationFrame,cancelAnimationFrame,setTimeout,clearTimeout,btoa,atob,DOMTokenList,
        HTMLImageElement,Image,HTMLMediaElement,HTMLVideoElement,HTMLAudioElement,Audio,HTMLSourceElement,HTMLCanvasElement,CharacterData,Text:TextNode,
        Comment,ProcessingInstruction,CDATASection,SVGElement});
    class Window extends EventTarget {
        constructor() { throw new TypeError("Illegal constructor"); }
    }
    primordialDefine(Window.prototype,Symbol.toStringTag,{value:"Window",configurable:true});
    primordialDefine(globalThis,"Window",{value:Window,writable:true,configurable:true});
    primordialSetPrototype(globalThis,Window.prototype);
    for (const k of ["addEventListener","removeEventListener","dispatchEvent"])
        globalThis[k]=EventTarget.prototype[k].bind(globalThis);
    Object.assign(globalThis,{window:globalThis,self:globalThis,parent:globalThis,customElements,Node,Element,HTMLElement:Element,HTMLInputElement,HTMLFormElement,HTMLIFrameElement,HTMLScriptElement,Document,DocumentType,DOMImplementation,DOMParser,DocumentFragment,Event,EventTarget,Request,Response,fetch,XMLHttpRequest,
        console:{log(){},warn(){},error(){},info(){},debug(){}},devicePixelRatio:1,navigator:{platform:"",userAgent:"QueensHive/0.4",language:"sv-SE"}});
    primordialDefine(globalThis,"screen",{value:screen,enumerable:true});

    const queries = new Set();
    function matchesWidth(media) {
        return media.toLowerCase().split(",").some(q => q.trim().split(/(?<=[)\s])and\s+/).every(term => {
            term=term.trim();
            if (["screen","only screen","all",""].includes(term)) return true;
            const m = /^\(\s*(min-width:|max-width:|width>=|width<=|width>|width<|width:)([\d.]+)(px|rem|em)\)$/.exec(term.replace(/\s/g,""));
            if (!m) return false;
            const n = Number(m[2])*(m[3]==="px"?1:16);
            return ({"min-width:":viewport>=n,"max-width:":viewport<=n,"width>=":viewport>=n,
                "width<=":viewport<=n,"width>":viewport>n,"width<":viewport<n,"width:":viewport===n})[m[1]];
        }));
    }
    class MediaQueryList extends EventTarget {
        constructor(media) { super(); this.media=String(media); this.previous=this.matches; }
        get matches() { return matchesWidth(this.media); }
        addListener(fn) { this.addEventListener("change",fn); }
        removeListener(fn) { this.removeEventListener("change",fn); }
    }
    function scroll(top,relative) {
        geometry.scroll(top,relative);
        pendingScroll=undefined;
    }
    const scrollTo=(x,y)=>scroll(typeof x==="object" ? x?.top ?? geometry.y : y,false);
    const scrollBy=(x,y)=>scroll(typeof x==="object" ? x?.top ?? 0 : y,true);
    Object.assign(globalThis,{DOMRect:geometry.DOMRect,getComputedStyle:geometry.computed,scrollTo,scroll:scrollTo,scrollBy});
    Object.defineProperties(globalThis,{
        innerWidth:{get:()=>viewport}, innerHeight:{get:()=>viewportHeight},
        scrollX:{get:()=>0}, pageXOffset:{get:()=>0},
        scrollY:{get:()=>geometry.y}, pageYOffset:{get:()=>geometry.y}
    });
    globalThis.matchMedia = media => {
        const query = new MediaQueryList(media);
        if (queries.size<512) queries.add(query);
        return query;
    };
    const dataGlobal=globalThis, defineData=Object.defineProperty;
    return message => {
        switch(message.op) {
        case "data": {
            // Host-validated JSON only. Ignore conflicts without reading a
            // page-defined property or invoking an installed setter.
            if (!restrictedScripts) return false;
            const bindings=message.bindings;
            for (let i=0;i<bindings.length;i++)
                if (bindings[i][0] in dataGlobal) return false;
            for (let i=0;i<bindings.length;i++)
                defineData(dataGlobal,bindings[i][0],{__proto__:null,value:bindings[i][1],
                    writable:true,enumerable:true,configurable:false});
            return true;
        }
        case "timing":
            if (!Number.isSafeInteger(message.epoch) || !Number.isSafeInteger(message.age) ||
                !Number.isSafeInteger(message.responseStart) || !Number.isSafeInteger(message.responseEnd) ||
                message.epoch<=0 || message.age<0 || message.responseStart<0 ||
                message.responseEnd<message.responseStart || message.responseEnd>message.age) return false;
            epoch=message.epoch;
            originTime=clock()-message.age;
            legacyValues.navigationStart=legacyValues.fetchStart=epoch;
            legacyValues.responseStart=epoch+message.responseStart;
            legacyValues.responseEnd=epoch+message.responseEnd;
            legacyValues.domLoading=epoch+message.age;
            return true;
        case "scriptEvent": {
            const node=mapGet(resourceScripts,message.node);
            if (!node || activeScript || typeof message.loaded!=="boolean") return false;
            mapSet(resourceScripts,message.node,null);
            primordialApply(dispatchResource,node,[new Event(message.loaded ? "load" : "error")]);
            return true;
        }
        case "currentScript": {
            if (message.node===null) { activeScript=null; return true; }
            if (!Number.isInteger(message.node) || message.node<=0 || message.node>0x7fffffff ||
                !mapHas(executableScripts,message.node)) return false;
            activeScript=mapGet(executableScripts,message.node);
            return true;
        }
        case "init": {
            if (initialized) return false;
            initialized=true;
            restrictedScripts=message.restricted===true;
            topLevelMedia=!restrictedScripts && !message.framed && message.location.protocol==="https:";
            activeScript=null;
            lockParserSinks=message.lockSinks===true;
            if (lockParserSinks && (!restrictedScripts || message.framed)) rejectString();
            document = new Document(); globalThis.document=document;
            // Host policy is installed before parser nodes or page code can
            // ask geometry questions. The gate is monotonic for this realm.
            geometry.restrictStyles(message.styleElements,message.styleAttributes);
            let parentWindow=globalThis;
            if (message.framed===true) {
                // Never alias a framed realm back to itself and never inject
                // the real parent process. The inert object grants no DOM,
                // navigation, messaging or storage capability.
                parentWindow=Object.freeze(Object.create(null));
                Object.defineProperties(globalThis,{
                    parent:{value:parentWindow,writable:false,configurable:false}
                });
            }
            // Install read-only WindowProxy-facing properties only once the
            // document exists, while preserving the child's isolation.
            Object.defineProperties(globalThis,{
                top:{value:parentWindow,writable:false,configurable:false},
                frameElement:{value:null,writable:false,configurable:false}
            });
            viewport = message.width || 1280;
            viewportHeight=message.height || 800;
            screenWidth=Number.isInteger(viewport) && viewport>0 && viewport<=65535 ? viewport : 1280;
            screenHeight=Number.isInteger(viewportHeight) && viewportHeight>0 && viewportHeight<=65535
                ? viewportHeight : 800;
            for (const k of message.tree) document.appendChild(unpack(k));
            const approved=message.scriptNodes ?? [];
            if (!Array.isArray(approved) || approved.length>64) return false;
            const seen=new Set();
            for (const id of approved) {
                if (!Number.isInteger(id) || id<=0 || id>0x7fffffff || seen.has(id) ||
                    !mapHas(parserScripts,id)) return false;
                seen.add(id);
                mapSet(executableScripts,id,mapGet(parserScripts,id));
            }
            const resources=message.resourceNodes ?? [];
            if (!Array.isArray(resources) || resources.length>24) return false;
            for (const id of resources) {
                const node=mapGet(parserScripts,id);
                if (!node || state(node).attrs.src===undefined || mapHas(resourceScripts,id)) return false;
                mapSet(resourceScripts,id,node);
            }
            mapClear(parserScripts);
            initHistory(message.location,message.base);
            mediaOrigin=topLevelMedia && message.location.origin ? lower(message.location.origin).replace(/:443$/,"") : "null";
            if (message.webStorage && message.location.protocol==="https:") {
                localArea = createArea(message.webStorage.local);
                sessionArea = createArea(message.webStorage.session);
                Object.defineProperties(globalThis,{
                    Storage:{value:Storage,configurable:true,writable:true},
                    localStorage:{get:()=>localArea,configurable:true,enumerable:true},
                    sessionStorage:{get:()=>sessionArea,configurable:true,enumerable:true}
                });
            }
            let html=document.documentElement;
            if (!html) { html=new Element("html"); const old=document.childNodes; document.appendChild(html); html.append(...old); }
            Object.defineProperties(html,{
                clientWidth:{get:()=>viewport}, clientHeight:{get:()=>viewportHeight},
                scrollTop:{get:()=>geometry.y,set:top=>scroll(top,false)}
            });
            if (!document.head) { const head=new Element("head"); const old=html.childNodes; html.replaceChildren(head,...old); }
            if (!document.body) { const body=new Element("body"); const old=html.childNodes.filter(n=>n!==document.head); html.appendChild(body); body.append(...old); }
            for (const node of initialFrames) scheduleFrame(node);
            initialFrames.clear();
            initializing=false;
            if (hasRadios) initialRadios();
            lockedSinks=lockParserSinks;
            return lockedSinks ? "locked-sinks-v1" : true;
        }
        case "storage":
            if (!storageChanged) return null;
            storageChanged = false;
            return {local:[...areas.get(localArea).items],session:[...areas.get(sessionArea).items]};
        case "layoutStyles":
            geometry.styles(message.sheets);
            return true;
        case "viewport":
            geometry.sync(message.scrollY);
            if (message.height && viewportHeight!==message.height) {
                viewportHeight=message.height;
                geometry.invalidate();
            }
            return true;
        case "resize":
            if (viewport===message.width && (!message.height || viewportHeight===message.height)) return true;
            viewport=message.width;
            viewportHeight=message.height || viewportHeight;
            geometry.invalidate();
            for (const q of Array.from(queries)) {
                if (q.previous===q.matches) continue;
                q.previous=q.matches;
                q.dispatchEvent(Object.assign(new Event("change"),{media:q.media,matches:q.matches}));
            }
            globalThis.dispatchEvent(new Event("resize"));
            return true;
        case "requests":
            if (!activeResizes.size && !(framesLeft && frameCount) && !(timersLeft && (timerCount || documentTasks.length))) return takeRequests();
            return runCallbacks();
        case "requestBatch": {
            const requests=!activeResizes.size && !(framesLeft && frameCount) &&
                !(timersLeft && (timerCount || documentTasks.length)) ? takeRequests() : runCallbacks();
            // runCallbacks yields a function after each callback so the shell
            // can drain Promise jobs between them. Preserve that continuation
            // protocol and add frame proposals only to the final array result.
            const finish=value=>typeof value==="function" ? ()=>finish(value()) :
                ({requests:Array.isArray(value) ? value : [],frames:takeFrameRequests()});
            return finish(requests);
        }
        case "frameRequests":
            return takeFrameRequests();
        case "frameLoaded": {
            if (!Number.isInteger(message.node) || !Number.isInteger(message.generation) ||
                message.node<=0 || message.node>0x7fffffff ||
                message.generation<=0 || message.generation>0x7fffffff) return false;
            const frame=byId.get(message.node);
            if (!(frame instanceof HTMLIFrameElement)) return false;
            const s=state(frame);
            if (!s.connected || s.owner!==document || s.frameRevision!==message.generation ||
                s.frameLoadedRevision===message.generation) return false;
            // Mark before dispatch so a re-entrant host command cannot emit a
            // duplicate event. A src mutation queues the next generation.
            s.frameLoadedRevision=message.generation;
            frame.dispatchEvent(new Event("load"));
            return true;
        }
        case "traverse":
            return (message.delta===1 || message.delta===-1) && traverseHistory(message.delta);
        case "searchDelay":
            return searchDelay();
        case "response": {
            const p=pending.get(message.id);
            if (!p) return false;
            pending.delete(message.id);
            if (p.detach) p.detach();
            if (message.error) p.reject(new TypeError("Fetch failed"));
            else {
                const r=new Response(message.status===204 || message.status===205 || message.status===304 ? null : "",{status:message.status});
                Object.assign(responseState.get(r),{body:message.body,url:message.url,redirected:message.redirected,
                    body64:primordialDescriptor(message,"body64")?.value,
                    headers:new ResponseHeaders(message.contentType)});
                p.resolve(r);
            }
            return true;
        }
        case "clippedItems":
            return geometry.clippedItems();
        case "readyStyleLinks": {
            if (historyURL || replaceLocation) return [];
            // The host intersects these with its own original, admitted links.
            // A changed base needs the normal post-script policy evaluation.
            if (!activeResizes.size && !listeners.get(document)?.get("DOMContentLoaded")?.length &&
                !listeners.get(globalThis)?.get("DOMContentLoaded")?.length &&
                !listeners.get(globalThis)?.get("load")?.length && typeof globalThis.onload!=="function") return [];
            const refs=new Set(), corsAllowed=new Set(), corsDenied=new Set(), names=new Set();
            let remaining=16384, refCount=0, nameCount=0, changedBase=false;
            primordialApply(primordialMapForEach,byId,[n=>{
                const current=state(n);
                if (current.tag==="base") { changedBase=true; return; }
                // The host still has the parsed tree at this point. Include
                // current identifiers changed by startup scripts for layout
                // matching only. Never return control values or extra URLs.
                if (current.changedNames && remaining>0 && nameCount<512) {
                    const {id="",class:classes=""}=current.attrs;
                    if (id && id.length<=255 && id.length<=remaining) {
                        if (!primordialApply(primordialSetHas,names,["#"+id])) nameCount++;
                        primordialApply(primordialSetAdd,names,["#"+id]);
                        remaining-=id.length;
                    }
                    if (classes && classes.length<=remaining) {
                        remaining-=classes.length;
                        for (const token of classes.split(tokenSpaces,512)) {
                            if (nameCount>=512) break;
                            if (token && token.length<=255) {
                                if (!primordialApply(primordialSetHas,names,["."+token])) nameCount++;
                                primordialApply(primordialSetAdd,names,["."+token]);
                            }
                        }
                    }
                }
                if (current.tag!=="link") return;
                const attrs=current.attrs;
                const retained=primordialApply(primordialSetHas,refs,[attrs.href]);
                const rel=lower(attrs.rel || ""), media=lower(asciiTrim(attrs.media || ""));
                if (attrs.href && attrs.href.length<=8192 && attrs.disabled===undefined &&
                    (media==="" || media==="all" || media==="screen") &&
                    asciiToken(rel,"stylesheet") &&
                    (retained || refCount<64)) {
                    primordialApply(primordialSetAdd,refs,[attrs.href]);
                    if (!retained) refCount++;
                }
            }]);
            if (changedBase) return wireArray();
            // Reinspect every retained link with captured intrinsics. A later
            // duplicate or startup mutation may only revoke parser authority.
            primordialApply(primordialMapForEach,byId,[n=>{
                const current=state(n), attrs=current.attrs;
                if (current.tag!=="link" || !attrs.href || attrs.href.length>8192 ||
                        !primordialApply(primordialSetHas,refs,[attrs.href])) return;
                const rel=lower(attrs.rel || "");
                const media=lower(asciiTrim(attrs.media || ""));
                if (!asciiToken(rel,"stylesheet") ||
                        (media!=="" && media!=="all" && media!=="screen")) return;
                let active=current.connected;
                for (let p=current.parent; active && p; p=state(p).parent) {
                    const tag=state(p).tag;
                    if (tag==="iframe" || tag==="template" || tag==="noscript" || tag==="svg" ||
                        tag==="math" || tag==="object") active=false;
                }
                if (!active) return;
                const credentials=lower(asciiTrim(attrs.crossorigin || ""));
                const type=lower(asciiTrim(attrs.type || ""));
                const safe=attrs.disabled===undefined && !asciiToken(rel,"alternate") &&
                    attrs.integrity===undefined &&
                    (attrs.crossorigin===undefined || credentials==="" || credentials==="anonymous") &&
                    (attrs.type===undefined || type==="" || type==="text/css");
                primordialApply(primordialSetAdd,safe ? corsAllowed : corsDenied,[attrs.href]);
            }]);
            const result=wireRecord();
            result.refs=setWireValues(refs);
            result.corsRefs=setWireValues(corsAllowed,corsDenied);
            result.names=setWireValues(names);
            return result;
        }
        case "interactive": {
            if (readyPhase>=1) return true;
            const omitted=primordialDescriptor(message,"omittedResources")?.value;
            let observed=0;
            if (omitted) {
                for (let i=0;i<omitted.length;i++) {
                    const node=mapGet(byId,omitted[i][0]);
                    if (node && observesResource(node,omitted[i][1] ? "load" : "error")) observed++;
                }
            }
            readyPhase=1;
            document.readyState="interactive";
            legacyValues.domInteractive=epoch+elapsedTime();
            legacyValues.domContentLoadedEventStart=epoch+elapsedTime();
            document.dispatchEvent(new Event("DOMContentLoaded",{bubbles:true}));
            legacyValues.domContentLoadedEventEnd=epoch+elapsedTime();
            return omitted ? observed : true;
        }
        case "complete":
            if (readyPhase===0) {
                readyPhase=1;
                document.readyState="interactive";
                legacyValues.domInteractive=epoch+elapsedTime();
                legacyValues.domContentLoadedEventStart=epoch+elapsedTime();
                document.dispatchEvent(new Event("DOMContentLoaded",{bubbles:true}));
                legacyValues.domContentLoadedEventEnd=epoch+elapsedTime();
            }
            if (readyPhase>=2) return true;
            readyPhase=2;
            document.readyState="complete";
            legacyValues.domComplete=epoch+elapsedTime();
            legacyValues.loadEventStart=epoch+elapsedTime();
            globalThis.dispatchEvent(new Event("load"));
            legacyValues.loadEventEnd=epoch+elapsedTime();
            return true;
        case "ready":
            if (readyPhase===0) {
                readyPhase=1;
                document.readyState="interactive";
                legacyValues.domInteractive=epoch+elapsedTime();
                legacyValues.domContentLoadedEventStart=epoch+elapsedTime();
                document.dispatchEvent(new Event("DOMContentLoaded",{bubbles:true}));
                legacyValues.domContentLoadedEventEnd=epoch+elapsedTime();
            }
            if (readyPhase<2) {
                readyPhase=2;
                document.readyState="complete";
                legacyValues.domComplete=epoch+elapsedTime();
                legacyValues.loadEventStart=epoch+elapsedTime();
                globalThis.dispatchEvent(new Event("load"));
                legacyValues.loadEventEnd=epoch+elapsedTime();
            }
            return true;
        case "commitSearch": {
            const input=byId.get(message.node);
            if (!(input instanceof HTMLInputElement) || input.type!=="search" || !input.isConnected ||
                disabledState(input) || inactiveForUser(input) || input.hasAttribute("readonly") ||
                typeof message.value!=="string") return false;
            if (message.form==null ? (input.hasAttribute("form") || input.form) :
                (!input.form || byId.get(message.form)!==input.form)) return false;
            beforeSearch=nextTimer;
            editInput(input,message.value);
            return true;
        }
        case "click": {
            const n=byId.get(message.node);
            if (!n) return false;
            for (const [id, value] of Object.entries(message.edits || {}))
                editInput(byId.get(Number(id)),value);
            // Only a Location assignment made synchronously inside this
            // host-dispatched activation may be consumed as a trusted click
            // navigation. Startup code, timers and Promise jobs cannot carry
            // an older proposal into a later user action.
            clickNavigation=null;
            captureClickNavigation=true;
            try {
                // A pointer hit is known only during this dispatch. Keyboard,
                // accessibility and scripted activations do not move the pointer.
                if (primordialDescriptor(message,"pointer")?.value===true && state(n).connected)
                    for (let p=n;p;p=state(p).parent)
                        primordialApply(primordialSetAdd,pointerPath,[p]);
                return activate(n,true);
            } finally {
                captureClickNavigation=false;
                primordialApply(primordialSetClear,pointerPath,[]);
            }
        }
        case "takeClickNavigation": {
            const value=clickNavigation;
            clickNavigation=null;
            return value;
        }
        case "takeMediaAction":
            return nextMediaAction();
        case "mediaAck": {
            const request=mediaRequest;
            if (!request || !Number.isInteger(message.id) || message.id!==request.id ||
                typeof message.ok!=="boolean" || typeof message.active!=="boolean" ||
                typeof message.paused!=="boolean" ||
                typeof message.currentTime!=="number" || !Number.isFinite(message.currentTime) ||
                message.currentTime<0 || message.currentTime>86400 ||
                (!message.active && !message.paused)) return false;
            const node=request.node, s=state(node);
            let ok=message.ok && message.active && node.isConnected && s.owner===document &&
                (s.tag==="audio" || s.tag==="video") && !s.namespace && mediaSelectionAllowed(s) &&
                mediaChoice(s)===request.url;
            if (ok && request.operation==="play")
                ok=!message.paused && message.currentTime>0;
            if (ok && request.operation==="pause") ok=message.paused;
            mediaRequest=null;
            if (!ok) {
                clearMediaQueue();
                // A failed pause or seek may still have stopped the exact
                // already-bound native player. Preserve that observed state
                // even though the requested operation itself was not accepted.
                if ((request.operation!=="play" || !message.active) &&
                    s?.mediaState.url===request.url) {
                    const changed=!s.mediaState.paused && message.paused;
                    s.mediaState.paused=message.paused;
                    s.mediaState.currentTime=message.currentTime;
                    if (changed) invoke(dispatchMediaEvent,node,[new Event("pause")]);
                    invoke(dispatchMediaEvent,node,[new Event("timeupdate")]);
                    if (!message.active) s.mediaState.url="";
                }
            } else {
                s.mediaState.paused=message.paused;
                s.mediaState.currentTime=message.currentTime;
                s.mediaState.url=request.url;
                if (request.operation!=="pause") s.mediaState.ended=false;
                if (request.operation==="play") {
                    invoke(dispatchMediaEvent,node,[new Event("play")]);
                    invoke(dispatchMediaEvent,node,[new Event("playing")]);
                } else if (request.operation==="pause")
                    invoke(dispatchMediaEvent,node,[new Event("pause")]);
                else {
                    invoke(dispatchMediaEvent,node,[new Event("timeupdate")]);
                    if (!seekingMedia(node)) invoke(dispatchMediaEvent,node,[new Event("seeked")]);
                }
            }
            if (request.operation==="play") {
                if (ok) request.resolve();
                else request.reject(new DOMException("Playback failed","NotSupportedError"));
            }
            return true;
        }
        case "mediaState": {
            const node=byId.get(message.node), s=state(node);
            const url=message[s?.tag==="video" ? "videoURL" : "audioURL"];
            if (!node || (s?.tag!=="audio" && s?.tag!=="video") || s.namespace || s.owner!==document ||
                typeof url!=="string" || url!==s.mediaState.url ||
                !["play","pause","seek","end","close"].includes(message.reason) ||
                typeof message.active!=="boolean" || message.active!==(message.reason!=="close") ||
                typeof message.paused!=="boolean" || (message.reason==="play" && message.paused) ||
                (["pause","end","close"].includes(message.reason) && !message.paused) ||
                typeof message.currentTime!=="number" ||
                !Number.isFinite(message.currentTime) || message.currentTime<0 ||
                message.currentTime>86400) return false;
            // The old native player can close after an ended handler selects the next source.
            if (s.mediaChoice.url!==url) {
                if (!message.active) s.mediaState.url="";
                return true;
            }
            const changed=s.mediaState.paused!==message.paused;
            if (message.reason!=="pause" && message.reason!=="close")
                s.mediaState.ended=message.reason==="end";
            s.mediaState.paused=message.paused;
            s.mediaState.currentTime=message.currentTime;
            if (changed) {
                if (message.paused) invoke(dispatchMediaEvent,node,[new Event("pause")]);
                else {
                    invoke(dispatchMediaEvent,node,[new Event("play")]);
                    invoke(dispatchMediaEvent,node,[new Event("playing")]);
                }
            }
            invoke(dispatchMediaEvent,node,[new Event("timeupdate")]);
            if (message.reason==="seek" && !seekingMedia(node)) invoke(dispatchMediaEvent,node,[new Event("seeked")]);
            if (message.reason==="end") invoke(dispatchMediaEvent,node,[new Event("ended")]);
            if (!message.active) s.mediaState.url="";
            return true;
        }
        case "submit": {
            const form = byId.get(message.node);
            if (!form || form.localName!=="form" || !form.isConnected) return false;
            const e = new Event("submit",{bubbles:true,cancelable:true});
            e.submitter = message.button===null ? null : byId.get(message.button);
            return form.dispatchEvent(e);
        }
        case "snapshot": {
            framesLeft=2;
            timersLeft=timerLimit;
            const scrollToNode=mapHas(byId,pendingScroll) ? pendingScroll : undefined;
            pendingScroll=undefined;
            const states=wireRecord(), mixedInputs=wireArray();
            if (definitions.size || hasMixed)
                primordialApply(primordialMapForEach,byId,[(node,id)=>{
                    const s=state(node);
                    if (s.definition && s.internals) {
                        const values=wireArray();
                        primordialApply(primordialSetForEach,s.internals.states,[value=>{
                            // Custom states are strings at the host boundary. Do
                            // not serialize a page object or invoke its toJSON.
                            if (values.length<128 && typeof value==="string") values[values.length]=value;
                        }]);
                        states[id]=values;
                    }
                    const type=s.tag==="input" ? lower(s.attrs.type ?? "text") : "";
                    if (s.indeterminate && type==="checkbox") mixedInputs[mixedInputs.length]=id;
                }]);
            const result=wireRecord(), position=historyPosition(), tree=packChildren(document);
            result.states=states;
            const source=mediaSources.snapshot();
            if (source) result.mediaSource=source;
            if (position.documentIndex!==undefined) {
                result.documentIndex=position.documentIndex;
                result.documentLength=position.documentLength;
                result.documentRevision=position.documentRevision;
            }
            if (mixedInputs.length) result.mixedInputs=mixedInputs;
            const popovers=wireArray();
            primordialApply(primordialSetForEach,openPopovers,[node=>{
                popovers[popovers.length]=state(node).id;
            }]);
            if (popovers.length) result.openPopovers=popovers;
            const policies=wireArray();
            for (let i=0;i<metaCSPPolicies.length;i++) policies[policies.length]=metaCSPPolicies[i];
            const activations=wireRecord();
            activations.policies=policies;
            activations.overflow=metaCSPOverflow;
            result.metaCSPActivations=activations;
            result.historyURL=historyURL;
            result.replaceLocation=replaceLocation;
            result.tree=tree;
            result.scrollToNode=scrollToNode;
            result.scrollY=geometry.takeScroll();
            result.listenerErrors=listenerErrors;
            if (emptySourceErrors) result.emptySourceErrors=emptySourceErrors;
            if (firstCallbackError) result.firstCallbackError=firstCallbackError;
            const documentListeners=weakGet(listeners,document), windowListeners=weakGet(listeners,globalThis);
            result.rootClick=!!(documentListeners && mapGet(documentListeners,"click")?.length) ||
                !!(windowListeners && mapGet(windowListeners,"click")?.length) ||
                dataFunction(document,"onclick") || dataFunction(globalThis,"onclick");
            return result;
        }
        default: throw new Error("Unknown document command");
        }
    };
})()
