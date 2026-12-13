import Foundation

struct Choice: Decodable {
    let action, label, detail, target: String
    let index: Int
}

// The Bee program owns matching, ordering, address expansion and command labels.
func choices(for query: String, tabs: [[String:String]]) -> [Choice] {
    guard query.utf8.count <= 8192, let dir = Bundle.main.resourceURL else { return [] }
    let input = Pipe(), output = Pipe()
    let child = Process()
    child.executableURL = dir.appendingPathComponent("hive-commands")
    child.standardInput = input; child.standardOutput = output
    let payload: [String:Any] = ["query":query, "tabs":tabs]
    guard let data = try? JSONSerialization.data(withJSONObject:payload) else { return [] }
    do { try child.run() } catch { return [] }
    input.fileHandleForWriting.write(data); input.fileHandleForWriting.closeFile()
    let result = output.fileHandleForReading.readDataToEndOfFile()
    child.waitUntilExit()
    return (try? JSONDecoder().decode([Choice].self, from:result)) ?? []
}

// No network suggestions. Only a submitted search is sent to the search provider.
func navigationChoices(_ raw: String, tabs: [[String:String]]) -> [Choice] {
    let q = raw.trimmingCharacters(in:.whitespacesAndNewlines)
    guard !q.isEmpty, q.utf8.count <= 8192 else { return [] }
    if q.hasPrefix("@") || q.hasPrefix(":") || q.hasPrefix("hive:") {
        return choices(for:q,tabs:tabs)
    }
    let looksLikeAddress = q.contains("://") || q.contains("/") || q.contains("@") || q.contains(":") ||
        (!q.contains(" ") && (q.contains(".") || q == "localhost"))
    if looksLikeAddress {
        var value = q
        if value.lowercased().hasPrefix("http://") { value = "https://" + String(value.dropFirst(7)) }
        if !value.contains("://") { value = "https://" + value }
        guard let url = URL(string:value), url.scheme?.lowercased() == "https", url.host != nil,
              url.user == nil, url.password == nil else { return [] }
        return [Choice(action:"open",label:url.host ?? q,detail:"Öppna",target:url.absoluteString,index:-1)]
    }
    guard let term = q.addingPercentEncoding(withAllowedCharacters:.alphanumerics) else { return [] }
    return [Choice(action:"open",label:q,detail:"Sök med DuckDuckGo",target:"https://html.duckduckgo.com/html/?q=" + term,index:-1)]
}
