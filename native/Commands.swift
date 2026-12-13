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

// Recognize punctuation as part of a word or quantity only in a phrase.
// Never retry a rejected URL as a search. A path, userinfo, encoded bytes or
// a query assignment must not be sent to a different service by accident.
private func isSearchPhrase(_ text: String) -> Bool {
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

// No network suggestions. Only a submitted search is sent to the search provider.
func navigationChoices(_ raw: String, tabs: [[String:String]], provider: SearchProvider = .mojeek) -> [Choice] {
    let q = raw.trimmingCharacters(in:.whitespacesAndNewlines)
    guard !q.isEmpty, q.utf8.count <= 8192, q.rangeOfCharacter(from:.controlCharacters) == nil else { return [] }
    if q.hasPrefix("@") || q.hasPrefix(":") || q.hasPrefix("hive:") {
        return choices(for:q,tabs:tabs)
    }
    // Keep malformed URLs, paths and pasted credentials out of search requests.
    guard !q.hasPrefix("#"), !q.hasPrefix("?"), !q.hasPrefix("~"), !q.contains("\\") else { return [] }
    let first = q.prefix { !$0.isWhitespace }
    let looksLikeAddress = q.contains("/") || q.contains("@") || q.contains(":") ||
        first.contains(".") || q.contains("%") || first.lowercased() == "localhost"
    if looksLikeAddress && !isSearchPhrase(q) {
        var value = q
        if value.lowercased().hasPrefix("http://") { value = "https://" + String(value.dropFirst(7)) }
        if !value.contains("://") { value = "https://" + value }
        guard let url = URL(string:value), url.scheme?.lowercased() == "https",
              let host = url.host, !host.isEmpty, url.absoluteString.utf8.count <= 8192,
              url.user == nil, url.password == nil else { return [] }
        return [Choice(action:"open",label:host,detail:"Öppna",target:url.absoluteString,index:-1)]
    }
    guard !q.replacingOccurrences(of:" = ",with:" ").contains("="),
          let address = provider.address(for:q) else { return [] }
    return [Choice(action:"open",label:q,detail:"Sök med " + provider.rawValue,target:address,index:-1)]
}

// Only prefill a provider switch for a plain search that the address field
// would still accept. Never interpret a URL or command as the new query.
func editableSearch(_ address: String, provider: SearchProvider) -> String? {
    guard let query = SearchProvider.originalQuery(address),
          !query.hasPrefix("@"), !query.hasPrefix(":"), !query.hasPrefix("hive:"),
          let target = provider.address(for:query),
          let choice = navigationChoices(query,tabs:[],provider:provider).first,
          choice.action == "open", choice.target == target else { return nil }
    return query
}
