import Foundation

@main struct NavigationHistory {
    static func main() throws {
        let address = "https://library.test/search?q=books"
        func row(_ data: String, kind: String = "text", href: String = "") -> [String:Any] {
            ["kind":kind,"data":data,"target":-1,"tracks":[],"href":href,"color":"inherit",
             "size":"normal","anchor":"","align":"start","family":"","image":"","indent":0,
             "bold":false,"italic":false,"mono":false,"pre":false]
        }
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
        print("PASS history and explicit retry after 403, 429, verification and ordinary responses")
    }
}
