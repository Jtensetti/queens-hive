import AppKit

@main
struct WorkspaceSmoke {
    static func main() throws {
        let suite = "io.tensetti.test." + UUID().uuidString
        let defaults = UserDefaults(suiteName:suite)!
        defer { defaults.removePersistentDomain(forName:suite) }
        let spaces = Workspaces(defaults:defaults)
        precondition(spaces.active.searchProvider == .mojeek)
        let legacy = Data(#"{"id":"guest","name":"Gäst","pinned":false,"accent":"Iris","tools":{}}"#.utf8)
        let upgraded = try JSONDecoder().decode(Workspace.self,from:legacy)
        precondition(upgraded.accent == "Iris" && upgraded.searchProvider == .mojeek)
        let endpoints: [(SearchProvider,String)] = [
            (.mojeek,"https://www.mojeek.com/search?q="),
            (.qwant,"https://www.qwant.com/?q="),
            (.duckDuckGo,"https://html.duckduckgo.com/html/?q="),
            (.google,"https://www.google.com/search?q=")
        ]
        for (engine, endpoint) in endpoints {
            let term = "röda hus & C++ #1"
            let url = engine.address(for:term)!
            precondition(url == endpoint + "r%C3%B6da%20hus%20%26%20C%2B%2B%20%231")
            precondition(SearchProvider.originalQuery(url) == term)
            precondition(SearchProvider.originalQuery(url + "&token=private") == nil)
            precondition(engine.address(for:String(repeating:"ö",count:2000)) == nil)
        }
        let one = Workspace(id:UUID().uuidString,name:"One")
        spaces.select(one)
        var distinct = one; distinct.tools["https://a.example"] = SiteTools(css:"p{color:red}",js:"")
        distinct.compactTabs = true
        distinct.blockJS = true
        distinct.defaultPolicy = "hybrid"
        distinct.searchProvider = .duckDuckGo
        spaces.update(distinct)
        let reopened = Workspaces(defaults:defaults)
        precondition(reopened.id == "guest" && reopened.active.tools.isEmpty)
        precondition(reopened.profiles.first(where:{$0.id == one.id})?.tools["https://a.example"]?.css == "p{color:red}")
        precondition(reopened.active.blockJS == nil && reopened.active.compactTabs == nil)
        let saved = reopened.profiles.first(where: { $0.id == one.id })!
        precondition(saved.searchProvider == .duckDuckGo && reopened.active.searchProvider == .mojeek)
        precondition(saved.defaultPolicy == "hybrid" && reopened.active.defaultPolicy == nil)
        precondition(saved.blockJS == true && saved.compactTabs == true)
        precondition(Workspaces.site("https://a.example:443/a") == "https://a.example")
        precondition(Workspaces.site("https://a.example:444/a") != Workspaces.site("https://a.example/a"))
        let vault = Vault(profile:one.id,site:"https://fixture.invalid")
        defer { try? vault.remove("fixture") }
        try vault.save("fixture","synthetic-one")
        let found = try vault.accounts(), first = try vault.read("fixture")
        precondition(found == ["fixture"] && first == "synthetic-one")
        let otherSite = try Vault(profile:one.id,site:"https://other.invalid").accounts()
        let otherProfile = try Vault(profile:UUID().uuidString,site:vault.site).accounts()
        precondition(otherSite.isEmpty && otherProfile.isEmpty)
        try vault.save("fixture","synthetic-two")
        let updated = try vault.read("fixture"); precondition(updated == "synthetic-two")
        try vault.remove("fixture")
        let empty = try vault.accounts(); precondition(empty.isEmpty)
        print("PASS profile isolation and Keychain create, select, update and delete")
    }
}
