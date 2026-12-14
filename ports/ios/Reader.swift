import Foundation
import libxml2

enum AccessRefused: Int, Error {
    case forbidden = 403, tooManyRequests = 429
    case verification = -1 // Derived from the document, never an HTTP status.

    func advice(search: Bool) -> String {
        let reason: String
        switch self {
        case .forbidden: reason = "Webbplatsen nekade åtkomst."
        case .tooManyRequests: reason = "Webbplatsen har fått för många förfrågningar. Försök igen senare."
        case .verification: reason = "Webbplatsen kräver verifiering. Läsläget kan inte genomföra den."
        }
        return reason + (search ? " Du kan välja Byt sökmotor och sedan trycka på Sök." : "")
    }
}

struct Tab: Identifiable {
    let id = UUID()
    var history = [(url:URL,query:String?,refusal:AccessRefused?,siteSearch:Bool)]()
    var index = -1
    var url: URL? { index < 0 ? nil : history[index].url }
    var query: String? { index < 0 ? nil : history[index].query }
    var isSiteSearch: Bool { index >= 0 && history[index].siteSearch }
    // Returning to a refused entry should not send the search again.
    var refusal: AccessRefused? {
        get { index < 0 ? nil : history[index].refusal }
        set { if history.indices.contains(index) { history[index].refusal = newValue } }
    }
    mutating func visit(_ url: URL, query: String? = nil, siteSearch: Bool = false) {
        if url == self.url {
            history[index]=(url,query,nil,siteSearch)
            return
        }
        history.removeSubrange((index+1)...)
        history.append((url,query,nil,siteSearch))
        if history.count > 100 { history.removeFirst() }
        index = history.count - 1
    }

    mutating func follow(_ url: URL, continuation: Bool) {
        guard continuation, history.indices.contains(index) else { visit(url); return }
        history.removeSubrange((index+1)...)
        history[index]=(url,nil,nil,false)
    }

    mutating func loaded(_ page: ReaderPage) -> URL {
        // Keep the original search, not a redirected verification token.
        refusal = page.refusal
        if refusal == nil { history[index].url = page.url }
        // Display the actual document origin while its rows are on screen.
        return page.url
    }
}

struct Row: Identifiable {
    let id: Int
    let text: String
    let link: URL?
    let heading: Bool
    var continuation = false
}

struct ReaderPage {
    let url: URL
    let rows: [Row]
    var panels = [Row]()
    var refusal: AccessRefused? = nil
    var siteSearch: SiteSearch? = nil
}

func secure(_ url: URL?) -> URL? {
    guard let u = url?.absoluteURL, u.scheme?.lowercased() == "https",
          let host=u.host, !host.isEmpty, u.user == nil, u.password == nil,
          host.allSatisfy({ $0.isLetter || $0.isNumber || "-.[]:".contains($0) }),
          (1...65535).contains(u.port ?? 443), u.absoluteString.utf8.count <= 4096 else { return nil }
    return u
}

private func sameOrigin(_ url: URL, _ origin: URL) -> Bool {
    secure(url) != nil && secure(origin) != nil &&
        url.host?.lowercased() == origin.host?.lowercased() && (url.port ?? 443) == (origin.port ?? 443)
}

// An HTML search stays on the site, even when the input resembles a URL.
// Never read a prefilled value or send this input to the user's web search provider.
struct SiteSearch: Equatable {
    fileprivate let action: URL
    fileprivate let name: String

    var label: String {
        "Sök på " + (action.host ?? "") + (action.port.map { ":\($0)" } ?? "")
    }

    var fieldLabel: String {
        "Sökord på " + (action.host ?? "") + (action.port.map { ":\($0)" } ?? "")
    }

    func destination(_ raw: String) -> URL? {
        guard raw.utf8.count <= 4096, raw.rangeOfCharacter(from:.controlCharacters) == nil else { return nil }
        let value=raw.trimmingCharacters(in:.whitespacesAndNewlines)
        let allowed=CharacterSet(charactersIn:"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789*-._")
        guard !value.isEmpty, let encoded=value.addingPercentEncoding(withAllowedCharacters:allowed),
              var parts=URLComponents(url:action,resolvingAgainstBaseURL:true) else { return nil }
        if parts.path.isEmpty { parts.path="/" }
        parts.percentEncodedQuery=name+"="+encoded.replacingOccurrences(of:"%20",with:"+")
        parts.fragment=nil
        guard let url=parts.url, sameOrigin(url,action) else { return nil }
        return url
    }
}

func address(_ raw: String) -> URL? {
    let s = raw.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !s.isEmpty, !s.hasPrefix("/"), !s.contains("\\") else { return nil }
    return secure(URL(string:s.contains("://") ? s : "https://" + s))
}

enum SearchEngine: String, CaseIterable {
    case mojeek = "Mojeek"
    case qwant = "Qwant"
    case duckDuckGo = "DuckDuckGo"
    case google = "Google"

    private var prefix: String {
        switch self {
        case .mojeek: return "https://www.mojeek.com/search?q="
        case .qwant: return "https://www.qwant.com/?q="
        case .duckDuckGo: return "https://html.duckduckgo.com/html/?q="
        case .google: return "https://www.google.com/search?q="
        }
    }

    // Keep the search button and address dispatch in sync, including headings
    // such as "S:t" and quantities in natural-language queries.
    private static func isSearchPhrase(_ text: String) -> Bool {
        guard !text.contains("@"), !text.contains("=") else { return false }
        let words = text.split(whereSeparator: { $0.isWhitespace })
        guard words.count > 1, words[0].lowercased() != "localhost" else { return false }
        for (index, word) in words.enumerated() {
            if word.contains("/") || word.contains(":") || word.contains("%") {
                // Fractions, percentages, times, and inflected abbreviations like EU:s.
                guard word.range(of: #"^(?:[0-9]+/[0-9]+|[0-9]+(?:[.,][0-9]+)?%|[0-9]{1,2}:[0-5][0-9]|\p{Lu}{1,5}:\p{Ll}{1,2})[?,!]?$"#,
                                 options: .regularExpression) != nil else { return false }
            } else if index == 0 && word.contains(".") {
                // A short abbreviation followed by prose, never a dotted hostname.
                guard word.lowercased() != "www.",
                      word.range(of: #"^(?:\p{L}{1,4}\.)+$"#, options: .regularExpression) != nil else { return false }
            }
        }
        return true
    }

    static func isQuery(_ raw: String) -> Bool {
        guard raw.utf8.count <= 4096, raw.rangeOfCharacter(from:.controlCharacters) == nil else { return false }
        let s = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let start = s.first, !"~#?".contains(start), !s.contains("\\"), !s.contains("@"),
              !s.replacingOccurrences(of:" = ",with:" ").contains("=") else { return false }
        let first = s.prefix { !$0.isWhitespace }
        guard first.lowercased() != "localhost" else { return false }
        if first.contains(".") || s.contains(where: { ":/%".contains($0) }) {
            return isSearchPhrase(s)
        }
        return true
    }

    // Only the explicit user action submits a query. Links and redirects use secure().
    func destination(_ raw: String) -> URL? {
        guard raw.utf8.count <= 4096, raw.rangeOfCharacter(from:.controlCharacters) == nil else { return nil }
        let s = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard Self.isQuery(s) else { return address(s) }
        let allowed = CharacterSet(charactersIn:"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~")
        guard let encoded = s.addingPercentEncoding(withAllowedCharacters:allowed) else { return nil }
        return secure(URL(string:prefix+encoded))
    }
}

private func attribute(_ node: xmlNodePtr, _ key: String) -> String? {
    guard let value=xmlGetProp(node,key) else { return nil }
    defer { xmlFree(value) }
    return String(cString:value)
}

// Link targets need the first active base even when the element is in the
// unpainted head or after the link. Match every enforcing base-uri policy.
private func linkBase(_ root: xmlNodePtr?, page: URL, policy: String?) -> URL {
    var restricted=false, blocked=false
    func enforce(_ policy: String) {
        for rule in policy.split(whereSeparator:{ $0=="," || $0==";" }) {
            let tokens=rule.lowercased().split(whereSeparator:{ $0.isWhitespace })
            if tokens.first=="base-uri" {
                restricted=true
                if !tokens.dropFirst().contains("'self'") { blocked=true }
            }
        }
    }
    if let policy { enforce(policy) }
    var first: String?
    func inspect(_ start: xmlNodePtr?, _ depth: Int, _ hidden: Bool) {
        var cursor=start
        while let node=cursor, !blocked {
            cursor=node.pointee.next
            guard node.pointee.type==XML_ELEMENT_NODE, let name=node.pointee.name else { continue }
            guard depth<128 else { blocked=true; return }
            let tag=String(cString:name).lowercased()
            switch tag {
            case "template","script","style","iframe","svg","math","object","textarea","title":
                continue
            case "meta":
                if attribute(node,"http-equiv")?.trimmingCharacters(in:.whitespacesAndNewlines).lowercased()=="content-security-policy" {
                    enforce(attribute(node,"content") ?? "")
                }
            default: break
            }
            let skip=hidden || xmlHasProp(node,"hidden") != nil || xmlHasProp(node,"popover") != nil
            if tag=="base", !skip, first==nil, xmlHasProp(node,"href") != nil {
                first=attribute(node,"href") ?? ""
            }
            inspect(node.pointee.children,depth+1,skip)
        }
    }
    inspect(root,0,false)
    guard !blocked, let href=first?.trimmingCharacters(in:.whitespacesAndNewlines),
          !href.isEmpty, !href.contains("\\"), href.rangeOfCharacter(from:.controlCharacters)==nil,
          let resolved=secure(URL(string:href,relativeTo:page)) else { return page }
    if restricted && (page.scheme?.lowercased() != "https" ||
                      resolved.host?.lowercased() != page.host?.lowercased() ||
                      (resolved.port ?? 443) != (page.port ?? 443)) { return page }
    return resolved
}

// Keep link offers in step with host/csp.py allows_link_offer. Site search
// additionally requires every explicit form-action to include 'self'.
private func allowsNavigation(_ header: String?, form: Bool = false) -> Bool {
    guard let header else { return true }
    let known: Set<String> = [
        "default-src","script-src","script-src-elem","script-src-attr","connect-src","img-src",
        "style-src","style-src-elem","style-src-attr","base-uri","form-action","font-src",
        "frame-src","child-src","object-src","worker-src","media-src","manifest-src","frame-ancestors",
        "upgrade-insecure-requests","block-all-mixed-content","report-to","report-uri"
    ]
    guard header.utf8.allSatisfy({ $0==9 || (32...126).contains($0) }) else { return false }
    for policy in header.split(separator:",",omittingEmptySubsequences:false) {
        var seen=Set<String>()
        for directive in policy.split(separator:";") {
            let tokens=directive.split(whereSeparator:{ $0.isWhitespace })
            guard let token=tokens.first else { continue }
            let name=token.lowercased()
            guard known.contains(name), seen.insert(name).inserted else { return false }
            if form && name=="form-action" {
                let sources=tokens.dropFirst().map { $0.lowercased() }
                if !sources.contains("'self'") || sources.contains("'none'") { return false }
            }
        }
        guard !seen.isEmpty else { return false }
    }
    return true
}

// Offer just one explicit GET search. This walk is independent of the text
// row limit: a later base, policy or associated input must still veto it.
private func siteSearch(_ root: xmlNodePtr?, page: URL, policy: String?) -> SiteSearch? {
    guard secure(page) != nil, allowsNavigation(policy,form:true) else { return nil }
    func has(_ node: xmlNodePtr, _ names: [String]) -> Bool {
        names.contains { xmlHasProp(node,$0) != nil }
    }
    func blocked(_ node: xmlNodePtr) -> Bool {
        has(node,["hidden","inert","disabled","style","popover","popovertarget","popovertargetaction"]) || attribute(node,"aria-hidden")?.lowercased()=="true"
            || attribute(node,"aria-disabled")?.lowercased()=="true"
    }
    func hasOverride(_ node: xmlNodePtr) -> Bool {
        var cursor=node.pointee.properties
        while let attr=cursor {
            let key=String(cString:attr.pointee.name).lowercased()
            if key.hasPrefix("form") || key.hasPrefix("on") { return true }
            cursor=attr.pointee.next
        }
        return false
    }
    let inert: Set<String> = ["head","script","style","template","iframe","svg","math","object","noscript",
                            "textarea","select","button","datalist","output","dialog","details","a"]
    func candidate(_ form: xmlNodePtr, _ depth: Int) -> SiteSearch? {
        guard !hasOverride(form), !has(form,["target","novalidate"]),
              (attribute(form,"method") ?? "get").lowercased()=="get",
              (attribute(form,"accept-charset") ?? "utf-8").lowercased()=="utf-8",
              (attribute(form,"enctype") ?? "application/x-www-form-urlencoded").lowercased()=="application/x-www-form-urlencoded"
        else { return nil }
        let raw=attribute(form,"action") ?? ""
        guard raw.utf8.count<=4096, !raw.hasPrefix("//"),
              raw.utf8.allSatisfy({ (33...126).contains($0) }), !raw.contains(where:{ "\\?#".contains($0) }),
              let action=raw.isEmpty ? page : secure(URL(string:raw,relativeTo:page)),
              sameOrigin(action,page) else { return nil }
        let searchRole=attribute(form,"role")?.lowercased()=="search"
        var name: String?, submit=false
        func controls(_ first: xmlNodePtr?, _ depth: Int, _ hidden: Bool) -> Bool {
            guard depth<128 else { return false }
            var cursor=first
            while let node=cursor {
                cursor=node.pointee.next
                guard node.pointee.type==XML_ELEMENT_NODE else { continue }
                let tag=String(cString:node.pointee.name).lowercased()
                let skip=hidden || blocked(node) || tag=="svg" || tag=="a"
                if tag=="input" || tag=="button" {
                    guard !skip, !hasOverride(node) else { return false }
                    let type=(attribute(node,"type") ?? (tag=="button" ? "submit" : "text")).lowercased()
                    if type=="submit" {
                        guard !submit, !has(node,["name"]) else { return false }
                        submit=true
                    } else {
                        guard tag=="input", type=="search" || (type=="text" && searchRole), name==nil,
                              !has(node,["readonly","dirname","pattern","maxlength","minlength","list","multiple"]),
                              let key=attribute(node,"name"),
                              key.range(of:#"\A[A-Za-z_][A-Za-z0-9._-]{0,63}\z"#,options:.regularExpression) != nil
                        else { return false }
                        name=key
                    }
                } else if tag=="form" || (tag != "a" && tag != "svg" && inert.contains(tag)) { return false }
                if !controls(node.pointee.children,depth+1,skip || tag=="button") { return false }
            }
            return true
        }
        guard controls(form.pointee.children,depth+1,false), let name else { return nil }
        return SiteSearch(action:action,name:name)
    }
    var offer: SiteSearch?
    func inspect(_ first: xmlNodePtr?, _ depth: Int, _ hidden: Bool) -> Bool {
        guard depth<128 else { return false }
        var cursor=first
        while let node=cursor {
            cursor=node.pointee.next
            guard node.pointee.type==XML_ELEMENT_NODE else { continue }
            let tag=String(cString:node.pointee.name).lowercased()
            if tag=="base" || has(node,["form"]) { return false }
            if tag=="meta", let equiv=attribute(node,"http-equiv")?.trimmingCharacters(in:.whitespacesAndNewlines).lowercased(),
               equiv != "content-type" { return false }
            let skip=hidden || inert.contains(tag) || blocked(node)
            if tag=="form", !skip, let search=candidate(node,depth) {
                // Responsive layouts often repeat one form for different widths.
                guard offer==nil || offer==search else { return false }
                offer=search
            }
            if !inspect(node.pointee.children,depth+1,skip || tag=="form") { return false }
        }
        return true
    }
    return inspect(root,0,false) ? offer : nil
}

private func immediateHTTPS(_ content: String, from page: URL) -> URL? {
    let source=content.trimmingCharacters(in:.whitespacesAndNewlines)
    guard let start=source.range(of:#"^0+(?:\.0+)?\s*;\s*url\s*=\s*"#,options:[.regularExpression,.caseInsensitive]) else { return nil }
    var raw=String(source[start.upperBound...])
    if let quote=raw.first, quote=="'" || quote=="\"" {
        guard raw.count>1, raw.last==quote else { return nil }
        raw=String(raw.dropFirst().dropLast())
    }
    guard raw.utf8.count<=4096, raw.lowercased().hasPrefix("https://"),
          !raw.contains(where:{ $0.isWhitespace || "'\"\\".contains($0) }),
          raw.range(of:#"[;,]url="#,options:[.regularExpression,.caseInsensitive])==nil,
          let url=secure(URL(string:raw)), url.absoluteString==raw,
          let host=url.host, host.utf8.allSatisfy({ $0<128 }) else { return nil }
    let authority=raw.dropFirst(8).prefix { !"/?#".contains($0) }
    guard authority==host+(url.port.map { ":\($0)" } ?? "") else { return nil }
    func key(_ url: URL) -> String? {
        guard var parts=URLComponents(url:url.standardized,resolvingAgainstBaseURL:true) else { return nil }
        parts.fragment=nil
        parts.host=parts.host?.lowercased()
        parts.scheme=parts.scheme?.lowercased()
        if parts.port==443 { parts.port=nil }
        if parts.path.isEmpty { parts.path="/" }
        return parts.string
    }
    guard let target=key(url), let current=key(page), target != current else { return nil }
    return url
}

// Only the empty document shell qualifies. Forms, images, verification
// widgets, templates and CSS-only content must not become a substitute link.
private func continuationRows(_ root: xmlNodePtr?, page: URL, policy: String?) -> [Row] {
    guard allowsNavigation(policy) else { return [] }
    var target: URL?, title: String?
    func inspect(_ start: xmlNodePtr?, depth: Int) -> Bool {
        guard depth<16 else { return false }
        var cursor=start
        while let node=cursor {
            cursor=node.pointee.next
            if node.pointee.type==XML_COMMENT_NODE { continue }
            if node.pointee.type==XML_TEXT_NODE, let text=node.pointee.content,
               String(cString:text).allSatisfy({ $0.isWhitespace }) { continue }
            guard node.pointee.type==XML_ELEMENT_NODE, let name=node.pointee.name,
                  xmlHasProp(node,"hidden")==nil, xmlHasProp(node,"popover")==nil else { return false }
            switch String(cString:name).lowercased() {
            case "html","head","body","noscript":
                guard inspect(node.pointee.children,depth:depth+1) else { return false }
            case "script":
                // Scripts are inert here. Never infer destinations from their text.
                if xmlHasProp(node,"src") != nil { return false }
            case "title":
                guard title==nil, let value=xmlNodeGetContent(node) else { return false }
                defer { xmlFree(value) }
                let text=String(cString:value).split(whereSeparator:{ $0.isWhitespace }).joined(separator:" ")
                guard text.range(of:#"captcha|verif|challenge|robot|human|människa|just a moment|security check|säkerhetskontroll"#,
                                 options:[.regularExpression,.caseInsensitive])==nil else { return false }
                title=String(text.prefix(256))
            case "meta":
                guard let equiv=xmlGetProp(node,"http-equiv") else { continue }
                defer { xmlFree(equiv) }
                let kind=String(cString:equiv).trimmingCharacters(in:.whitespacesAndNewlines).lowercased()
                if kind=="content-type" { continue }
                // Decline meta CSP and unsupported header equivalents.
                guard kind=="refresh", target==nil, let content=xmlGetProp(node,"content") else { return false }
                defer { xmlFree(content) }
                guard let url=immediateHTTPS(String(cString:content),from:page) else { return false }
                target=url
            default: return false
            }
        }
        return true
    }
    guard inspect(root,depth:0), let target, let host=target.host else { return [] }
    var rows=[Row]()
    if let title, !title.isEmpty { rows.append(Row(id:0,text:title,link:nil,heading:true)) }
    let authority=host+(target.port.map { ":\($0)" } ?? "")
    rows.append(Row(id:rows.count,text:"Fortsätt till "+authority,link:target,heading:false,continuation:true))
    return rows
}

private func documentTitle(_ root: xmlNodePtr?) -> String {
    func child(_ parent: xmlNodePtr?, _ tag: String) -> xmlNodePtr? {
        var cursor=parent?.pointee.children
        while let node=cursor {
            cursor=node.pointee.next
            if node.pointee.type==XML_ELEMENT_NODE, let name=node.pointee.name,
               String(cString:name).lowercased()==tag, xmlHasProp(node,"hidden")==nil { return node }
        }
        return nil
    }
    guard let title=child(child(root,"head"),"title"), let value=xmlNodeGetContent(title) else { return "" }
    defer { xmlFree(value) }
    return String(cString:value)
}

private func parseDocument(_ data: Data, base: URL, policy: String?) -> (title:String,rows:[Row],panels:[Row],siteSearch:SiteSearch?,panelPrompt:Bool) {
    guard !data.isEmpty, data.count <= 2_000_000 else { return ("",[],[],nil,false) }
    let flags = HTML_PARSE_NONET.rawValue | HTML_PARSE_NOERROR.rawValue | HTML_PARSE_NOWARNING.rawValue
    guard let context=htmlNewParserCtxt() else { return ("",[],[],nil,false) }
    defer { htmlFreeParserCtxt(context) }
    // Older HTML parsers flag even <main> and <nav> as unknown tags.
    // Observe *all* errors on this parser, not just the last one: an HTML5
    // tag after a duplicate action must not turn a rejected form back on.
    struct Diagnostics {
        var tolerated=false, malformed=false
        var end: endElementSAXFunc?
        var lastEnd = -1
        var closed = Set<xmlNodePtr>()
    }
    var diagnostics=Diagnostics()
    context.pointee.sax.pointee.initialized=XML_SAX2_MAGIC
    // libxml2 also ends open elements implicitly at EOF. Require an actual
    // closing token before moving the subtree away from the article.
    diagnostics.end=context.pointee.sax.pointee.endElement
    context.pointee.sax.pointee.endElement={ opaque,name in
        guard let parser=opaque?.assumingMemoryBound(to:xmlParserCtxt.self),
              let result=parser.pointee._private?.assumingMemoryBound(to:Diagnostics.self) else { return }
        defer { result.pointee.end?(opaque,name) }
        guard let name, let node=parser.pointee.node, let input=parser.pointee.input?.pointee,
              let start=input.base, let end=input.cur else { return }
        let offset=end-start
        guard offset != result.pointee.lastEnd else { return }
        result.pointee.lastEnd=offset
        guard offset>=4, xmlHasProp(node,"popover") != nil else { return }
        let consumed=UnsafeBufferPointer(start:start,count:offset)
        guard consumed.last==62 else { return } // >
        var i=offset-1
        while i>0 && [9,10,12,13,32].contains(consumed[i-1]) { i-=1 }
        let tag=String(cString:name).lowercased()
        let first=i-tag.utf8.count
        guard first>=2, consumed[first-2]==60, consumed[first-1]==47 else { return } // </
        if String(decoding:consumed[first..<i],as:UTF8.self).lowercased()==tag {
            result.pointee.closed.insert(node)
        }
    }
    context.pointee.sax.pointee.serror={ opaque,error in
        guard let error, let parser=opaque?.assumingMemoryBound(to:xmlParserCtxt.self),
              let result=parser.pointee._private?.assumingMemoryBound(to:Diagnostics.self) else { return }
        let code=error.pointee.code
        let detail=error.pointee.str1.map { String(cString:$0) } ?? ""
        // A duplicate id cannot associate an input here: any form= vetoes
        // the offer. Keep rejecting repairs of action, method and controls.
        let insideHead=parser.pointee.node?.pointee.name.map { String(cString:$0)=="head" } ?? false
        if code==Int32(XML_HTML_UNKNOWN_TAG.rawValue) ||
           (code==Int32(XML_ERR_ATTRIBUTE_REDEFINED.rawValue) && detail=="id") ||
           (code==Int32(XML_ERR_TAG_NAME_MISMATCH.rawValue) && ["h1","h2","h3","h4","h5","h6"].contains(detail)) ||
           (code==Int32(XML_ERR_ENTITYREF_SEMICOL_MISSING.rawValue) && insideHead) {
            result.pointee.tolerated=true
        } else { result.pointee.malformed=true }
    }
    guard let doc = data.withUnsafeBytes({ buf in
        withUnsafeMutablePointer(to:&diagnostics) { state in
            context.pointee._private=UnsafeMutableRawPointer(state)
            defer { context.pointee._private=nil }
            return htmlCtxtReadMemory(context,buf.baseAddress!.assumingMemoryBound(to:CChar.self), Int32(data.count), nil, "UTF-8", Int32(flags))
        }
    }) else { return ("",[],[],nil,false) }
    defer { xmlFreeDoc(doc) }
    let targetBase=linkBase(xmlDocGetRootElement(doc),page:base,policy:policy)
    var rows = [Row](), panels = [Row](), buffer = "", hasForm=false
    var panelRowsSeen=0, panelPrompt=false
    let hiddenStyle=#"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse))\s*(?:!\s*important)?\s*(?:;|$)"#
    func flush(_ link: URL?, _ heading: Bool, _ panel: Bool) {
        let value = buffer.split(whereSeparator: { $0.isWhitespace }).joined(separator:" ")
        buffer = ""
        guard !value.isEmpty else { return }
        if panel {
            // Check before later article rows can displace an instruction.
            if panelRowsSeen<80 && link==nil && verificationText(value) { panelPrompt=true }
            panelRowsSeen+=1
            if rows.count+panels.count < 500 {
                panels.append(Row(id:500+panels.count,text:value,link:link,heading:heading))
            }
        } else if rows.count < 500 {
            if rows.count+panels.count==500 { panels.removeLast() }
            rows.append(Row(id:rows.count,text:value,link:link,heading:heading))
        }
    }
    func walk(_ start: xmlNodePtr?, _ link: URL?, _ heading: Bool, _ depth: Int, _ panel: Bool, _ inactive: Bool) {
        guard depth < 128 else { return }
        var cursor = start
        while let node = cursor, rows.count < 500, !panel || panels.count < 500 {
            cursor = node.pointee.next
            if node.pointee.type == XML_TEXT_NODE, let text = node.pointee.content {
                buffer += String(cString:text)
                continue
            }
            guard node.pointee.type == XML_ELEMENT_NODE, let name = node.pointee.name else { continue }
            let tag = String(cString:name).lowercased()
            if tag=="form" { hasForm=true }
            // Keep static results inside forms. Never turn arbitrary controls into text.
            if ["head","script","style","template","iframe","svg","object",
                "input","textarea","select","button","datalist","output"].contains(tag) ||
                xmlHasProp(node,"hidden") != nil { continue }
            let popover = tag != "body" && tag != "html" && diagnostics.closed.contains(node)
            let skip = inactive || (!diagnostics.closed.isEmpty && (tag=="math" || xmlHasProp(node,"inert") != nil ||
                attribute(node,"aria-hidden")?.lowercased()=="true" ||
                attribute(node,"style")?.range(of:hiddenStyle,options:[.regularExpression,.caseInsensitive]) != nil))
            if skip && (popover || panel) { continue }
            let title = ["h1","h2","h3","h4","h5","h6"].contains(tag)
            let block = title || ["a","form","br","div","section","article","p","li","tr","pre","header","footer"].contains(tag)
            // A closed inline panel must not split an outer word, inherit
            // its anchor or turn a surrounding heading into a panel title.
            if (popover ? panel : block) { flush(link,heading,panel) }
            let saved = popover ? buffer : ""
            if popover { buffer = "" }
            var destination = popover ? nil : link
            if tag == "a", let href = xmlGetProp(node,"href") {
                destination = secure(URL(string:String(cString:href),relativeTo:targetBase))
                xmlFree(href)
            }
            let isHeading = title || (!popover && heading)
            walk(node.pointee.children,destination,isHeading,depth+1,panel || popover,skip)
            if block || popover { flush(destination,isHeading,panel || popover) }
            if popover { buffer = saved }
        }
    }
    walk(xmlDocGetRootElement(doc),nil,false,0,false,false)
    flush(nil,false,false)
    // libxml2 repairs malformed tags and discards duplicate attributes.
    // Keep reading ordinary content, but never offer an ambiguous target.
    if rows.isEmpty && panels.isEmpty && context.pointee.wellFormed==1 {
        rows=continuationRows(xmlDocGetRootElement(doc),page:base,policy:policy)
    }
    let unambiguous = !diagnostics.malformed && (context.pointee.wellFormed==1 || diagnostics.tolerated)
    let search=hasForm && unambiguous ? siteSearch(xmlDocGetRootElement(doc),page:base,policy:policy) : nil
    return (documentTitle(xmlDocGetRootElement(doc)),rows,panels,search,panelPrompt)
}

func parse(_ data: Data, base: URL, policy: String? = nil) -> [Row] {
    parseDocument(data,base:base,policy:policy).rows
}

// Keep in sync with native/Model.swift. Search links and unrelated blocks
// must not combine into a verification request.
private func verificationText(_ value: String) -> Bool {
    let phrases=["verify you are human","made by a human","verify that you are",
                 "verifiera att du är","bekräfta att du är"]
    return phrases.contains(where:{ value.localizedCaseInsensitiveContains($0) })
}

private func verificationPrompt(_ title: String, rows: [Row], status: Int, panelPrompt: Bool) -> Bool {
    let heading=title.lowercased().split(whereSeparator:{ $0.isWhitespace }).joined(separator:" ")
    if ["captcha","recaptcha","hcaptcha","captcha verification","captcha required",
        "verify you are human","please verify you are human","verify that you are human",
        "verifiera att du är människa","verifiera att du är en människa",
        "bekräfta att du är människa","bekräfta att du är en människa"].contains(heading) { return true }
    if status==202 && heading.contains("captcha") { return true }
    guard status==202 || heading.contains("captcha") else { return false }
    return panelPrompt || rows.prefix(80).contains { $0.link == nil && verificationText($0.text) }
}

func checkedPage(_ data: Data, base: URL, policy: String? = nil, status: Int, search: Bool) throws -> ReaderPage {
    let doc=parseDocument(data,base:base,policy:policy)
    func challenge(_ status: Int) -> Bool {
        verificationPrompt(doc.title,rows:doc.rows,status:status,panelPrompt:doc.panelPrompt)
    }
    if search && (status==200 || status==202) && challenge(status) {
        return ReaderPage(url:base,rows:doc.rows,refusal:.verification)
    }
    guard status==200 else { throw URLError(.badServerResponse) }
    let offer=doc.siteSearch != nil && !challenge(202) ? doc.siteSearch : nil
    let panels=doc.panels.isEmpty || challenge(status) ? [] : doc.panels
    return ReaderPage(url:base,rows:doc.rows,panels:panels,siteSearch:offer)
}

final class Redirects: NSObject, URLSessionTaskDelegate {
    let origin: URL?
    init(origin: URL?) { self.origin=origin }
    func permits(_ url: URL?) -> Bool {
        guard let destination=secure(url) else { return false }
        if let origin { return sameOrigin(destination,origin) }
        return true
    }
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(permits(request.url) ? request : nil)
    }
}

func readPage(_ url: URL, search: Bool, siteSearch: Bool = false) async throws -> ReaderPage {
    let config = URLSessionConfiguration.ephemeral
    config.httpShouldSetCookies = false
    config.urlCache = nil
    config.urlCredentialStorage = nil
    config.timeoutIntervalForResource = 25
    let redirects=Redirects(origin:siteSearch ? url : nil)
    let session = URLSession(configuration:config,delegate:redirects,delegateQueue:nil)
    defer { session.invalidateAndCancel() }
    let (stream,response) = try await session.bytes(from:url)
    guard let final = response.url, redirects.permits(final), let http = response as? HTTPURLResponse else {
        throw URLError(.badServerResponse)
    }
    if let refusal = AccessRefused(rawValue:http.statusCode) { throw refusal }
    guard http.statusCode == 200 || ((search || siteSearch) && http.statusCode == 202 && response.mimeType == "text/html"),
          ["text/html","text/plain"].contains(response.mimeType ?? ""),
          response.expectedContentLength <= 2_000_000 else {
        throw URLError(.badServerResponse)
    }
    var data = Data()
    for try await byte in stream {
        guard data.count < 2_000_000 else { throw URLError(.dataLengthExceedsMaximum) }
        data.append(byte)
    }
    if response.mimeType == "text/plain" {
        return ReaderPage(url:final,rows:[Row(id:0,text:String(decoding:data,as:UTF8.self),link:nil,heading:false)])
    }
    return try checkedPage(data,base:final,policy:http.value(forHTTPHeaderField:"Content-Security-Policy"),
                           status:http.statusCode,search:search || siteSearch)
}
