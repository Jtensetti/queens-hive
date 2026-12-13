import CryptoKit
import Foundation
@main struct ReaderTest {
    struct Suite: Decodable {
        let action: String
        let queries: [String]
    }

    static func main() throws {
        let data = try Data(contentsOf:URL(fileURLWithPath:"tests/search-queries.sv.json"))
        let suite = try JSONDecoder().decode(Suite.self,from:data)
        let digest = SHA256.hash(data:data).map { String(format:"%02x",$0) }.joined()
        precondition(digest == "e22b78c74c5ff2b02d4117d55819d8529a42378f352ed1ed2b0e8d91392a02f0")
        precondition(suite.action == "search" && suite.queries.count == 20 && Set(suite.queries).count == 20)
        var failures = 0
        let base=address("example.org")!
        precondition(address("http://example.org")==nil && address("https://a@example.org")==nil)
        let prefixes:[SearchEngine:String] = [
            .mojeek:"https://www.mojeek.com/search?q=", .qwant:"https://www.qwant.com/?q=",
            .duckDuckGo:"https://html.duckduckgo.com/html/?q=", .google:"https://www.google.com/search?q="
        ]
        for engine in SearchEngine.allCases {
            let prefix=prefixes[engine]!
            var passed = 0
            for (index,query) in suite.queries.enumerated() {
                guard SearchEngine.isQuery(query), let url = engine.destination(query),
                      url.absoluteString.hasPrefix(prefix), !url.absoluteString.contains("+"),
                      let parts = URLComponents(url:url,resolvingAgainstBaseURL:false), parts.fragment == nil,
                      parts.queryItems == [URLQueryItem(name:"q",value:query)] else {
                    print("FAIL \(engine.rawValue) #\(index + 1)")
                    failures += 1
                    continue
                }
                passed += 1
            }
            print("iOS \(engine.rawValue) \(passed)/\(suite.queries.count) offline")
            for protected in ["25% token=abc", "25% alice@company.test", "API:secret 3/4", "25% /private/data",
                              "abc%20secret words", "kl. abc%20secret", "finns %20secret", #"C:\Users\test"#, "kl. https://a.test", "www. example.org",
                              "example.org/path?key=private", "localhost:8080/a", "https://example.org/a 3/4",
                              "https://example.org/?q=25%25"] {
                precondition(!SearchEngine.isQuery(protected))
                precondition(engine.destination(protected)?.absoluteString.hasPrefix(prefix) != true)
            }
            precondition(engine.destination(" röda hus & C++ #1 ")?.absoluteString==prefix+"r%C3%B6da%20hus%20%26%20C%2B%2B%20%231")
            precondition(engine.destination("1 + 1 = 2")?.absoluteString==prefix+"1%20%2B%201%20%3D%202")
            precondition(engine.destination("bibliotek")?.absoluteString==prefix+"bibliotek")
            precondition(engine.destination("finns det 50% rabatt?")?.absoluteString==prefix+"finns%20det%2050%25%20rabatt%3F")
            for u in ["localhost","localhost:8080/a","example.org","example.org/a?b=c#d","127.0.0.1","[::1]:8080","intranet/person"] {
                precondition(engine.destination(u)?.absoluteString=="https://"+u,u)
            }
            for invalid in [" ","file:///x","https://user:pass@example.org","http://example.org","mailto:a@b","user@example.org",
                            "javascript:bad","token=secret","/tmp/x","foo\nbar","abc\\def",String(repeating:"å",count:900)] {
                precondition(engine.destination(invalid)==nil,invalid)
            }
        }
        if failures > 0 { exit(1) }
        var tab=Tab()
        tab.visit(SearchEngine.mojeek.destination("bibliotek")!,query:"bibliotek")
        tab.history[0].url=URL(string:"https://example.org/redirect?secret=private")!
        precondition(tab.query=="bibliotek")
        tab.visit(base)
        precondition(tab.query==nil)
        tab.index -= 1
        precondition(tab.query=="bibliotek")
        tab.visit(base)
        precondition(tab.query==nil)
        let list = """
        <form method='post'><h1>Träffar</h1><input value='draft'><textarea>draft</textarea>
        <button>Send</button><select><option>draft</option></select><output>draft</output>
        <template><base href='/other/'><a href='x'>Hidden</a></template>
        <a href='book'>Bibliotek</a><a href='?page=2'>Nästa</a>
        <a href='javascript:submit()'>Script</a></form>
        """
        let results=parse(Data(list.utf8),base:address("https://library.test/result/page")!)
        precondition(results.count==4 && results[0].heading && results[0].text=="Träffar")
        precondition(results[1].text=="Bibliotek" && results[1].link?.absoluteString=="https://library.test/result/book")
        precondition(results[2].link?.absoluteString=="https://library.test/result/page?page=2")
        precondition(results[3].link==nil)
        let rows=parse(Data("<h1>Hej</h1><a href='/test'>Sida</a><script>hidden</script><a href='javascript:x'>B</a>".utf8),base:base)
        precondition(rows.count==3 && rows[0].heading && rows[1].link?.absoluteString=="https://example.org/test" && rows[2].link==nil)
    }
}
