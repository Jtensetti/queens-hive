import Foundation
@main struct ReaderTest {
    static func main() {
        let base=address("example.org")!
        precondition(address("http://example.org")==nil && address("https://a@example.org")==nil)
        let rows=parse(Data("<h1>Hej</h1><a href='/test'>Sida</a><script>hidden</script><a href='javascript:x'>B</a>".utf8),base:base)
        precondition(rows.count==3 && rows[0].heading && rows[1].link?.absoluteString=="https://example.org/test" && rows[2].link==nil)
    }
}
