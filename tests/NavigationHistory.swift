import Foundation

@main struct NavigationHistory {
    private static func redirectedSearch() throws {
        let query = "https://search.test/search?q=bibliotek"
        let challenge = "https://verify.test/path?token=private"
        let result = "https://results.test/list"
        func frame(_ url: String, _ status: Int, provisional: Bool = false) throws -> Page {
            let frame: [String:Any] = ["address":url,"httpStatus":status,
                "title":url == challenge ? "Captcha" : "Results","provisional":provisional,
                "interactive":false,"javascript":"none","scriptErrors":0,"security":"TLS",
                "controls":[String:Any](),"cookies":[],"images":[String:String](),"runs":[]]
            return try JSONDecoder().decode(Page.self,from:JSONSerialization.data(withJSONObject:frame))
        }
        for status in [403,429,202,200] {
            let tab = Tab()
            tab.visit(query)
            tab.accept(try frame(challenge,status,provisional:true),isSearch:true)
            precondition(tab.address == challenge && tab.requestAddress == query)
            tab.accept(try frame(challenge,status),isSearch:true)
            precondition(tab.address == challenge && tab.page?.address == challenge)
            precondition(tab.history == ["hive:home",query])
            tab.visit(result)
            tab.index -= 1
            precondition(!tab.beginLoad(restoring:true) && tab.address == query)
            precondition(tab.page == nil && tab.error?.contains("private") == false)
            tab.index -= 1
            precondition(tab.beginLoad(restoring:true))
            tab.index += 1
            precondition(!tab.beginLoad(restoring:true) && tab.address == query)
            precondition(tab.beginLoad(restoring:false) && tab.address == query)
            tab.accept(try frame(result,200,provisional:true),isSearch:true)
            tab.accept(try frame(result,200),isSearch:true)
            precondition(tab.address == result && tab.requestAddress == result)
            precondition(tab.beginLoad(restoring:true) && tab.address == result)
        }
        let other = Tab()
        other.visit("https://library.test/")
        other.accept(try frame(challenge,403),isSearch:false)
        precondition(other.requestAddress == challenge)
        print("PASS search redirects keep the document origin and retry only the original query")
    }

    static func main() throws {
        func link(_ kind:String = "image", _ text:String = "", href:String = "https://library.test/news", target:Int = -1) throws -> Run {
            let item: [String:Any] = ["kind":kind,"data":text,"href":href,"image":"cover.png",
                "target":target,"tracks":[],"color":"","size":"","anchor":"","align":"","family":"",
                "indent":0,"bold":false,"italic":false,"mono":false,"pre":false]
            return try JSONDecoder().decode(Run.self,from:JSONSerialization.data(withJSONObject:item))
        }
        let missing = try link(), text = try link("text","News"), labelled = try link("image","Harbour")
        let unlinked = try link(href:""), other = try link(href:"https://library.test/clip")
        precondition(Run.missingImageLinks([missing,missing,other,unlinked]) { _ in false } == [0,2])
        precondition(Run.missingImageLinks([missing,text]) { _ in false }.isEmpty)
        precondition(Run.missingImageLinks([labelled,missing]) { _ in false }.isEmpty)
        precondition(Run.missingImageLinks([other]) { $0 == "cover.png" }.isEmpty)
        let poster = try link(target:7), caption = try link("text","Film",target:8)
        let same = try link("text","Film",target:7)
        precondition(Run.missingImageLinks([poster,caption]) { _ in false } == [0])
        precondition(Run.missingImageLinks([poster,poster,same]) { _ in false }.isEmpty)
        precondition(Run.missingImageLinks([text,poster,missing]) { _ in false } == [1])
        precondition(Run.missingImageLinks([poster,caption]) { _ in true }.isEmpty)
        print("PASS unnamed image link fallback without duplicate or decorative links")

        let address = "https://library.test/search?q=books"
        let template = "https://library.test:443/find?lang=sv&q={searchTerms}&page=1"
        let search = SiteSearch(page:address,template:template)
        precondition(search?.domain == "library.test")
        precondition(search?.address(for:"  Å +&=?#  ") ==
                     "https://library.test:443/find?lang=sv&q=%C3%85%20%2B%26%3D%3F%23&page=1")
        for invalid in [" ", "bad\nterm", String(repeating:"Å",count:2000)] {
            precondition(search?.address(for:invalid) == nil)
        }
        for prefix in ["http://library.test", "https://library.test:444", "https://x.library.test",
                       "https://library.test@evil.test","https://user:pass@library.test",
                       "https://library.test\\evil.test","https://library.test\n","https://%6cibrary.test"] {
            precondition(SiteSearch(page:prefix,template:template) == nil)
            precondition(SiteSearch(page:address,template:prefix+"/?q={searchTerms}") == nil)
        }
        for invalid in ["{searchTerms}?q=test","?q=x{searchTerms}","?q={searchTerms}#fragment",
                        "?q={searchTerms}&q={searchTerms}","?{searchTerms}=q","?q=constant",
                        "?q={searchTerms}&%71=doubled","?q={searchTerms}&x=%0A"] {
            precondition(SiteSearch(page:address,template:"https://library.test/"+invalid) == nil)
        }
        func row(_ data: String, kind: String = "text", href: String = "") -> [String:Any] {
            ["kind":kind,"data":data,"target":-1,"tracks":[],"href":href,"color":"inherit",
             "size":"normal","anchor":"","align":"start","family":"","image":"","indent":0,
             "bold":false,"italic":false,"mono":false,"pre":false]
        }
        func cards(_ href: String, scroll: Int? = nil, provisional: Bool = false) throws -> Page {
            var frame: [String:Any] = ["address":address,"httpStatus":200,"title":"","provisional":provisional,
                "interactive":false,"javascript":"off","scriptErrors":0,"security":"TLS",
                "controls":[String:Any](),"cookies":[],"images":[String:String](),
                "runs":Array(repeating:row("",kind:"image",href:href),count:25)]
            if let scroll { frame["scrollY"] = scroll }
            return try JSONDecoder().decode(Page.self,from:JSONSerialization.data(withJSONObject:frame))
        }
        do {
            let tab = Tab()
            let target = "https://library.test/watch"
            let boxes = Dictionary(uniqueKeysWithValues:(0..<25).map {
                ($0,CGRect(x:0,y:$0 * 50,width:80,height:44))
            })
            tab.visit(address)
            tab.accept(try cards(target),isSearch:false)
            tab.y = 95
            tab.rememberImages(boxes,in:CGRect(x:0,y:95,width:160,height:1200))
            precondition(tab.imageFocus == Array(2...21))
            tab.visit(target)
            precondition(tab.imageFocus == nil)
            tab.index -= 1
            precondition(tab.beginLoad(restoring:true))
            tab.zoom = 2
            let moved = [2:CGRect(x:0,y:500,width:160,height:200)]
            for page in [try cards(target,provisional:true),try cards(target,scroll:40),try cards(address)] {
                tab.accept(page,isSearch:false)
                tab.restoreImages(moved)
                precondition(tab.y == 190)
            }
            tab.accept(try cards(target),isSearch:false)
            tab.restoreImages(moved)
            precondition(tab.y == 490)
            tab.visit(target,replacing:true)
            precondition(tab.imageFocus == nil && tab.history.last == target)
            print("PASS Back prioritizes visible images and preserves the same link at zoom")
        }
        var movie = row("",kind:"image")
        movie["node"] = 1
        movie["videoURL"] = "https://library.test/demo.mp4"
        for (status,provisional,runs,showsPolicy) in [
            (200,false,[row("  ")],true), (200,true,[],false), (403,false,[],false),
            (429,false,[],false), (200,false,[movie],false),
            (200,false,[row("",kind:"image",href:"https://library.test/clip")],false),
            (200,false,[row("Träff",href:"https://library.test/clip")],false),
            (200,false,[row("Spela")],false), (200,false,[row("",kind:"input")],false),
            (200,false,[row("Förhandsbild",kind:"image")],false)
        ] {
            let frame: [String:Any] = ["address":address,"httpStatus":status,"provisional":provisional,
                "title":"Media","interactive":false,"javascript":"blocked-csp","scriptErrors":0,
                "security":"TLS","controls":[String:Any](),"cookies":[],"images":[String:String](),"runs":runs]
            let page = try JSONDecoder().decode(Page.self,from:JSONSerialization.data(withJSONObject:frame))
            precondition((page.emptyNotice?.contains("säkerhetsregler") == true) == showsPolicy)
            if !showsPolicy { precondition(page.emptyNotice == page.accessNotice) }
            var failed = frame
            failed["javascript"] = "active"
            failed["scriptErrors"] = 1
            let loaded = try JSONDecoder().decode(Page.self,from:JSONSerialization.data(withJSONObject:failed))
            precondition((loaded.emptyNotice?.contains("misslyckades") == true) == showsPolicy)
            for (limit, phrase) in [("file","större"),("total","sammanlagda"),("both","tillsammans")] {
                var limited = failed
                limited["scriptSizeLimit"] = limit
                limited["siteSearchTemplate"] = template
                limited["scriptErrors"] = 0
                let result = try JSONDecoder().decode(Page.self,from:JSONSerialization.data(withJSONObject:limited))
                precondition((result.siteSearch != nil) == showsPolicy)
                limited["title"] = "Verify you are human"
                let check = try JSONDecoder().decode(Page.self,from:JSONSerialization.data(withJSONObject:limited))
                precondition(check.siteSearch == nil)
                let tab = Tab()
                let entry = "https://library.test/"
                tab.visit(entry)
                tab.y = 42
                tab.visit(address,siteSearch:true)
                tab.accept(result,isSearch:false)
                precondition(tab.siteSearchStopped == showsPolicy)
                tab.accept(check,isSearch:false)
                precondition(!tab.siteSearchStopped)
                tab.accept(result,isSearch:false)
                precondition(tab.historyStep(-1) == .load)
                tab.index -= 1
                precondition(tab.beginLoad(restoring:true) && tab.address == entry && tab.y == 42)
                precondition(!tab.siteSearchStopped && tab.historyStep(1) == .load)
                tab.index += 1
                precondition(tab.beginLoad(restoring:true) == (result.refusal == nil))
                tab.loading = false
                tab.accept(result,isSearch:false)
                precondition(tab.siteSearchStopped == showsPolicy)
                tab.index -= 1
                tab.visit(address)
                tab.accept(result,isSearch:false)
                precondition(!tab.siteSearchStopped)
                precondition((result.emptyNotice?.contains(phrase) == true) == showsPolicy)
                precondition((result.scriptSizeNotice != nil) == (status == 200 && !provisional))
                if !showsPolicy { precondition(result.emptyNotice == result.accessNotice) }
            }
        }
        print("PASS restricted script notice only on empty final documents")
        print("PASS site search response, usable results, challenges, Back, Forward and history pruning")
        let split = [row("Veri"), row("fy you\n"), row("are\u{00a0}human")]
        let cases: [(Int,String,[[String:Any]],Bool)] = [
            (403,"Response",[],false), (429,"Response",[],false),
            (202,"Captcha",[],false), (200,"Response",[],true),
            (200,"  CAPTCHA  ",[],false), (200,"reCAPTCHA",[],false),
            (200,"Captcha – Search results",[],true), (200,"How CAPTCHA works",[],true),
            (200,"CAPTCHA – Human verification",split,false), (202,"Security",split,false),
            (200,"VERIFY   you are human",[],false), (200,"Verifiera att du är en människa",[],false),
            (200,"Search",split,true), (200,"Verify you are human – results",[],true),
            (200,"CAPTCHA results",[row("Verify you are human",href:"https://library.test/article")],true),
            (200,"CAPTCHA results",[row("Verify "),row("",kind:"block"),row("you are human")],true)
        ]
        for (code,title,runs,reload) in cases {
            let frame: [String:Any] = ["address":address,"httpStatus":code,
                "title":title,
                "interactive":false,"javascript":"none","scriptErrors":0,"security":"TLS",
                "controls":[String:Any](),"cookies":[],"images":[String:String](),"runs":runs]
            let data = try JSONSerialization.data(withJSONObject:frame)
            let page = try JSONDecoder().decode(Page.self,from:data)
            let tab = Tab()
            tab.visit(address)
            tab.page = page
            tab.visit("https://library.test/help")
            tab.edits[1] = "draft"
            tab.index -= 1
            let shouldLoad = tab.beginLoad(restoring:true)
            precondition(shouldLoad == reload)
            precondition(tab.loading == shouldLoad && (tab.error == nil) == shouldLoad)
            precondition(tab.task == nil && tab.page == nil && tab.edits.isEmpty)
            tab.index += 1
            precondition(tab.beginLoad(restoring:true))
            tab.index -= 1
            precondition(tab.beginLoad(restoring:true) == shouldLoad)
            // An explicit retry is a fresh request, even at the same address.
            precondition(tab.beginLoad(restoring:false) && tab.error == nil)
            tab.page = page
            tab.visit("https://library.test/article",replacing:true)
            precondition(tab.beginLoad(restoring:true))
            tab.visit(address)
            tab.page = page
            tab.index -= 1
            tab.visit("https://library.test/new")
            precondition(tab.beginLoad(restoring:true))
            precondition(Tab().beginLoad(restoring:true))
        }
        checkScrollHistory()
        try redirectedSearch()
        print("PASS history and explicit retry after 403, 429, verification and ordinary responses")
        try checkDocumentHistory()
        try checkStorage()
        try checkSubmittedStorage()
    }

    static func checkScrollHistory() {
        let tab = Tab()
        let results = "https://library.test/results"
        tab.visit(results)
        tab.y = 760
        tab.visit("https://library.test/movie")
        precondition(tab.y == 0)
        tab.y = 32
        tab.visit(results)
        tab.y = 84
        tab.index -= 1
        precondition(tab.y == 32)
        tab.index -= 1
        precondition(tab.beginLoad(restoring:true) && tab.y == 760)
        tab.zoom = 1.5
        precondition(tab.y == 1140)
        tab.index += 1
        precondition(tab.y == 48)
        tab.visit("https://library.test/other")
        precondition(tab.y == 0 && tab.historyStep(1) == nil)
        tab.y = 16
        tab.visit(results,replacing:true)
        precondition(tab.y == 0)
        tab.index -= 1
        precondition(tab.y == 48)
        print("PASS scroll position across repeated URLs, Back, Forward, zoom and replacement")
    }

    static func checkDocumentHistory() throws {
        let base = "https://library.test/"
        let first = base + "search", second = first + "#books", later = base + "article"
        func frame(_ url: String, _ index: Int, _ length: Int, _ revision: Int,
                   provisional: Bool = false, status: Int = 200, active: Bool = true) throws -> Page {
            let data: [String:Any] = ["address":url,"httpStatus":status,"title":"Results",
                "documentIndex":index,"documentLength":length,"documentRevision":revision,
                "interactive":active,"javascript":active ? "active" : "none","provisional":provisional,
                "scriptErrors":0,"security":"TLS","controls":[String:Any](),
                "cookies":[],"images":[String:String](),"runs":[]]
            return try JSONDecoder().decode(Page.self,from:JSONSerialization.data(withJSONObject:data))
        }
        let tab = Tab()
        tab.visit(second)
        tab.visit(later)
        tab.index -= 1
        precondition(tab.beginLoad(restoring:true))
        let pipe = Pipe()
        tab.input = pipe.fileHandleForWriting
        tab.accept(try frame(second,1,2,1,provisional:true),isSearch:false)
        precondition(tab.historyStep(-1) == .load)
        tab.accept(try frame(second,1,2,1),isSearch:false)
        tab.loading = false
        tab.edits[1] = "draft"
        precondition(tab.historyStep(-1) == .traverse && tab.historyStep(1) == .load)
        precondition(tab.historyStep(0) == nil && tab.historyStep(2) == nil)
        tab.waiting = true
        precondition(tab.historyStep(-1) == nil && tab.historyStep(1) == nil)
        tab.waiting = false
        tab.accept(try frame(first,0,2,1),isSearch:false)
        precondition(tab.historyStep(-1) == .load && tab.historyStep(1) == .traverse)
        precondition(tab.index == 1 && tab.history == ["hive:home", first, later])
        tab.accept(try frame(second,1,2,1),isSearch:false)
        precondition(tab.historyStep(-1) == .traverse && tab.historyStep(1) == .load)
        precondition(tab.input === pipe.fileHandleForWriting && tab.edits[1] == "draft")

        // The same URL and history length can still be a new push after Back.
        tab.accept(try frame(first,0,2,1),isSearch:false)
        tab.accept(try frame(second,1,2,2),isSearch:false)
        precondition(tab.index == 1 && tab.history == ["hive:home", second])
        precondition(tab.historyStep(1) == nil && tab.historyStep(-1) == .traverse)
        tab.stop()
        precondition(tab.historyStep(-1) == nil)

        let invalid = try [frame(first,-1,2,1), frame(first,2,2,1), frame(first,0,33,1),
                           frame(first,1,2,1,status:403), frame(first,1,2,1,active:false),
                           frame("hive:home",1,2,1)]
        for page in invalid { precondition(page.documentHistory == nil) }
        print("PASS live history, external boundaries, interrupted traversal and forward pruning")
    }

    static func checkSubmittedStorage() throws {
        let site = "https://library.test"
        let other = site + ":8443"
        func frame(_ address: String, _ js: String, _ title: String) -> [String:Any] {
            ["address":address,"httpStatus":200,"title":title,"interactive":js == "active",
             "javascript":js,"scriptErrors":0,"security":"TLS","controls":[String:Any](),
             "cookies":[],"images":[String:String](),"runs":[]]
        }
        func decode(_ frame: [String:Any]) throws -> Page {
            try JSONDecoder().decode(Page.self,from:JSONSerialization.data(withJSONObject:frame))
        }
        func snapshot(_ origin: String, _ value: String) -> [String:Any] {
            ["site":origin,"local":[["theme",value]],"session":[["query",value]]]
        }
        func submit(_ expected: String?, title: String = "Search", claimed: String? = nil,
                    navigated: Bool? = true, destinationWrites: Bool = false, blocked: Bool = false) throws {
            let tab = Tab()
            tab.visit(site + "/search")
            tab.page = try decode(frame(tab.address,"active",title))
            var result = frame(site + "/find",destinationWrites ? "active" : "none","Results")
            if let navigated { result["navigated"] = navigated }
            result["submittedStorage"] = snapshot(claimed ?? site,"submit")
            if destinationWrites { result["webStorage"] = snapshot(site,"destination") }
            var page = try decode(result)
            tab.acceptStorage(from:&page,site:site,submittedSite:site,blocked:blocked)
            precondition(page.submittedStorage == nil && page.webStorage == nil)
            let seed = tab.storageSeed(for:site,blocked:false)
            if let expected {
                precondition(seed?["local"] as? [[String]] == [["theme",expected]])
                precondition(seed?["session"] as? [[String]] == [["query",expected]])
            } else {
                precondition(seed == nil)
            }
            precondition(tab.storageSeed(for:other,blocked:false) == nil)
        }
        // A static results page has no script of its own to repeat the write.
        try submit("submit")
        try submit("destination",destinationWrites:true)
        try submit(nil,title:"CAPTCHA")
        try submit(nil,claimed:other)
        try submit(nil,navigated:nil)
        try submit(nil,navigated:false)
        try submit(nil,blocked:true)
        print("PASS submit storage uses the previous document policy and precedes destination writes")
    }

    static func checkStorage() throws {
        let tab = Tab()
        let site = "https://library.test"
        let other = site + ":8443"
        let keys = [["é","one"],["e\u{301}","two"]]
        let full = [["ab",String(repeating:"🎵",count:8191)]]
        func receive(_ origin: String, local: [[String]] = [], session: [[String]] = [],
                     claimed: String? = nil, status: Int = 200, title: String = "Search",
                     provisional: Bool = false, js: String = "active", blocked: Bool = false) throws {
            let storage: [String:Any] = ["site":claimed ?? origin,"local":local,"session":session]
            let frame: [String:Any] = ["address":origin + "/search","httpStatus":status,
                "title":title,"interactive":true,"javascript":js,"scriptErrors":0,"security":"TLS",
                "controls":[String:Any](),"cookies":[],"images":[String:String](),"runs":[],
                "provisional":provisional,"webStorage":storage]
            let data = try JSONSerialization.data(withJSONObject:frame)
            var page = try JSONDecoder().decode(Page.self,from:data)
            tab.acceptStorage(from:&page,site:origin,submittedSite:nil,blocked:blocked)
            precondition(page.webStorage == nil)
        }
        try receive(site,local:keys,session:full)
        precondition(tab.beginLoad(restoring:false))
        precondition(Tab().storageSeed(for:site,blocked:false) == nil)
        precondition(tab.storageSeed(for:site,blocked:true) == nil)
        precondition(tab.storageSeed(for:other,blocked:false) == nil)
        try receive("hive:home",local:keys)
        precondition(tab.storageSeed(for:"hive:home",blocked:false) == nil)
        // A rejected clear or malformed snapshot must leave both stores untouched.
        try receive(other,claimed:site)
        for status in [202,403,429] { try receive(site,status:status) }
        try receive(site,title:"CAPTCHA")
        try receive(site,provisional:true)
        try receive(site,js:"none")
        try receive(site,blocked:true)
        try receive(site,local:[["a","b"],["a","c"]])
        try receive(site,session:[["bad"]])
        try receive(site,session:full + [["x",""]])
        let rows = (0..<128).map { [String($0),""] }
        try receive(site,local:rows + [["128",""]])
        let seed = tab.storageSeed(for:site,blocked:false)
        precondition(seed?["site"] as? String == site)
        precondition(seed?["local"] as? [[String]] == keys)
        precondition(seed?["session"] as? [[String]] == full)
        try receive(site)
        precondition(tab.storageSeed(for:site,blocked:false) == nil)
        try receive(site,local:rows,session:rows)
        for i in 1...15 { try receive("https://\(i).test",local:keys) }
        precondition(tab.storageSeed(for:site,blocked:false) != nil)
        try receive(other,session:keys)
        precondition(tab.storageSeed(for:"https://1.test",blocked:false) == nil)
        precondition(tab.storageSeed(for:site,blocked:false) != nil)
        tab.discardSession()
        precondition(tab.storageSeed(for:site,blocked:false) == nil)
        precondition(tab.storageSeed(for:other,blocked:false) == nil)
        print("PASS tab storage isolation, document policy, UTF-16 limits, eviction and cleanup")
    }
}
