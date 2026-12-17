// Synchronous block geometry in the isolated document process. No network,
// native window, local files or calls into the parent during script execution.
globalThis.__qhGeometry = function(dom) {
    "use strict";
    const {state,root,compileSelector,tester,matchesWidth,width,height}=dom;
    const edges=["top","right","bottom","left"];
    const skip=new Set(["head","base","link","meta","style","script","title","template","noscript"]);
    // These elements own inert or foreign browsing/model contexts. Author
    // styles below them must never enter this document's selector index.
    const inertStyleRoots=new Set(["template","iframe","noscript","svg","math","object"]);
    const dimensions=/^(?:(?:min-|max-)?(?:width|height)|box-sizing|display|flex-direction|flex-shrink|flex-wrap|overflow|overflow-x|transform|gap|column-gap|row-gap|line-height|font-size|margin(?:-(?:top|right|bottom|left))?|padding(?:-(?:top|right|bottom|left))?|border(?:-(?:top|right|bottom|left))?(?:-width|-style)?)$/;
    let boxes, bottom=0, y=0, requested, scriptPosition=false, sheets=new Map();
    // The host may permanently revoke either inline style surface after CSP
    // evaluation. These booleans are intentionally monotonic within a realm:
    // later page activity can never restore authority that was removed.
    let elementStyles=true, attributeStyles=true;
    let selectorTokens=new Set(), clipped=[];
    const inline=/^(a|b|em|i|span|strong|small|label)$/;
    // A small CSS arithmetic grammar. + and - require compatible dimensions,
    // a divisor must be a nonzero scalar. Never evaluate CSS as JavaScript.
    function calculated(value,basis) {
        const input=value.slice(5,-1);
        let pos=0;
        function spaces() {
            while (pos<input.length && /\s/.test(input[pos])) pos++;
        }
        function expr(depth,priority) {
            if (depth>12) return null;
            spaces();
            let term;
            if (input[pos]==="(") {
                pos++;
                term=expr(depth+1,0);
                if (input[pos++]!==")" || !term) return null;
            } else {
                const m=/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(px|rem|em|%|vw|vh)?/.exec(input.slice(pos));
                if (!m) return null;
                pos+=m[0].length;
                term={n:m[1] ? pixels(m[0],basis,NaN) : Number(m[0]), dimension:!!m[1]};
            }
            for (;;) {
                spaces();
                const op=input[pos];
                const p=op==="*" || op==="/" ? 2 : op==="+" || op==="-" ? 1 : 0;
                if (p<=priority) return term;
                if (p===1 && (!/\s/.test(input[pos-1]) || !/\s/.test(input[pos+1]))) return null;
                pos++;
                const rhs=expr(depth+1,p);
                if (!rhs) return null;
                if (p===1) {
                    if (term.dimension!==rhs.dimension) return null;
                    term.n+=op==="+" ? rhs.n : -rhs.n;
                } else if (op==="/") {
                    if (rhs.dimension || !rhs.n) return null;
                    term.n/=rhs.n;
                } else {
                    if (rhs.dimension && term.dimension) return null;
                    term.n*=rhs.n;
                    term.dimension ||= rhs.dimension;
                }
            }
        }
        const result=expr(0,0);
        return pos===input.length && result?.dimension && Math.abs(result.n)<=1e6 ? result.n : NaN;
    }


    function pixels(value, basis, fallback=0) {
        if (!value) return fallback;
        if (value.startsWith("calc(") && value.endsWith(")")) {
            const n=calculated(value,basis);
            return Number.isFinite(n) ? n : fallback;
        }
        if (value==="0") return 0;
        const match=/^([+-]?(?:\d+(?:\.\d*)?|\.\d+))(px|rem|em|%|vw|vh)$/.exec(value);
        if (!match) return fallback;
        const factor=match[2]==="px" ? 1 : match[2]==="%" ? basis/100 :
            match[2]==="vw" ? width()/100 : match[2]==="vh" ? height()/100 : 16;
        const n=Number(match[1])*factor;
        return Number.isFinite(n) && Math.abs(n)<=1e6 ? n : fallback;
    }
    function components(value) {
        if (!value.includes("(")) return value.split(/\s+/);
        const words=[];
        let depth=0, start=0;
        for (let i=0;i<value.length;i++) {
            if (value[i]==="(") depth++;
            else if (value[i]===")") depth--;
            else if (!depth && /\s/.test(value[i])) {
                if (start<i) words.push(value.slice(start,i));
                start=i+1;
            }
        }
        if (start<value.length) words.push(value.slice(start));
        return words;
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
            const words=components(value);
            if (/^(?:min-|max-)?(?:width|height)$/.test(key) && value!=="auto" &&
                !(key.startsWith("max-") && value==="none") &&
                !Number.isFinite(pixels(value,100,NaN))) continue;
            if (/^(?:min-|max-)?(?:width|height)$/.test(key) && value.startsWith("-") && +value!==0) continue;
            if (key==="overflow") {
                result.push(["overflow-x",words[0],important]);
            } else if (key==="gap") {
                if (words.length>2) continue;
                result.push(["row-gap",words[0],important],["column-gap",words[1] || words[0],important]);
            } else if (/^(margin|padding|border-width|border-style)$/.test(key)) {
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
    let lastRules;
    function indexRules(doc) {
        // Keep only the most recent ordered sheets. Content, media queries
        // and order can change even when no new link was inserted.
        const sources=[];
        let remaining=262144;
        function collect(text) {
            if (!text) return;
            sources.push(text.slice(0,remaining));
            remaining-=Math.min(remaining,text.length);
        }
        const todo=[doc];
        while (todo.length && remaining>0) {
            const n=todo.pop(), s=state(n), tag=s.tag ?? n.localName;
            if (elementStyles && tag==="style" && (!s.attrs.media || matchesWidth(s.attrs.media)))
                collect(n.textContent);
            if (tag==="link" && sheets.has(s.attrs.href) &&
                /(?:^|\s)stylesheet(?:\s|$)/i.test(s.attrs.rel) && (!s.attrs.media || matchesWidth(s.attrs.media)))
                collect(sheets.get(s.attrs.href));
            if (!inertStyleRoots.has(tag))
                for (let i=s.kids.length-1;i>=0;i--) if (state(s.kids[i]).type===1) todo.push(s.kids[i]);
        }
        if (lastRules && lastRules.viewport===width() && lastRules.sources.length===sources.length &&
            sources.every((s,i)=>s===lastRules.sources[i])) {
            // A tester can hold ancestor results from the previous DOM.
            for (const rules of lastRules.index.values())
                for (const rule of rules)
                    if (rule.plan) rule.match=tester(rule.plan,doc);
            selectorTokens=lastRules.tokens;
            return lastRules;
        }
        const index=new Map();
        selectorTokens=new Set();
        let count=0;
        function add(header,body) {
            // Reject whole unsupported lists before splitting. A comma inside
            // :is() or an attribute string must not introduce a global rule.
            // Only admit name escapes that preserve this list's separators.
            // In particular an escaped comma must never start another rule.
            if (header.length>1024 || !body ||
                !/^(?:[\w.#,*> \t\r\n-]|[^\x00-\x7f]|\\[@:\/\[\]%!+0-9a-fA-F])+$/.test(header)) return;
            const props=declarations(body);
            if (!props.length) return;
            for (const selector of header.split(",")) {
                if (count>=2048) return;
                let plan;
                try { plan=compileSelector(selector); } catch (_) { continue; }
                let rank=0, key="*";
                const parts=plan.groups[0];
                for (const part of parts) {
                    for (const [kind,value] of part.tests) {
                        if (kind==="tag" && value==="*") continue;
                        if (kind==="." || kind==="#") selectorTokens.add(kind+value);
                        rank+=kind==="#" ? 65536 : kind==="." ? 256 : 1;
                        if (part===parts.at(-1)) key=(kind==="tag" ? "" : kind)+value;
                    }
                }
                // Looking up a single class in the token index is the entire
                // match. Rechecking it would split the same class attribute
                // once per matching rule. Compounds still need a live tester.
                const indexed=parts.length===1 && parts[0].tests.length===1 && parts[0].tests[0][0]===".";
                if (!index.has(key)) index.set(key,[]);
                index.get(key).push({plan:indexed ? null : plan,rank,order:count++,
                                     match:indexed ? null : tester(plan,doc),props});
            }
        }
        function sheet(text) {
            const css=text.replace(/\/\*[\s\S]*?\*\//g,"");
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
        for (const text of sources) {
            if (count>=2048) break;
            sheet(text);
        }
        lastRules={sources,viewport:width(),index,tokens:selectorTokens,styles:new WeakMap()};
        return lastRules;
    }

    const emptyStyle=Object.create(null), zeros=Object.freeze([0,0,0,0]);
    function computeStyle(node,attrs,index,shared) {
        // Matching still reads the live DOM. Identical matched rule
        // sequences within this pass share the same immutable declarations.
        const matched=[];
        let keyList="";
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
        const firstClass=keys.length;
        if (attrs.class) for (const item of attrs.class.split(/[ \t\n\f\r]+/)) keys.push("."+item);
        for (let i=0;i<keys.length;i++) {
            const rules=index.get(keys[i]);
            if (rules) for (const rule of rules)
                if (rule.match ? rule.match(node) : i>=firstClass) {
                    matched.push(rule);
                    keyList+=rule.order+",";
                }
        }
        const inline=attributeStyles ? attrs.style || "" : "";
        if (!inline && !keyList) return emptyStyle;
        const cacheable=inline.length<=256 && keyList.length<=512;
        const key=cacheable ? keyList+";"+inline : null;
        if (cacheable && shared.has(key)) return shared.get(key);
        for (const rule of matched) apply(rule.props,rule.rank*2048+rule.order);
        if (inline) apply(declarations(inline),2**42);
        if (cacheable && shared.size<1024) shared.set(key,props);
        return props;
    }

    // Block flow in CSS pixels. Measure explicit sizes and insets before
    // descending. Auto heights follow the children, with a line-height
    // estimate for text whose native glyphs are not available in the realm.
    function layout() {
        const doc=root(), {index,styles}=indexRules(doc), fresh=new WeakMap();
        let extent=0, visited=0;
        const outside=[], shared=new Map();
        function block(node,x,y,available,parentHeight,depth,priorMargin=0,flexItem=false,parentKey) {
            if (depth>64 || ++visited>10000) throw new RangeError("Layout limit");
            const s=state(node), attrs=s.attrs, tag=node.localName;
            if (skip.has(tag) || (attrs.popover!==undefined && !s.popoverOpen) ||
                (tag==="input" && attrs.type==="hidden") ||
                (tag==="dialog" && attrs.open===undefined)) return 0;
            // indexRules admits only tag, class and ID tests joined by child
            // or descendant combinators. Propagate a new identity down the
            // subtree if any of those inputs changed, including a move.
            // An inline size edit changes only this node's declarations.
            // Recompute actual boxes on every layout, including percentages.
            let entry=styles.get(node);
            if (!entry || entry.parentKey!==parentKey || entry.tag!==tag ||
                entry.id!==attrs.id || entry.classes!==attrs.class) {
                entry={parentKey,key:{},tag,id:attrs.id,classes:attrs.class};
                styles.set(node,entry);
            }
            if (!entry.css || entry.inline!==attrs.style) {
                entry.css=computeStyle(node,attrs,index,shared);
                entry.inline=attrs.style;
            }
            const css=entry.css;
            if (css.display==="none" || (attrs.hidden!==undefined && !css.display)) return 0;
            // Only styled margins can be adjusted for auto positioning.
            const bare=tag!=="body" && !s.popoverOpen && css===emptyStyle;
            const margin=bare ? zeros : edges.map(k=>pixels(css["margin-"+k],available,tag==="body" && css["margin-"+k]===undefined ? 8 : 0));
            const padding=bare ? zeros : edges.map(k=>Math.max(0,pixels(css["padding-"+k],available,s.popoverOpen ? 4 : 0)));
            const border=bare ? zeros : edges.map(k=>{
                const style=css["border-"+k+"-style"] ?? (s.popoverOpen ? "solid" : "");
                return !style || style==="none" || style==="hidden" ? 0 :
                    Math.max(0,Math.floor(pixels(css["border-"+k+"-width"],available,3)));
            });
            const [pt,pr,pb,pl]=bare ? zeros : padding.map((n,i)=>n+border[i]);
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
            const w=bare ? Math.max(0,available) : dimension("width",available,pl+pr,available-margin[1]-margin[3]);
            let h=bare ? undefined : dimension("height",parentHeight,pt+pb,undefined);
            const leftAuto=css["margin-left"]==="auto", rightAuto=css["margin-right"]==="auto";
            if (leftAuto) margin[3]=Math.max(0,available-w-margin[1])/(rightAuto ? 2 : 1);
            // Collapse adjoining vertical margins of ordinary flow siblings.
            const collapsed=Math.max(0,priorMargin,margin[0])+Math.min(0,priorMargin,margin[0]);
            const before=collapsed-priorMargin;
            // A translation moves the coordinate space of the entire subtree,
            // without moving the next sibling or changing the element size.
            const shift=bare ? null : /^translatex\(\s*([^()]+?)\s*\)$/.exec(css.transform);
            const dx=shift ? pixels(shift[1],w,NaN) : NaN;
            const left=x+margin[3]+(Number.isFinite(dx) ? dx : 0), top=y+before;
            const content=w-pl-pr;
            const flex=css.display==="flex" || css.display==="inline-flex";
            const row=flex && css["flex-direction"]!=="column";
            const gap=bare ? 0 : Math.max(0,pixels(css[row ? "column-gap" : "row-gap"],content));
            let flow=0, across=0, previous=0, hasChild=false, onLine=false;
            for (const child of s.kids) {
                const item=state(child);
                if (item.type===1) {
                    const spacing=flex && hasChild ? gap : 0;
                    const used=block(child,left+pl+(row ? across+spacing : 0),top+pt+(row ? 0 : flow+spacing),
                        content,h===undefined ? NaN : h-pt-pb,depth+1,flex ? 0 : previous,flex,entry.key);
                    const placed=fresh.get(child);
                    if (!placed) continue;
                    // Clip whole, non-shrinking children of a translated strip
                    // only when its parent explicitly clips horizontal overflow.
                    // Partially intersecting children still need native drawing.
                    if ((css["overflow-x"]==="hidden" || css["overflow-x"]==="clip") &&
                        placed.strip && w>border[1]+border[3]) {
                        const start=left+border[3], end=left+w-border[1];
                        const panels=item.kids.filter(n=>fresh.has(n));
                        // Intrinsic widths depend on native text and image sizes.
                        // One unknown panel also changes all following positions.
                        const fixed=panels.every(n=>{
                            const panel=fresh.get(n);
                            return panel.css["flex-shrink"]==="0" &&
                                pixels(panel.css.width,placed.innerW,NaN)>0;
                        });
                        if (fixed) {
                            for (const panel of panels) {
                                const pos=fresh.get(panel);
                                if (pos.w>0 && (pos.x+pos.w<=start || pos.x>=end)) outside.push(state(panel).id);
                            }
                        }
                    }
                    if (row) {
                        across+=spacing+placed.margin[3]+placed.w+placed.margin[1];
                        flow=Math.max(flow,used);
                    } else flow+=spacing+used;
                    previous=placed.margin[2];
                    hasChild=true;
                    onLine=false;
                } else if (item.type===3 && !onLine && /\S/.test(item.data)) {
                    const size=pixels(css["font-size"],available,16);
                    const multiplier=Number(css["line-height"]);
                    flow+=Math.max(0,pixels(css["line-height"],size,Number.isFinite(multiplier) ?
                        Math.min(1e6,multiplier*size) : Math.round(size*1.2)));
                    onLine=true;
                    previous=0;
                }
            }
            if (h===undefined) h=bare ? Math.max(0,flow) : dimension("height",parentHeight,pt+pb,flow+pt+pb);
            const line=!flexItem && (css.display==="inline" || (!css.display && inline.test(tag)));
            const strip=row && Number.isFinite(dx) && (!css["flex-direction"] || css["flex-direction"]==="row") &&
                (!css["flex-wrap"] || css["flex-wrap"]==="nowrap");
            fresh.set(node,{x:left,y:top,w,h,css,margin,padding,border,adjust,strip,line,innerW:content,innerH:h-pt-pb,
                clientW:line ? 0 : w-border[1]-border[3],clientH:line ? 0 : h-border[0]-border[2]});
            extent=Math.max(extent,top+h);
            return before+h+margin[2];
        }
        let flow=0;
        for (const el of state(doc).kids) if (state(el).type===1)
            flow+=block(el,0,flow,width(),height(),1);
        boxes=fresh;
        clipped=outside;
        bottom=Math.max(0,Math.max(extent,flow)-height());
        if (scriptPosition) y=Math.min(y,bottom);
        if (requested!==undefined) requested=y;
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
        if (!boxes) layout();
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
                (inline.test(element.localName) ? "inline" : "block");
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
    // A slider can alternate read/write on every child. Only discard
    // measurements for attributes used by this layout or its selectors.
    function changed(node,name,oldValue,value) {
        if (!boxes || !state(node).connected || state(node).owner!==root()) return;
        if (name==="class") {
            const before=new Set((oldValue || "").split(/[\t\n\f\r ]+/));
            const after=new Set((value || "").split(/[\t\n\f\r ]+/));
            for (const token of before)
                if (!after.has(token) && selectorTokens.has("."+token)) { boxes=undefined; return; }
            for (const token of after)
                if (!before.has(token) && selectorTokens.has("."+token)) { boxes=undefined; return; }
        } else if (name==="id") {
            if (selectorTokens.has("#"+oldValue) || selectorTokens.has("#"+value)) boxes=undefined;
        } else if (name==="style" || name==="hidden" || name==="open" || name==="type" || name==="popover" ||
                   name==="media" || (node.localName==="link" && (name==="href" || name==="rel"))) {
            boxes=undefined;
        }
    }
    function rect(b) {
        return b ? new DOMRect(b.x,b.y-y,b.w,b.h) : new DOMRect();
    }
    function scroll(value,relative) {
        const n=Number(value);
        if (!boxes) layout();
        // A native offset beyond the estimated height is real (e.g. wrapped
        // glyphs). Keep relative movement there and let the clip view clamp it.
        const limit=relative && y>bottom ? 16_777_216 : bottom;
        scriptPosition=limit===bottom;
        requested=y=Math.max(0,Math.min(limit,Math.round((relative ? y : 0)+(Number.isFinite(n) ? n : 0))));
    }
    return {
        DOMRect, box, rect, scroll, computed, changed,
        clippedItems() { if (!boxes) layout(); return clipped.slice(); },
        get y() { if (scriptPosition && !boxes) layout(); return y; },
        sync(top) { if (Number.isFinite(top)) { y=Math.max(0,top); scriptPosition=false; } },
        cancel() { requested=undefined; },
        takeScroll() {
            if (requested!==undefined && !boxes) layout();
            const target=requested;
            requested=undefined;
            return target;
        },
        invalidate(node) {
            if (boxes && (!node || (state(node).connected && state(node).owner===root()))) boxes=undefined;
        },
        styles(entries) { sheets=new Map(entries); boxes=undefined; },
        restrictStyles(elements,attributes) {
            // Invalid or omitted decisions fail closed. Passing true can keep
            // an open channel, but cannot reopen a channel already revoked.
            const nextElements=elementStyles && elements===true;
            const nextAttributes=attributeStyles && attributes===true;
            if (nextElements!==elementStyles || nextAttributes!==attributeStyles) {
                elementStyles=nextElements;
                attributeStyles=nextAttributes;
                lastRules=undefined;
                boxes=undefined;
            }
            return elementStyles || attributeStyles;
        }
    };
};
