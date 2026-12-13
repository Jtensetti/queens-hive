import Foundation
import libxml2

struct Tab: Identifiable {
    let id = UUID()
    var history = [(url:URL,query:String?)]()
    var index = -1
    var url: URL? { index < 0 ? nil : history[index].url }
    var query: String? { index < 0 ? nil : history[index].query }
    mutating func visit(_ url: URL, query: String? = nil) {
        if url == self.url {
            history[index].query=query
            return
        }
        history.removeSubrange((index+1)...)
        history.append((url,query))
        if history.count > 100 { history.removeFirst() }
        index = history.count - 1
    }
}

struct Row: Identifiable {
    let id: Int
    let text: String
    let link: URL?
    let heading: Bool
}

func secure(_ url: URL?) -> URL? {
    guard let u = url?.absoluteURL, u.scheme?.lowercased() == "https",
          let host=u.host, !host.isEmpty, u.user == nil, u.password == nil,
          host.allSatisfy({ $0.isLetter || $0.isNumber || "-.[]:".contains($0) }),
          (1...65535).contains(u.port ?? 443), u.absoluteString.utf8.count <= 4096 else { return nil }
    return u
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

func parse(_ data: Data, base: URL) -> [Row] {
    guard !data.isEmpty, data.count <= 2_000_000 else { return [] }
    let flags = HTML_PARSE_NONET.rawValue | HTML_PARSE_NOERROR.rawValue | HTML_PARSE_NOWARNING.rawValue
    guard let doc = data.withUnsafeBytes({ buf in
        htmlReadMemory(buf.baseAddress!.assumingMemoryBound(to:CChar.self), Int32(data.count), nil, "UTF-8", Int32(flags))
    }) else { return [] }
    defer { xmlFreeDoc(doc) }
    var rows = [Row](), buffer = ""
    func flush(_ link: URL?, _ heading: Bool) {
        let value = buffer.split(whereSeparator: { $0.isWhitespace }).joined(separator:" ")
        buffer = ""
        if !value.isEmpty && rows.count < 500 { rows.append(Row(id:rows.count,text:value,link:link,heading:heading)) }
    }
    func walk(_ start: xmlNodePtr?, _ link: URL?, _ heading: Bool, _ depth: Int) {
        guard depth < 128 else { return }
        var cursor = start
        while let node = cursor, rows.count < 500 {
            cursor = node.pointee.next
            if node.pointee.type == XML_TEXT_NODE, let text = node.pointee.content {
                buffer += String(cString:text)
                continue
            }
            guard node.pointee.type == XML_ELEMENT_NODE, let name = node.pointee.name else { continue }
            let tag = String(cString:name).lowercased()
            // Keep static results inside forms without exposing controls or enabling submission.
            if ["head","script","style","template","iframe","svg","object",
                "input","textarea","select","button","datalist","output"].contains(tag) || xmlHasProp(node,"hidden") != nil { continue }
            let title = ["h1","h2","h3","h4","h5","h6"].contains(tag)
            let block = title || ["a","form","br","div","section","article","p","li","tr","pre","header","footer"].contains(tag)
            if block { flush(link,heading) }
            var destination = link
            if tag == "a", let href = xmlGetProp(node,"href") {
                destination = secure(URL(string:String(cString:href),relativeTo:base))
                xmlFree(href)
            }
            walk(node.pointee.children,destination,heading || title,depth+1)
            if block { flush(destination,heading || title) }
        }
    }
    walk(xmlDocGetRootElement(doc),nil,false,0)
    flush(nil,false)
    return rows
}

final class Redirects: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(secure(request.url) == nil ? nil : request)
    }
}

func readPage(_ url: URL) async throws -> (URL,[Row]) {
    let config = URLSessionConfiguration.ephemeral
    config.httpShouldSetCookies = false
    config.urlCache = nil
    config.urlCredentialStorage = nil
    config.timeoutIntervalForResource = 25
    let session = URLSession(configuration:config,delegate:Redirects(),delegateQueue:nil)
    defer { session.invalidateAndCancel() }
    let (stream,response) = try await session.bytes(from:url)
    guard let final = secure(response.url), (response as? HTTPURLResponse)?.statusCode == 200,
          ["text/html","text/plain"].contains(response.mimeType ?? ""), response.expectedContentLength <= 2_000_000 else {
        throw URLError(.badServerResponse)
    }
    var data = Data()
    for try await byte in stream {
        guard data.count < 2_000_000 else { throw URLError(.dataLengthExceedsMaximum) }
        data.append(byte)
    }
    if response.mimeType == "text/plain" { return (final,[Row(id:0,text:String(decoding:data,as:UTF8.self),link:nil,heading:false)]) }
    return (final,parse(data,base:final))
}
