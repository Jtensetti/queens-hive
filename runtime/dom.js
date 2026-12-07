(() => {
    "use strict";
    const nodes = new WeakMap(), byId = new Map(), listeners = new WeakMap();
    let nextId = 1, document, loadURL, listenerErrors = 0;
    const element = node => node instanceof Element;
    const state = node => nodes.get(node);
    const children = node => state(node).kids;
    const walk = function* (node) {
        for (const child of children(node)) {
            if (element(child)) { yield child; yield* walk(child); }
        }
    };
    function simple(node, selector) {
        const parts = selector.match(/^[\w*-]+|[.#][\w-]+/g) || [];
        if (!parts.length || parts.join("") !== selector) throw new SyntaxError("Unsupported selector");
        return parts.every(p => p[0] === "#" ? node.id === p.slice(1) :
            p[0] === "." ? node.classList.contains(p.slice(1)) : p === "*" || node.localName === p.toLowerCase());
    }
    function matches(node, selector) {
        return String(selector).split(",").some(s => {
            const parts = s.trim().replace(/\s*>\s*/g," > ").split(/\s+/);
            let i = parts.length - 1, n = node;
            if (!simple(n,parts[i--])) return false;
            while (i >= 0) {
                n = n.parentElement;
                if (parts[i] === ">") {
                    i--;
                    if (!n || !simple(n,parts[i--])) return false;
                } else {
                    while (n && !simple(n,parts[i])) n = n.parentElement;
                    if (!n) return false;
                    i--;
                }
            }
            return true;
        });
    }
    class Event {
        constructor(type, options = {}) {
            this.type = String(type); this.bubbles = !!options.bubbles; this.cancelable = !!options.cancelable;
            this.defaultPrevented = false; this.cancelBubble = false;
        }
        preventDefault() { if (this.cancelable) this.defaultPrevented = true; }
        stopPropagation() { this.cancelBubble = true; }
        stopImmediatePropagation() { this.cancelBubble = this.immediate = true; }
    }
    class EventTarget {
        addEventListener(type, fn, options) {
            if (typeof fn !== "function" && typeof fn?.handleEvent !== "function") return;
            if (!listeners.has(this)) listeners.set(this,new Map());
            const table = listeners.get(this);
            if (!table.has(type)) table.set(type,[]);
            const group = table.get(type);
            const capture = typeof options === "boolean" ? options : !!options?.capture;
            if (!group.some(row => row.fn === fn && row.capture === capture)) {
                group.push({fn, capture, once:!!options?.once});
            }
        }
        removeEventListener(type, fn, options) {
            const group = listeners.get(this)?.get(type);
            const capture = typeof options === "boolean" ? options : !!options?.capture;
            const i = group?.findIndex(row => row.fn === fn && row.capture === capture) ?? -1;
            if (i >= 0) { group.splice(i,1); }
        }
        dispatchEvent(event) {
            const path = [this];
            for (let p = this.parentNode; p; p = p.parentNode) path.push(p);
            if (path.at(-1) === document) path.push(globalThis);
            event.target = this;
            function invoke(n, capture) {
                event.currentTarget = n;
                for (const row of [...(listeners.get(n)?.get(event.type) ?? [])]) {
                    if (row.capture !== capture) continue;
                    if (row.once) EventTarget.prototype.removeEventListener.call(n,event.type,row.fn,capture);
                    try {
                        if (typeof row.fn === "function") row.fn.call(n,event);
                        else row.fn.handleEvent(event);
                    } catch (_) { listenerErrors++; }
                    if (event.immediate) return;
                }
                if (!capture) {
                    const handler = n["on" + event.type];
                    try { if (typeof handler === "function" && handler.call(n,event) === false) event.preventDefault(); }
                    catch (_) { listenerErrors++; }
                }
            }
            for (const n of path.slice(1).reverse()) { invoke(n,true); if (event.cancelBubble) return !event.defaultPrevented; }
            invoke(this,true);
            if (!event.immediate) invoke(this,false);
            if (event.bubbles && !event.cancelBubble) {
                for (const n of path.slice(1)) { invoke(n,false); if (event.cancelBubble) break; }
            }
            event.currentTarget = null;
            return !event.defaultPrevented;
        }
    }
    class Node extends EventTarget {
        constructor(type) { super(); nodes.set(this,{type,kids:[],parent:null}); }
        get nodeType() { return state(this).type; }
        get parentNode() { return state(this).parent; }
        get parentElement() { return element(this.parentNode) ? this.parentNode : null; }
        get childNodes() { return children(this).slice(); }
        get children() { return children(this).filter(element); }
        get firstChild() { return children(this)[0] ?? null; }
        get firstElementChild() { return this.children[0] ?? null; }
        get ownerDocument() { return this === document ? null : document; }
        get textContent() { return children(this).map(x => x.textContent).join(""); }
        set textContent(value) { this.replaceChildren(...(value == null || value === "" ? [] : [String(value)])); }
        appendChild(node) {
            if (!(node instanceof Node) || node.nodeType === 9) throw new TypeError("Expected child");
            for (let p=this; p; p=p.parentNode) if (p === node) throw new Error("HierarchyRequestError");
            node.remove(); children(this).push(node); state(node).parent = this;
            return node;
        }
        append(...items) { for (const x of items) this.appendChild(x instanceof Node ? x : new TextNode(String(x))); }
        removeChild(node) {
            const i = children(this).indexOf(node);
            if (i < 0) throw new Error("NotFoundError");
            children(this).splice(i,1); state(node).parent = null; return node;
        }
        remove() { if (this.parentNode) this.parentNode.removeChild(this); }
        replaceChildren(...items) { for (const c of this.childNodes) c.remove(); this.append(...items); }
        querySelectorAll(selector) { return [...walk(this)].filter(n=>matches(n,selector)); }
        querySelector(selector) { for (const n of walk(this)) if (matches(n,selector)) return n; return null; }
        getElementsByTagName(tag) { return this.querySelectorAll(tag); }
        getElementsByClassName(names) { return this.querySelectorAll("." + String(names).trim().split(/\s+/).join(".")); }
    }
    class TextNode extends Node {
        constructor(value) { super(3); this.data = String(value); }
        get textContent() { return this.data; }
        set textContent(value) { this.data = String(value); }
        get nodeName() { return "#text"; }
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
    class Element extends Node {
        constructor(tag,id=nextId++) {
            super(1); this.localName=String(tag).toLowerCase(); this.tagName=this.localName.toUpperCase();
            Object.assign(state(this),{id,attrs:Object.create(null)}); byId.set(id,this);
            this.style=cssStyle(this);
        }
        get nodeName() { return this.tagName; }
        getAttribute(k) { return state(this).attrs[String(k).toLowerCase()] ?? null; }
        hasAttribute(k) { return this.getAttribute(k)!==null; }
        setAttribute(k,v) {
            k=String(k).toLowerCase(); state(this).attrs[k]=String(v);
            if (["onclick","onload"].includes(k)) {
                try { this[k]=Function("event",String(v)); } catch (_) { this[k]=null; }
            }
        }
        removeAttribute(k) { k=String(k).toLowerCase(); delete state(this).attrs[k]; if(k==="onclick"||k==="onload") this[k]=null; }
        get onload() { return this.localName === "body" ? globalThis.onload : state(this).onload; }
        set onload(fn) { if (this.localName === "body") globalThis.onload = fn; else state(this).onload = fn; }
        get value() { return state(this).value ?? this.getAttribute("value") ?? ""; }
        set value(v) { state(this).value = String(v); }
        get href() { return this.getAttribute("href") || ""; }
        set href(v) { this.setAttribute("href", v); }
        focus() { document.activeElement = this; }
        get id() { return this.getAttribute("id") || ""; }
        set id(v) { this.setAttribute("id",v); }
        get className() { return this.getAttribute("class") || ""; }
        set className(v) { this.setAttribute("class",v); }
        get hidden() { return this.hasAttribute("hidden"); }
        set hidden(v) { if (v) this.setAttribute("hidden",""); else this.removeAttribute("hidden"); }
        get classList() {
            const get=()=>new Set(this.className.split(/\s+/).filter(Boolean));
            const save=s=>{this.className=[...s].join(" ");};
            return {contains:c=>get().has(c), add:(...cs)=>{const s=get(); cs.forEach(c=>s.add(c)); save(s);},
                remove:(...cs)=>{const s=get(); cs.forEach(c=>s.delete(c)); save(s);},
                toggle:(c,on)=>{const s=get(), v=on===undefined ? !s.has(c) : !!on; if(v)s.add(c);else s.delete(c);save(s);return v;}};
        }
        matches(s) { return matches(this,s); }
        closest(s) { for (let n=this;n;n=n.parentElement) if(matches(n,s)) return n; return null; }
        click() { this.dispatchEvent(new Event("click",{bubbles:true,cancelable:true})); }
    }
    class Document extends Node {
        constructor() {super(9); this.readyState="loading";}
        get documentElement() { return this.children.find(x=>x.localName==="html") ?? null; }
        get head() { return this.documentElement?.children.find(x=>x.localName==="head") ?? null; }
        get body() { return this.documentElement?.children.find(x=>x.localName==="body") ?? null; }
        get title() { return this.querySelector("title")?.textContent ?? ""; }
        set title(v) { let t=this.querySelector("title"); if (!t) {t=this.createElement("title"); this.head.appendChild(t);} t.textContent=v; }
        getElementById(id) { for(const el of walk(this)) if(el.id===id) return el; return null; }
        createElement(tag) { return new Element(tag); }
        createTextNode(s) { return new TextNode(s); }
    }
    function unpack(row) {
        if(typeof row==="string") return new TextNode(row);
        const [id,tag,attrs,kids]=row, n=new Element(tag,id);
        nextId=Math.max(nextId,id+1);
        for(const [k,v] of Object.entries(attrs)) n.setAttribute(k,v);
        for(const k of kids) n.appendChild(unpack(k));
        return n;
    }
    function pack(n) {
        if(n.nodeType===3) return n.textContent;
        const s=state(n), clickable=!!listeners.get(n)?.get("click")?.length || typeof n.onclick==="function";
        return [s.id,n.localName,s.attrs,children(n).map(pack),clickable,n.localName === "input" ? n.value : null];
    }
    for (const k of ["addEventListener","removeEventListener","dispatchEvent"])
        globalThis[k]=EventTarget.prototype[k].bind(globalThis);
    Object.assign(globalThis,{window:globalThis,self:globalThis,Node,Element,HTMLElement:Element,Document,Event,EventTarget,
        console:{log(){},warn(){},error(){},info(){},debug(){}},navigator:{userAgent:"QueensHive/0.2",language:"sv-SE"}});
    return message => {
        switch(message.op) {
        case "init": {
            document = new Document(); globalThis.document=document;
            loadURL=Object.freeze(message.location); globalThis.location=loadURL; document.location=loadURL;
            for (const k of message.tree) document.appendChild(unpack(k));
            let html=document.documentElement;
            if (!html) { html=new Element("html"); const old=document.childNodes; document.appendChild(html); html.append(...old); }
            if (!document.head) { const head=new Element("head"); const old=html.childNodes; html.replaceChildren(head,...old); }
            if (!document.body) { const body=new Element("body"); const old=html.childNodes.filter(n=>n!==document.head); html.appendChild(body); body.append(...old); }
            return true;
        }
        case "ready":
            document.readyState="interactive"; document.dispatchEvent(new Event("DOMContentLoaded",{bubbles:true}));
            document.readyState="complete"; globalThis.dispatchEvent(new Event("load")); return true;
        case "click": {
            const n=byId.get(message.node);
            if (!n || ![...walk(document)].includes(n)) return false;
            for (const [id, value] of Object.entries(message.edits || {})) {
                const input = byId.get(Number(id));
                if (!input || input.localName !== "input" || input.value === value) continue;
                input.value = value;
                input.dispatchEvent(new Event("input",{bubbles:true}));
                input.dispatchEvent(new Event("change",{bubbles:true}));
            }
            return n.dispatchEvent(new Event("click",{bubbles:true,cancelable:true}));
        }
        case "submit": {
            const form = byId.get(message.node);
            if (!form) return false;
            const e = new Event("submit",{bubbles:true,cancelable:true});
            e.submitter = byId.get(message.button);
            return form.dispatchEvent(e);
        }
        case "snapshot":
            return {tree:children(document).map(pack), listenerErrors, rootClick:!!listeners.get(document)?.get("click")?.length ||
                !!listeners.get(globalThis)?.get("click")?.length || typeof document.onclick==="function" || typeof globalThis.onclick==="function"};
        default: throw new Error("Unknown document command");
        }
    };
})()
