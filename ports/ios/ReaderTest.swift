import Foundation
@main struct ReaderTest {
    static func main() {
        let base=address("example.org")!
        precondition(address("http://example.org")==nil && address("https://a@example.org")==nil)
        let prefixes:[SearchEngine:String] = [
            .mojeek:"https://www.mojeek.com/search?q=", .qwant:"https://www.qwant.com/?q=",
            .duckDuckGo:"https://html.duckduckgo.com/html/?q=", .google:"https://www.google.com/search?q="
        ]
        for engine in SearchEngine.allCases {
            let prefix=prefixes[engine]!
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
        let rows=parse(Data("<h1>Hej</h1><a href='/test'>Sida</a><script>hidden</script><a href='javascript:x'>B</a>".utf8),base:base)
        precondition(rows.count==3 && rows[0].heading && rows[1].link?.absoluteString=="https://example.org/test" && rows[2].link==nil)
    }
}
