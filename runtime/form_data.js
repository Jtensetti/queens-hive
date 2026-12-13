// String form entries only. Constructing/iterating the list never initiates a request.
(() => {
    "use strict";
    const Params = URLSearchParams;
    const typeOf = el => (el.getAttribute("type") || (el.localName==="button" ? "submit" : "text")).toLowerCase();
    const isSubmit = el => ["button","input"].includes(el.localName) && typeOf(el)==="submit";
    const owner = el => el.hasAttribute("form") ? el.ownerDocument?.getElementById(el.getAttribute("form")) : el.closest("form");
    function disabled(el) {
        if (el.hasAttribute("disabled")) return true;
        for (let p = el.parentElement; p; p = p.parentElement) {
            if (p.localName==="datalist") return true;
            if (p.localName==="fieldset" && p.hasAttribute("disabled") &&
                !p.children.find(child=>child.localName==="legend")?.contains(el)) return true;
        }
        return false;
    }
    function collect(entries, form, submitter) {
        if (!(form instanceof Element) || form.localName!=="form") throw new TypeError("Expected form element");
        if (submitter != null) {
            if (!(submitter instanceof Element) || !isSubmit(submitter)) throw new TypeError("Expected submit button");
            if (owner(submitter) !== form) throw new DOMException("Button belongs to another form","NotFoundError");
        }
        const root = form.isConnected ? form.ownerDocument : form;
        for (const el of root.querySelectorAll("input,textarea,select,button")) {
            const name = el.getAttribute("name");
            if (!name || owner(el)!==form || disabled(el)) continue;
            const type = typeOf(el);
            if (el.localName==="button" || ["reset","button","image","submit"].includes(type)) {
                if (el === submitter) entries.append(name,el.value);
            } else if (el.localName==="select") {
                const options = el.querySelectorAll("option");
                let picked = options.filter(o=>o.selected ?? o.hasAttribute("selected"));
                if (!el.hasAttribute("multiple")) picked = picked.length ? picked.slice(-1) : options.slice(0,1);
                for (const option of picked) {
                    if (!disabled(option) && !option.closest("optgroup")?.hasAttribute("disabled"))
                        entries.append(name,option.getAttribute("value") ?? option.textContent.trim());
                }
            } else if (el.localName==="textarea") {
                entries.append(name,el.value);
            } else if (type==="radio" || type==="checkbox") {
                if (el.checked ?? el.hasAttribute("checked")) entries.append(name,el.hasAttribute("value") ? el.value : "on");
            } else if (type==="file") {
                throw new DOMException("File entries are unavailable", "NotSupportedError");
            } else {
                entries.append(name,el.value);
            }
        }
    }

    class FormData {
        #fields = new Params();
        constructor(form = undefined, submitter = null) {
            if (form !== undefined) collect(this.#fields, form, submitter);
        }
        append(name,value) {
            if (arguments.length!==2) throw new TypeError("Expected a text form entry");
            this.#fields.append(name,value);
        }
        set(name,value) {
            if (arguments.length!==2) throw new TypeError("Expected a text form entry");
            this.#fields.set(name,value);
        }
        delete(name) {
            if (!arguments.length) throw new TypeError("Expected a name");
            this.#fields.delete(name);
        }
        get(name) { return this.#fields.get(...arguments); }
        getAll(name) { return this.#fields.getAll(...arguments); }
        has(name) {
            if (!arguments.length) throw new TypeError("Expected a name");
            return this.#fields.has(name);
        }
        entries() { return this.#fields.entries(); }
        keys() { return this.#fields.keys(); }
        values() { return this.#fields.values(); }
        forEach(callback,thisArg = undefined) {
            if (typeof callback!=="function") throw new TypeError("Expected a callback");
            for (const [k,v] of this.#fields) callback.call(thisArg,v,k,this);
        }
    }
    const proto = FormData.prototype;
    Object.defineProperty(proto, Symbol.iterator, {value:proto.entries, configurable:true, writable:true});
    Object.defineProperty(proto, Symbol.toStringTag, {value:"FormData", configurable:true});
    Object.defineProperty(globalThis, "FormData", {value:FormData, writable:true, configurable:true});
})();
