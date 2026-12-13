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
