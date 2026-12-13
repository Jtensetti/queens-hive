import Foundation
import libxml2

struct Row: Identifiable {
    let id: Int
    let text: String
    let link: URL?
    let heading: Bool
}

func secure(_ url: URL?) -> URL? {
    guard let u = url?.absoluteURL, u.scheme?.lowercased() == "https",
          u.host?.isEmpty == false, u.user == nil, u.password == nil,
          (1...65535).contains(u.port ?? 443), u.absoluteString.utf8.count <= 4096 else { return nil }
    return u
}

func address(_ raw: String) -> URL? {
    let s = raw.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !s.isEmpty, !s.hasPrefix("/"), !s.contains("\\") else { return nil }
    return secure(URL(string:s.contains("://") ? s : "https://" + s))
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
            if ["head","script","style","form","template","iframe","svg","object"].contains(tag) || xmlHasProp(node,"hidden") != nil { continue }
            let title = ["h1","h2","h3","h4","h5","h6"].contains(tag)
            let block = title || ["a","br","div","section","article","p","li","tr","pre","header","footer"].contains(tag)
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
