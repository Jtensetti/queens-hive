import CryptoKit
import Foundation
@main struct ReaderTest {
    struct Suite: Decodable {
        let action: String
        let queries: [String]
    }

    static func checkContinuation() {
        let page=URL(string:"https://search.test/link/out")!
        let target=URL(string:"https://library.test/books/?first=1&last=2")!
        let refresh="<meta http-equiv='Refresh' content='0; URL=https://library.test/books/?first=1&amp;last=2'>"
        func show(_ markup:String, _ policy:String?=nil) -> [Row] {
            parse(Data(markup.utf8),base:page,policy:policy)
        }
        let markup="<head><title>Vidare till sidan</title></head><body><script>throw 1</script><noscript>"+refresh+"</noscript></body>"
        let rows=show(markup,"default-src 'none'; script-src 'none', DEFAULT-SRC 'self'; base-uri 'none'")
        precondition(rows.count==2 && rows[0].heading && rows[0].text=="Vidare till sidan")
        precondition(rows[0].link==nil && !rows[0].continuation)
        precondition(rows[1].continuation && rows[1].link==target && rows[1].text=="Fortsätt till library.test")
        precondition(show(refresh).first?.link==target)
        let quoted=#"<meta http-equiv=refresh content="00.0 ; uRl = 'https://other.test:8443/path'">"#
        precondition(show(quoted).first?.text=="Fortsätt till other.test:8443")
        for invalid in ["", " ", ";;", "sandbox", "navigate-to *", "default-src *, sandbox",
                        "script-src 'none'; SCRIPT-src 'self'", "report-to a,", ",img-src *",
                        "script-src *\n", "default-src å", "script-src *; unknown-directive *"] {
            precondition(show(refresh,invalid).isEmpty)
        }
        for content in ["1;URL=https://other.test/", "0.01; URL=https://other.test/", "0",
                        "0;URL=//other.test/", "0;URL=/relative", "0;URL=http://other.test/",
                        "0;URL=javascript:alert(1)", "0;URL=https://user:pass@other.test/",
                        "0;URL=https://other.test:0/", "0;URL=https://other.test:65536/",
                        "0;URL=https://bad host/", "0;URL=https://oth%65r.test/", "0;URL=https://other.test/\\a",
                        "0;URL=https://search.test/link/out#part", "0;URL=https://SEARCH.test:443/link/out",
                        "0;URL=https://other.test/;URL=https://a.test/", "0;URL=https://other.test/%ZZ",
                        "0;URL=&quot;https://other.test/", "0;URL=https://other.test/"+String(repeating:"x",count:4096)] {
            precondition(show("<meta http-equiv=refresh content='\(content)'>").isEmpty,content)
        }
        for extra in [refresh, "<form></form>", "<input>", "<img src='a'>", "<iframe></iframe>",
                      "<template></template>", "<svg></svg>", "<button></button>", "<style>body{}</style>",
                      "<div class='captcha'></div>", "<script src='/app.js'></script>",
                      "<meta http-equiv='content-security-policy' content='sandbox'>"] {
            precondition(!show(refresh+extra).contains(where:{ $0.continuation }),extra)
        }
        for duplicate in ["content='0;URL=https://other.test/'", "http-equiv='other'"] {
            precondition(show(String(refresh.dropLast())+" "+duplicate+">").isEmpty)
        }
        precondition(show("<template>"+refresh+"</template>").isEmpty)
        precondition(show("<title>Are you human?</title>"+refresh).isEmpty)
        precondition(show("<noscript hidden>"+refresh+"</noscript>").isEmpty)
        precondition(show("<title>Verifiera att du är människa</title>"+refresh).isEmpty)
        precondition(show("<script>location.replace('https://library.test/')</script>").isEmpty)
        let content=show(refresh+"<p>Verify</p><a href='/next'>Continue</a>")
        precondition(content.count==2 && content[0].text=="Verify" && !content[1].continuation)
        var tab=Tab()
        let search=SearchEngine.mojeek.destination("bibliotek")!
        tab.visit(search,query:"bibliotek")
        tab.follow(page,continuation:false)
        tab.visit(URL(string:"https://discard.test/")!)
        tab.index -= 1
        tab.follow(target,continuation:true)
        precondition(tab.index==1 && tab.history.count==2 && tab.url==target && tab.query==nil)
        tab.index -= 1
        precondition(tab.url==search && tab.query=="bibliotek")
        tab.index += 1
        precondition(tab.url==target && tab.query==nil)
        var empty=Tab()
        empty.follow(target,continuation:true)
        precondition(empty.index==0 && empty.url==target && empty.history.count==1)
        empty.visit(search,query:"bibliotek")
        empty.follow(target,continuation:true)
        precondition(empty.index==1 && empty.url==target && empty.query==nil)
        print("PASS iOS reader explicit continuation, policy and back/forward")
    }

    static func checkRefusals() {
        precondition(AccessRefused(rawValue:200)==nil && AccessRefused(rawValue:404)==nil)
        let query = "bibliotek i Trelleborg"
        let first = SearchEngine.mojeek.destination(query)!
        for status in [403,429] {
            var tab = Tab()
            tab.visit(first,query:query)
            let refusal = AccessRefused(rawValue:status)!
            tab.refusal = refusal
            let message = refusal.advice(search:true)
            precondition(message.contains(status == 403 ? "nekade åtkomst" : "Försök igen senare"))
            precondition(message.contains("Byt sökmotor") && !message.contains(query))
            precondition(!refusal.advice(search:false).contains("Byt sökmotor"))
            precondition(tab.query == query && tab.url == first)
            tab.visit(address("example.org")!)
            precondition(tab.refusal == nil)
            tab.index -= 1
            precondition(tab.refusal == refusal && tab.query == query)
            tab.refusal = nil
            precondition(tab.refusal == nil && tab.query == query)
            tab.refusal = refusal
            tab.visit(first,query:query)
            precondition(tab.refusal == nil && tab.url == first)
        }
        print("PASS iOS HTTP 403/429 guidance, saved search and explicit retry")
    }

    static func checkVerification() throws {
        let query="bibliotek i Trelleborg", challenge=address("https://verify.test/path?token=private")!
        let original=SearchEngine.mojeek.destination(query)!
        for status in [200,202] {
            var tab=Tab()
            tab.visit(original,query:query)
            let html=(status==200 ? "<title>Search CAPTCHA</title>" : "<title>Search</title>") +
                "<p>Verify <strong>you are</strong> human</p><form><input value=private></form>"
            let page=try checkedPage(Data(html.utf8),base:challenge,status:status,search:true)
            let displayed = tab.loaded(page)
            precondition(displayed == challenge && tab.url == original)
            precondition(!tab.history.contains(where: { $0.url == challenge }))
            precondition(page.rows.count==1 && page.rows[0].text=="Verify you are human")
            precondition(tab.refusal == .verification)
            let message=tab.refusal!.advice(search:true)
            precondition(message.contains("verifiering") && message.contains("Byt sökmotor"))
            precondition(!message.contains("private") && !message.contains(query) && !message.contains("Verify"))
            tab.visit(address("https://help.test/")!)
            precondition(tab.refusal==nil)
            tab.index -= 1
            precondition(tab.refusal == .verification && tab.query==query && tab.url==original)
            tab.refusal=nil
            precondition(tab.refusal==nil && tab.url==original)
        }
        for title in [" CAPTCHA ","Verifiera att du är en människa","Verify&nbsp;you are human"] {
            let data=Data(("<title>"+title+"</title>").utf8)
            let search=try checkedPage(data,base:challenge,status:200,search:true)
            let article=try checkedPage(data,base:challenge,status:200,search:false)
            precondition(search.refusal == .verification && article.refusal==nil)
        }
        for html in ["<title>How CAPTCHA works</title><p>What is CAPTCHA?</p>",
                     "<title>CAPTCHA search</title><a href='/result'>Verify you are human</a>",
                     "<title>CAPTCHA search</title><p>Verify you</p><p>are human</p>",
                     "<title>Search results</title><p>Verify you are human</p>"] {
            let page=try checkedPage(Data(html.utf8),base:challenge,status:200,search:true)
            precondition(page.refusal==nil)
        }
        do {
            _ = try checkedPage(Data("<title>Processing</title>".utf8),base:challenge,status:202,search:true)
            preconditionFailure("Unexpected success for pending response")
        } catch let error as URLError { precondition(error.code == .badServerResponse) }
        print("PASS iOS HTTP 200/202 verification, first instructions, Back and explicit retry")
    }

    static func checkSiteSearch() throws {
        let url=URL(string:"https://town.test/services/news?token=private#results")!
        let field="<input type=search name=q value=secret>"
        let form="<form method=GET action='../find'>"+field+"<button>Sök</button></form>"
        func offer(_ html: String, _ policy: String? = nil, base: URL? = nil) -> SiteSearch? {
            try! checkedPage(Data(html.utf8),base:base ?? url,policy:policy,status:200,search:false).siteSearch
        }
        let html="<header>"+form+"</header><main><a href='book'>Bibliotek</a></main>"
        let page=try checkedPage(Data(html.utf8),base:url,policy:"default-src 'none', form-action 'self'",status:200,search:false)
        precondition(page.rows.count==1 && page.rows[0].link?.absoluteString=="https://town.test/services/book")
        guard let search=page.siteSearch else { preconditionFailure("GET search not found") }
        precondition(search.label=="Sök på town.test" && search.fieldLabel=="Sökord på town.test")
        let destination=search.destination(" läs & C++ #1 *~% ")!
        precondition(destination.absoluteString=="https://town.test/find?q=l%C3%A4s+%26+C%2B%2B+%231+*%7E%25")
        precondition(search.destination("https://other.test/")?.host=="town.test")
        for text in ["  ","a\nb",String(repeating:"å",count:800)] { precondition(search.destination(text)==nil) }
        let local="<form role=search><input name=searchrequest><input type=submit value=Go></form>"
        let second=URL(string:"https://library.test:8443/books?q=old#private")!
        precondition(offer(local,base:second)?.destination("grön")?.absoluteString=="https://library.test:8443/books?searchrequest=gr%C3%B6n")
        precondition(offer(local+local,"form-action 'self' https://other.test/")?.destination("bok")?.query=="searchrequest=bok")
        let decorated="<div id='a' id='b'></div><form action='https://town.test'><span style='color:red'></span>"+field+"<button><svg aria-hidden='true'></svg></button></form>"
        precondition(offer(decorated)?.destination("bok")?.absoluteString=="https://town.test/?q=bok")
        precondition(offer("<form action='https://TOWN.test:443/search'>"+field+"</form>") != nil)
        for policy in ["form-action 'none'", "form-action *", "form-action 'self' 'none'", "sandbox",
                       "form-action 'self', form-action 'none'", "form-action 'self'; form-action 'self'", "bad-directive"] {
            precondition(offer(form,policy)==nil,policy)
        }
        for attr in ["action='https://other.test/'","action='http://town.test/'","action='https://user@town.test/'",
                     "action='//town.test/'","action='https://town.test:8443/'","action='/path?token=private'","action='/path#here'",
                     "target=_blank","method=post","method=get method=post","enctype='text/plain'","accept-charset=latin1",
                     "onsubmit=go()","action='/search' action='/other'"] {
            precondition(offer("<form "+attr+">"+field+"</form><main>Hi</main>")==nil,attr)
        }
        for extra in [field,"<input type=hidden name=token value=private>","<input type=password>","<select></select>",
                      "<textarea></textarea>","<button name=x>Go</button>","<button formaction='/other'>Go</button>",
                      "<button formmethod=post>Go</button>","<button>Go</button><button>Other</button>"] {
            precondition(offer("<form>"+field+extra+"</form>")==nil,extra)
        }
        for attr in ["hidden","inert","readonly","disabled","form=external","aria-hidden=true","dirname=direction",
                     "onclick=go()","pattern=abc","maxlength=5","style='display:none'"] {
            precondition(offer("<form><input type=search name=q "+attr+"></form>")==nil,attr)
        }
        for invalid in [form+local, form+"<input form=any type=hidden>", form+"<base href='/other/'>",
                        "<div hidden>"+form+"</div>", "<template>"+form+"</template>",
                        "<form><input type=search name='q&amp;secret'></form>","<form><input name=q></form>",
                        "<title>CAPTCHA</title>"+form, "<p>Verify you are human</p>"+form,
                        form+String(repeating:"<p>more</p>",count:501)+"<meta http-equiv=Content-Security-Policy content='sandbox'>"] {
            precondition(offer(invalid)==nil,String(invalid.prefix(140)))
        }
        let redirects=Redirects(origin:destination)
        precondition(redirects.permits(URL(string:"https://TOWN.test:443/other")))
        for invalid in ["https://other.test/","https://town.test:8080/","http://town.test/","https://user@town.test/"] {
            precondition(!redirects.permits(URL(string:invalid)))
        }
        precondition(Redirects(origin:nil).permits(URL(string:"https://other.test/")))
        var tab=Tab()
        tab.visit(url)
        tab.visit(destination,siteSearch:true)
        precondition(tab.query==nil && tab.isSiteSearch && tab.index==1)
        tab.follow(page.rows[0].link!,continuation:false)
        precondition(!tab.isSiteSearch)
        tab.index -= 1
        precondition(tab.isSiteSearch && tab.url==destination)
        let blocked=try checkedPage(Data(("<title>CAPTCHA</title>"+form).utf8),base:url,status:202,search:true)
        _=tab.loaded(blocked)
        precondition(blocked.siteSearch==nil && tab.refusal == .verification && tab.url==destination)
        precondition(!tab.refusal!.advice(search:false).contains("Byt sökmotor"))
        tab.index -= 1
        precondition(!tab.isSiteSearch && tab.url==url && tab.refusal==nil)
        tab.index += 1
        precondition(tab.isSiteSearch && tab.refusal == .verification)
        print("PASS iOS site search, UTF-8 GET, origin, policy, verification and Back")
    }

    static func checkPanels() throws {
        let url=URL(string:"https://site.test/start/")!
        func read(_ markup:String, status:Int=200, search:Bool=false, policy:String?=nil) throws -> ReaderPage {
            try checkedPage(Data(markup.utf8),base:url,policy:policy,status:status,search:search)
        }
        let field="<input type=search name=q>"
        let form="<form action='/secret'>"+field+"</form>"
        let languages="<div popover><p>Språk</p>"+form+"<a href='/en'>English</a></div>"
        let page=try read(languages+"<p>Hem</p>")
        precondition(page.rows.map(\.text)==["Hem"] && page.siteSearch==nil)
        precondition(page.panels.map(\.text)==["Språk","English"])
        precondition(page.panels[1].link?.absoluteString=="https://site.test/en")
        precondition(!page.panels.contains(where:{ $0.continuation }))
        var tab=Tab()
        tab.visit(url)
        _=tab.loaded(page)
        tab.follow(page.panels[1].link!,continuation:page.panels[1].continuation)
        precondition(tab.history.count==2 && tab.url==page.panels[1].link)
        tab.index -= 1
        precondition(tab.url==url)

        let inline=try read("""
            <h1><a href='book'>Bi<span popover='manual'>Meny</span>bliotek</a></h1>
            <a popover='hint' href='help'>Hjälp</a>
            <section popover='auto'><h2>Val</h2><a href='javascript:go()'>Av</a></section>
            """)
        precondition(inline.rows.count==1 && inline.rows[0].text=="Bibliotek")
        precondition(inline.rows[0].link?.absoluteString=="https://site.test/start/book")
        precondition(inline.panels.map(\.text)==["Meny","Hjälp","Val","Av"])
        precondition(!inline.panels[0].heading && inline.panels[0].link==nil)
        precondition(inline.panels[1].link?.absoluteString=="https://site.test/start/help")
        precondition(inline.panels[2].heading && inline.panels[3].link==nil)
        let nested=try read("<div popover>A<span popover>B</span>C</div>")
        precondition(nested.rows.isEmpty && nested.panels.map(\.text)==["A","B","C"])
        let hidden=try read("""
            <div hidden>\(languages)</div><div popover hidden>Nej</div>
            <script popover>bad()</script><button popover>Knapp</button><template>\(languages)</template>
            <div popover><p hidden>Nej</p><p inert>Nej</p><span aria-hidden='true'>Nej</span>
            <script>bad()</script><textarea>Privat</textarea><input value='privat'>
            <aside style='display: none !important'>Nej</aside><math>Nej</math></div>
            """)
        precondition(hidden.rows.isEmpty && hidden.panels.isEmpty && hidden.siteSearch==nil)
        for attr in ["inert","aria-hidden=true","style='visibility:hidden'","style='color:red; DISPLAY:none'"] {
            let suppressed=try read("<div "+attr+"><p>Text</p>"+languages+"</div>")
            precondition(suppressed.rows.map(\.text)==["Text"] && suppressed.panels.isEmpty && suppressed.siteSearch==nil)
        }
        let unclosed=try read("<div popover><main>Artikel</main>")
        precondition(unclosed.rows.first?.text=="Artikel" && unclosed.panels.isEmpty)
        let implicit=try read("<div popover><div>Artikel</div>")
        precondition(implicit.rows.first?.text=="Artikel" && implicit.panels.isEmpty)
        for html in ["<form popover>"+field+"</form>","<form><span popover>"+field+"</span></form>",
                     "<form><input type=search name=q popover></form>",
                     "<form>"+field+"<button popovertarget='box'>Visa</button></form>"] {
            let blocked=try read(html)
            precondition(blocked.siteSearch==nil)
        }
        let visible=try read(languages+"<form action='/find'>"+field+"</form>")
        precondition(visible.siteSearch?.destination("bok")?.path=="/find")
        let shell=try read("<meta http-equiv=refresh content='0; URL=https://other.test/'><body popover></body>")
        precondition(shell.rows.isEmpty && shell.panels.isEmpty)
        let base=try read("<div popover><base href='https://other.test/'><a href='next'>Next</a></div>")
        precondition(base.panels.first?.link?.host=="site.test")

        let many="<div popover>"+String(repeating:"<p>Val</p>",count:510)+"</div>"
        let full=try read(many+"<p>Hem</p><p>Kontakt</p>")
        precondition(full.rows.map(\.text)==["Hem","Kontakt"] && full.panels.count==498)
        precondition(Set((full.rows+full.panels).map(\.id)).count==500)
        let prompt="<div popover><p>Verify you are human</p><a href='/go'>Gå</a></div>"
        for status in [200,202] {
            let title=status==200 ? "<title>Search CAPTCHA</title>" : "<title>Search</title>"
            let refused=try read(title+prompt+form+String(repeating:"<p>Text</p>",count:500),
                                 status:status,search:true)
            precondition(refused.refusal == .verification && refused.panels.isEmpty && refused.siteSearch==nil)
        }
        let article=try read("<title>Search results</title><p>Artikel</p><div popover>How to verify you are human</div>"+form,search:true)
        precondition(article.refusal==nil && article.panels.count==1 && article.siteSearch==nil)
        let gate=try read("<title>CAPTCHA</title>"+languages,search:true)
        precondition(gate.refusal == .verification && gate.panels.isEmpty)
        print("PASS iOS closed panels, inline links, access checks and shared row limit")
    }

    static func main() throws {
        checkRefusals()
        try checkVerification()
        try checkSiteSearch()
        try checkPanels()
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
        let page=address("https://library.test/result/page")!
        let active=parse(Data(("<base href='/correct/'>"+list).utf8),base:page)
        guard active[1].link?.absoluteString=="https://library.test/correct/book" else {
            print("Wrong base for result:",active[1].link?.absoluteString ?? "nil")
            exit(1)
        }
        precondition(active[2].link?.absoluteString=="https://library.test/correct/?page=2")
        let fallback="https://library.test/result/book"
        let correct="https://library.test/correct/book"
        let other="https://other.test/correct/book"
        let localBase="<base href='/correct/'>"
        let remoteBase="<base href='https://other.test/correct/'>"
        let same="base-uri 'self'"
        let denied="base-uri 'none'"
        let meta="<meta http-equiv='Content-Security-Policy' content=\"BASE-URI 'none'\">"
        func checkBase(_ html: String, _ expected: String, policy: String?=nil) {
            let item="<a href='book'>Result</a>"
            let found=parse(Data((html+item).utf8),base:page,policy:policy)
            guard found.count==1 && found.first?.link?.absoluteString==expected else {
                print("Unexpected link for",html,policy ?? "",found.first?.link?.absoluteString ?? "nil")
                exit(1)
            }
        }
        checkBase("<head>"+localBase+"</head>",correct)
        checkBase("<template>"+remoteBase+meta+"</template>"+localBase,correct)
        checkBase("<div hidden>"+remoteBase+"</div>"+localBase,correct)
        checkBase("<base target='_blank'><base href='../correct/'>"+remoteBase,correct)
        checkBase(remoteBase,other,policy:"default-src 'none'")
        checkBase(remoteBase,fallback,policy:same)
        checkBase(localBase,correct,policy:"script-src 'none'; BASE-URI 'SELF'")
        checkBase("<base href='https://LIBRARY.test:443/correct/'>","https://LIBRARY.test:443/correct/book",policy:same)
        checkBase("<base href='https://library.test:8443/correct/'>",fallback,policy:same)
        checkBase(localBase,fallback,policy:denied)
        checkBase(localBase,fallback,policy:same+", "+denied)
        checkBase(localBase,fallback,policy:"base-uri https://library.test")
        checkBase(localBase+meta,fallback,policy:same)
        checkBase("<meta http-equiv='content-security-policy' content=\"base-uri 'self'\">"+remoteBase,fallback)
        for unsafe in ["", "http://other.test/", "https://a@other.test/", "javascript:alert(1)",
                       "https://other.test:0/", #"https://other.test\bad/"#] {
            checkBase("<base href='"+unsafe+"'>"+localBase,fallback)
        }
        let later=parse(Data(("<a href='book'>First</a>"+localBase+"<a href='https://dest.test/'>Next</a>").utf8),base:page)
        precondition(later[0].link?.absoluteString==correct && later[1].link?.absoluteString=="https://dest.test/")
        print("PASS iOS reader base URLs and CSP")
        checkContinuation()
        let rows=parse(Data("<h1>Hej</h1><a href='/test'>Sida</a><script>hidden</script><a href='javascript:x'>B</a>".utf8),base:base)
        precondition(rows.count==3 && rows[0].heading && rows[1].link?.absoluteString=="https://example.org/test" && rows[2].link==nil)
    }
}
