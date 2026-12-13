// From the repository root:
// swiftc native/Workspace.swift native/Commands.swift tests/SearchQueries.swift -o .build/test-search
// .build/test-search
// Offline only. A correctly routed query says nothing about a live result page.
import CryptoKit
import Foundation

@main
struct SearchQueries {
    private struct Suite: Decodable {
        let action: String
        let queries: [String]
    }

    private static let digest = "e22b78c74c5ff2b02d4117d55819d8529a42378f352ed1ed2b0e8d91392a02f0"
    private static let endpoints: [(SearchProvider,String)] = [
        (.mojeek, "https://www.mojeek.com/search?q="),
        (.qwant, "https://www.qwant.com/?q="),
        (.duckDuckGo, "https://html.duckduckgo.com/html/?q="),
        (.google, "https://www.google.com/search?q=")
    ]

    private static func encoded(_ query: String) -> String {
        query.utf8.map { byte in
            switch byte {
            case 48...57, 65...90, 97...122: return String(UnicodeScalar(byte))
            default: return String(format:"%%%02X",byte)
            }
        }.joined()
    }

    static func main() throws {
        let data = try Data(contentsOf:URL(fileURLWithPath:"tests/search-queries.sv.json"))
        let suite = try JSONDecoder().decode(Suite.self,from:data)
        guard SHA256.hash(data:data).map({String(format:"%02x",$0)}).joined() == digest,
              suite.action == "search", suite.queries.count == 20, Set(suite.queries).count == 20,
              endpoints.map({$0.0}) == SearchProvider.allCases else {
            print("Unexpected change to the locked query set or providers")
            exit(1)
        }
        var failed = false
        for (engine, endpoint) in endpoints {
            var passed = 0
            for (index, query) in suite.queries.enumerated() {
                let expected = endpoint + encoded(query)
                let choices = navigationChoices(query,tabs:[],provider:engine)
                guard engine.address(for:query) == expected, SearchProvider.originalQuery(expected) == query,
                      SearchProvider.allCases.allSatisfy({ editableSearch(expected,provider:$0) == query }),
                      editableSearch(expected + "&tracking=123",provider:engine) == nil,
                      choices.count == 1, let choice = choices.first, choice.action == "open",
                      choice.target == expected, choice.label == query, choice.detail == "Sök med " + engine.rawValue,
                      engine != .mojeek || navigationChoices(query,tabs:[]).first?.target == expected else {
                    print("FAIL \(engine.rawValue) #\(index + 1) \(query) → \(choices.first?.target ?? "no choice")")
                    failed = true
                    continue
                }
                passed += 1
            }
            print("\(engine.rawValue) \(passed)/\(suite.queries.count) offline")
        }
        // A plausible search expression does not make the rest of a pasted URL safe.
        for value in ["https://user:pass@example.org", "user@example.org", "file:///Users/jane/secret",
                      "token=abc", "25% token=abc", "25% alice@company.test", "API:secret 3/4",
                      "25% /private/data", "abc%20secret words", "finns %20secret", "kl. abc%20secret", #"C:\Users\test"#, "kl. https://a.test",
                      "mailto:person@example.org", "example.org/path?key=private", "localhost:8080/a",
                      "https://example.org/a 3/4", "https://example.org/?q=25%25", "www. example.org"] {
            let choices = navigationChoices(value,tabs:[])
            guard choices.allSatisfy({ $0.detail == "Öppna" && SearchProvider.originalQuery($0.target) == nil }) else {
                print("Unexpected search for a protected input")
                exit(1)
            }
        }
        for (value,expected) in [("example.org","https://example.org"), ("http://example.org","https://example.org"),
                                 ("example.org:8443/path","https://example.org:8443/path"),
                                 ("https://example.org/a%20b","https://example.org/a%20b")] {
            precondition(navigationChoices(value,tabs:[]).first?.target == expected)
        }
        for value in ["@tab",":new","hive:home","token=private","user@example.org","https://example.org"] {
            let url = SearchProvider.mojeek.address(for:value)!
            precondition(editableSearch(url,provider:.google) == nil)
        }
        if failed { exit(1) }
    }
}
