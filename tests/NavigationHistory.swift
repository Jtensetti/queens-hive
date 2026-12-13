import Foundation

@main struct NavigationHistory {
    static func main() throws {
        let address = "https://library.test/search?q=books"
        for (code,title,reload) in [(403,"Response",false), (429,"Response",false),
                                    (202,"Captcha",false), (200,"Response",true),
                                    (200,"  CAPTCHA  ",false), (200,"reCAPTCHA",false),
                                    (200,"Captcha – Search results",true), (200,"How CAPTCHA works",true)] {
            let frame: [String:Any] = ["address":address,"httpStatus":code,
                "title":title,
                "interactive":false,"javascript":"none","scriptErrors":0,"security":"TLS",
                "controls":[String:Any](),"cookies":[],"images":[String:String](),"runs":[]]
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
