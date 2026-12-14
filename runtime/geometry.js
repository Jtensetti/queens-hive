// Synchronous block geometry in the isolated document process. No network,
// native window, local files or calls into the parent during script execution.
globalThis.__qhGeometry = function(dom) {
    "use strict";
    const {state,root,compileSelector,tester,matchesWidth,width,height}=dom;
    const edges=["top","right","bottom","left"];
    const skip=new Set(["head","base","link","meta","style","script","title","template","noscript"]);
    const dimensions=/^(?:(?:min-|max-)?(?:width|height)|box-sizing|display|line-height|font-size|margin(?:-(?:top|right|bottom|left))?|padding(?:-(?:top|right|bottom|left))?|border(?:-(?:top|right|bottom|left))?(?:-width|-style)?)$/;
    let boxes, bottom=0, measuredWidth=0, y=0, requested, sheets=new Map();

    function pixels(value, basis, fallback=0) {
        if (value==="0") return 0;
        const match=/^([+-]?(?:\d+(?:\.\d*)?|\.\d+))(px|rem|em|%|vw|vh)$/.exec(value);
        if (!match) return fallback;
        const factor=match[2]==="px" ? 1 : match[2]==="%" ? basis/100 :
            match[2]==="vw" ? width()/100 : match[2]==="vh" ? height()/100 : 16;
        const n=Number(match[1])*factor;
        return Number.isFinite(n) && Math.abs(n)<=1e6 ? n : fallback;
    }
    function declarations(text) {
        const result=[];
        for (const pair of text.slice(0,16384).split(";")) {
            const i=pair.indexOf(":");
            if (i<1) continue;
            const key=pair.slice(0,i).trim().toLowerCase();
            if (!dimensions.test(key)) continue;
            let value=pair.slice(i+1).trim().toLowerCase();
            const important=/!\s*important$/.test(value);
            if (important) value=value.replace(/!\s*important$/,"").trim();
            if (!value || value.length>128) continue;
            const words=value.split(/\s+/);
            if (/^(margin|padding|border-width|border-style)$/.test(key)) {
                if (words.length>4) continue;
                const [a,b=a,c=a,d=b]=words;
                const suffix=key.startsWith("border") ? key.slice(6) : "";
                const prefix=suffix ? "border" : key;
                for (const [j,v] of [a,b,c,d].entries())
                    result.push([prefix+"-"+edges[j]+suffix,v,important]);
            } else if (/^border(?:-(top|right|bottom|left))?$/.test(key)) {
                const size=words.find(w=>/^(?:0|[\d.]+(?:px|rem|em))$/.test(w)) || "3px";
                const line=words.find(w=>/^(solid|dashed|dotted|double|groove|ridge|inset|outset)$/.test(w)) || "none";
                for (const side of key==="border" ? edges : [key.slice(7)]) {
                    result.push(["border-"+side+"-width",size,important],["border-"+side+"-style",line,important]);
                }
            } else result.push([key,value,important]);
        }
        return result;
    }

    // Only the final compound selector needs to be indexed. Reuse the DOM
    // selector engine for ancestor matching, binding it anew on each layout.
    function indexRules(doc) {
        const index=new Map();
        let count=0, remaining=262144;
        function add(header,body) {
            if (header.length>1024 || !body) return;
            const props=declarations(body);
            if (!props.length) return;
            for (const selector of header.split(",")) {
                if (count>=2048) return;
                // Skip unsupported syntax as a whole, including functional lists.
                if (!/^[\w.#*> \t\r\n-]+$/.test(selector)) continue;
                let plan;
                try { plan=compileSelector(selector); } catch (_) { continue; }
                let rank=0, key="*";
                const parts=plan.groups[0];
                for (const part of parts) {
                    for (const [kind,value] of part.tests) {
                        if (value==="*") continue;
                        rank+=kind==="#" ? 65536 : kind==="." ? 256 : 1;
                        if (part===parts.at(-1)) key=(kind==="tag" ? "" : kind)+value;
                    }
                }
                if (!index.has(key)) index.set(key,[]);
                index.get(key).push({rank,order:count++,match:tester(plan,doc),props});
            }
        }
        function sheet(text) {
            const css=text.slice(0,remaining).replace(/\/\*[\s\S]*?\*\//g,"");
            remaining-=Math.min(remaining,text.length);
            const stack=[];
            let start=0;
            for (const token of css.matchAll(/"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[{};]/g)) {
                if (count>=2048 || stack.length>32) break;
                const mark=token[0];
                const parent=!stack.length || stack.at(-1).group;
                if (mark==="{") {
                    const header=css.slice(start,token.index).trim();
                    const group=parent && (header.startsWith("@layer") ||
                        (header.startsWith("@media") && matchesWidth(header.slice(6).trim())));
                    stack.push({group,header:parent && !header.startsWith("@") ? header : "",pos:token.index+1});
                } else if (mark==="}") {
                    const rule=stack.pop();
                    if (rule?.header) add(rule.header,css.slice(rule.pos,token.index));
                } else if (mark!==";" || !parent) continue;
                start=token.index+1;
            }
        }
        const todo=[doc];
        while (todo.length && remaining>0 && count<2048) {
            const n=todo.pop(), s=state(n);
            if (n.localName==="style" && (!s.attrs.media || matchesWidth(s.attrs.media)))
                sheet(n.textContent);
            if (n.localName==="link" && sheets.has(s.attrs.href) &&
                /(?:^|\s)stylesheet(?:\s|$)/i.test(s.attrs.rel) && (!s.attrs.media || matchesWidth(s.attrs.media)))
                sheet(sheets.get(s.attrs.href));
            if (n.localName!=="template")
                for (let i=s.kids.length-1;i>=0;i--) if (state(s.kids[i]).type===1) todo.push(s.kids[i]);
        }
        return index;
    }

    function computeStyle(node,attrs,index) {
        const props=Object.create(null), priorities=Object.create(null);
        function apply(items,priority) {
            for (const [key,value,important] of items) {
                const rank=priority+(important ? 2**44 : 0);
                if (rank>=(priorities[key] ?? -1)) {
                    props[key]=value;
                    priorities[key]=rank;
                }
            }
        }
        const keys=["*",node.localName];
        if (attrs.id) keys.push("#"+attrs.id);
        if (attrs.class) for (const item of attrs.class.split(/[ \t\n\f\r]+/)) keys.push("."+item);
        for (const key of keys) {
            const rules=index.get(key);
            if (rules) for (const rule of rules)
                if (rule.match(node)) apply(rule.props,rule.rank*2048+rule.order);
        }
        if (attrs.style) apply(declarations(attrs.style),2**42);
        return props;
    }

    // Block flow in CSS pixels. Measure explicit sizes and insets before
    // descending. Auto heights follow the children, with a line-height
    // estimate for text whose native glyphs are not available in the realm.
    function layout() {
        const doc=root(), index=indexRules(doc), fresh=new WeakMap();
        let extent=0, visited=0;
        function block(node,x,y,available,parentHeight,depth) {
            if (depth>64 || ++visited>10000) throw new RangeError("Layout limit");
            const s=state(node), attrs=s.attrs, tag=node.localName;
            if (skip.has(tag) || (tag==="input" && attrs.type==="hidden") ||
                (tag==="dialog" && attrs.open===undefined)) return 0;
            const css=computeStyle(node,attrs,index);
            if (css.display==="none" || (attrs.hidden!==undefined && !css.display)) return 0;
            const margin=edges.map(k=>pixels(css["margin-"+k],available,tag==="body" && css["margin-"+k]===undefined ? 8 : 0));
            const padding=edges.map(k=>Math.max(0,pixels(css["padding-"+k],available)));
            const border=edges.map(k=>{
                const style=css["border-"+k+"-style"];
                return !style || style==="none" || style==="hidden" ? 0 :
                    Math.max(0,Math.floor(pixels(css["border-"+k+"-width"],available,3)));
            });
            const [pt,pr,pb,pl]=padding.map((n,i)=>n+border[i]);
            const adjust=css["box-sizing"]==="border-box";
            function dimension(name,basis,insets,auto) {
                const resolve=(key,fallback)=>{
                    const n=pixels(css[key],basis,NaN);
                    return n>=0 ? Math.max(insets,n+(adjust ? 0 : insets)) : fallback;
                };
                const n=resolve(name,auto);
                return n===undefined ? n : Math.max(resolve("min-"+name,insets),
                    Math.min(resolve("max-"+name,Infinity),n));
            }
            const w=dimension("width",available,pl+pr,available-margin[1]-margin[3]);
            let h=dimension("height",parentHeight,pt+pb,undefined);
            const leftAuto=css["margin-left"]==="auto", rightAuto=css["margin-right"]==="auto";
            if (leftAuto) margin[3]=Math.max(0,available-w-margin[1])/(rightAuto ? 2 : 1);
            const left=x+margin[3], top=y+margin[0];
            const content=w-pl-pr;
            let flow=0, onLine=false;
            for (const child of s.kids) {
                const item=state(child);
                if (item.type===1) {
                    const used=block(child,left+pl,top+pt+flow,content,h===undefined ? NaN : h-pt-pb,depth+1);
                    flow+=used;
                    if (used) onLine=false;
                } else if (item.type===3 && !onLine && /\S/.test(item.data)) {
                    const size=pixels(css["font-size"],available,16);
                    flow+=Math.max(0,pixels(css["line-height"],size,/^[\d.]+$/.test(css["line-height"]) &&
                        Number.isFinite(+css["line-height"]) ? Math.min(1e6,+css["line-height"]*size) : Math.round(size*1.2)));
                    onLine=true;
                }
            }
            if (h===undefined) h=dimension("height",parentHeight,pt+pb,flow+pt+pb);
            fresh.set(node,{x:left,y:top,w,h,css,margin,padding,border,adjust,innerW:content,innerH:h-pt-pb,clientW:w-border[1]-border[3],clientH:h-border[0]-border[2]});
            extent=Math.max(extent,top+h);
            return margin[0]+h+margin[2];
        }
        let flow=0;
        for (const el of state(doc).kids) if (state(el).type===1)
            flow+=block(el,0,flow,width(),height(),1);
        boxes=fresh;
        measuredWidth=width();
        bottom=Math.max(0,Math.max(extent,flow)-height());
    }

    class DOMRect {
        constructor(x=0,y=0,width=0,height=0) {
            this.x=Number(x); this.y=Number(y); this.width=Number(width); this.height=Number(height);
        }
        get top() { return Math.min(this.y,this.y+this.height); }
        get left() { return Math.min(this.x,this.x+this.width); }
        get bottom() { return Math.max(this.y,this.y+this.height); }
        get right() { return Math.max(this.x,this.x+this.width); }
        toJSON() {
            const {x,y,width,height,top,right,bottom,left}=this;
            return {x,y,width,height,top,right,bottom,left};
        }
        static fromRect(init={}) { return new DOMRect(init.x,init.y,init.width,init.height); }
    }
    function box(element) {
        const s=state(element);
        if (!s.connected || s.owner!==root()) return;
        if (!boxes || measuredWidth!==width()) layout();
        return boxes.get(element);
    }
    // Resolve only the sizing and display properties implemented above.
    // Read through the layout cache so a held declaration reflects edits.
    function computed(element,pseudo) {
        if (state(element)?.type!==1) throw new TypeError("Expected Element");
        function value(name) {
            if (pseudo) return "";
            const b=box(element);
            if (!b) return name==="display" && state(element).connected ? "none" : "";
            if (name==="display") return b.css.display ||
                (/^(a|b|em|i|span|strong|small|label)$/.test(element.localName) ? "inline" : "block");
            if (name==="box-sizing") return b.adjust ? "border-box" : "content-box";
            if (name==="width") return (b.adjust ? b.w : b.innerW)+"px";
            if (name==="height") return (b.adjust ? b.h : b.innerH)+"px";
            const edge=/^(margin|padding|border)-(left|right|top|bottom)(-width)?$/.exec(name);
            if (edge && (edge[1]==="border")===!!edge[3]) return b[edge[1]][edges.indexOf(edge[2])]+"px";
            return b.css[name] ?? "";
        }
        return new Proxy({getPropertyValue:name=>value(String(name))},{
            get(target,key) {
                if (typeof key!=="string" || key in target) return target[key];
                return value(key.replace(/[A-Z]/g,c=>"-"+c.toLowerCase()));
            },
            set() { throw new DOMException("Read-only style","NoModificationAllowedError"); }
        });
    }
    function rect(b) {
        return b ? new DOMRect(b.x,b.y-y,b.w,b.h) : new DOMRect();
    }
    function scroll(value,relative) {
        const n=Number(value);
        if (!boxes) layout();
        requested=y=Math.max(0,Math.min(bottom,Math.round((relative ? y : 0)+(Number.isFinite(n) ? n : 0))));
    }
    return {
        DOMRect, box, rect, scroll, computed,
        get y() { return y; },
        sync(top) { if (Number.isFinite(top)) y=Math.max(0,top); },
        cancel() { requested=undefined; },
        takeScroll() { const target=requested; requested=undefined; return target; },
        invalidate() { boxes=undefined; },
        styles(entries) { sheets=new Map(entries); boxes=undefined; }
    };
};
