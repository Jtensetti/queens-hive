import SwiftUI

@main struct Hive: App {
    var body: some Scene { WindowGroup { Browser() } }
}

private struct SiteSearchField: View {
    let search: SiteSearch
    let open: (URL) -> Void
    @State private var text = ""
    @State private var invalid = false

    private func submit() {
        guard let url=search.destination(text) else { invalid=true; return }
        open(url)
    }

    var body: some View {
        HStack {
            TextField(search.label,text:$text).textFieldStyle(.roundedBorder)
                .textInputAutocapitalization(.never).autocorrectionDisabled()
                .submitLabel(.search).onSubmit(submit).accessibilityLabel(search.fieldLabel)
            Button("Sök",action:submit).buttonStyle(.bordered).controlSize(.large)
                .disabled(text.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty)
                .accessibilityLabel(search.label)
        }.alert("Kontrollera sökningen",isPresented:$invalid) { Button("OK") {} } message: {
            Text("Skriv ett kortare sökord utan radbrytningar.")
        }
    }
}

struct Browser: View {
    @Environment(\.colorScheme) private var colorScheme
    @AppStorage("searchEngine") private var engine: SearchEngine = .mojeek
    @State private var tabs = [Tab()]
    @State private var selected = 0
    @State private var field = ""
    @State private var documentURL: URL?
    @State private var rows = [Row]()
    @State private var panels = [Row]()
    @State private var showPanels = false
    @State private var siteSearch: SiteSearch?
    @State private var message = ""
    @State private var loading = false
    @State private var showTabs = false
    @State private var editing = false
    @State private var invalid = false
    @State private var ticket = UUID()
    @FocusState private var typing: Bool
    var current: Tab { tabs[selected] }

    func show() {
        editing = false; typing = false
        documentURL = current.url
        field = current.url?.absoluteString ?? ""
        rows = []
        panels = []
        showPanels = false
        siteSearch = nil
        message = current.refusal?.advice(search:current.query != nil) ?? ""
        loading = current.url != nil && current.refusal == nil
        ticket = UUID()
    }
    func open(_ url: URL, row: Row, page: UUID) {
        guard ticket == page else { return }
        tabs[selected].follow(url, continuation:row.continuation)
        show()
    }
    func submit() {
        guard let url = engine.destination(field) else { invalid = true; return }
        tabs[selected].visit(url,query:SearchEngine.isQuery(field) ? field : nil)
        show()
    }
    func newTab() { tabs.append(Tab()); selected = tabs.count-1; showTabs = false; show(); typing = true }
    func close(_ index: Int) {
        tabs.remove(at:index)
        if tabs.isEmpty { tabs = [Tab()] }
        if selected > index { selected -= 1 }
        selected = min(selected,tabs.count-1)
        showTabs = false
        show()
    }
    var body: some View {
        let page = ticket
        VStack(spacing:8) {
            if let url = documentURL, let host = url.host {
                Button { field = url.absoluteString; editing = true; typing = true } label: {
                    Label(host,systemImage:"magnifyingglass").font(.subheadline)
                        .lineLimit(1).truncationMode(.middle).frame(minHeight:44)
                }.accessibilityLabel("Sök eller ändra webbadress, "+host)
            }
            ScrollView {
                LazyVStack(alignment:.leading,spacing:14) {
                    if let query=current.query {
                        Button("Byt sökmotor") { field=query; editing=true; typing=false }.frame(minHeight:44)
                    }
                    if current.url == nil {
                        Color.clear.frame(height:1)
                    } else if loading { ProgressView("Öppnar sidan…") }
                    else {
                        if !message.isEmpty { Text(message) }
                        if let search=siteSearch {
                            SiteSearchField(search:search) { url in
                                guard page==ticket, !editing, current.refusal==nil else { return }
                                tabs[selected].visit(url,siteSearch:true)
                                show()
                            }
                        }
                        if !panels.isEmpty {
                            Button {
                                guard page == ticket else { return }
                                showPanels.toggle()
                            } label: {
                                Label(showPanels ? "Dölj sidans paneler" : "Visa sidans paneler",
                                      systemImage:showPanels ? "chevron.up" : "chevron.down")
                                    .frame(minHeight:44)
                            }.accessibilityValue(showPanels ? "Utökad" : "Hopfälld")
                        }
                        ForEach(showPanels ? panels + rows : rows) { row in
                            if let url = row.link {
                                Button { open(url, row:row, page:page) } label: { Text(row.text).underline().multilineTextAlignment(.leading).frame(minHeight:44) }
                                    .accessibilityHint(url.host ?? "")
                            } else { Text(row.text).font(row.heading ? .title2.bold() : .body).textSelection(.enabled) }
                        }
                        Button(current.refusal == nil ? "Ladda om sidan" : "Försök igen") {
                            guard page == ticket else { return }
                            tabs[selected].refusal = nil
                            show()
                        }.frame(minHeight:44)
                    }
                }.padding(12)
            }.id(ticket)
            .overlay {
                if current.url == nil || editing {
                    ZStack {
                        if editing {
                            Color.black.opacity(0.18).onTapGesture { editing=false; typing=false }
                        }
                        VStack(spacing:16) {
                            if current.url == nil { Text("Queen’s Hive").font(.title2.bold()) }
                            HStack {
                                TextField("Sök eller skriv adress",text:$field).textFieldStyle(.roundedBorder)
                                    .keyboardType(.webSearch).textInputAutocapitalization(.never).autocorrectionDisabled()
                                    .submitLabel(.go).onSubmit(submit).focused($typing).accessibilityLabel("Sök eller skriv en webbadress")
                                Button(SearchEngine.isQuery(field) ? "Sök" : "Öppna",action:submit).buttonStyle(.borderedProminent).controlSize(.large)
                            }.padding(.horizontal)
                            HStack {
                                Text("Sökmotor").font(.subheadline)
                                Picker("Sökmotor",selection:$engine) {
                                    ForEach(SearchEngine.allCases,id:\.self) { option in
                                        Text(option.rawValue).tag(option)
                                    }
                                }.pickerStyle(.menu).frame(minHeight:44)
                                if editing {
                                    Spacer()
                                    Button("Avbryt") { editing=false; typing=false }.frame(minHeight:44)
                                }
                            }.padding(.horizontal)
                            if !editing { Text("Läsläge för text och länkar").font(.footnote).foregroundStyle(.secondary) }
                        }.padding(.vertical).frame(maxWidth:560).background(.regularMaterial,in:RoundedRectangle(cornerRadius:20)).padding(8)
                    }
                }
            }
            Divider()
            HStack {
                Button("Bakåt") { tabs[selected].index -= 1; show() }.disabled(current.index<0)
                Spacer()
                Button("Framåt") { tabs[selected].index += 1; show() }.disabled(current.index+1>=current.history.count)
                Spacer()
                Button("Flikar (\(tabs.count))") { showTabs = true }
                Spacer()
                Button("Ny flik",action:newTab)
            }.buttonStyle(.plain).foregroundStyle(.tint).controlSize(.regular).padding(.horizontal,8).frame(minHeight:48)
        }.tint(colorScheme == .dark ? Color.mint : Color(red:0.03,green:0.35,blue:0.32))
        .alert("Kontrollera det du skrev",isPresented:$invalid) { Button("OK") {} } message: { Text("Skriv ett sökord eller en giltig HTTPS-adress, till exempel example.org.") }
        .sheet(isPresented:$showTabs) {
            NavigationStack {
                List {
                    ForEach(Array(tabs.enumerated()),id:\.element.id) { index, tab in
                        Button { selected=index; showTabs=false; show() } label: {
                            HStack {
                                Text(tab.url?.absoluteString ?? "Ny flik").lineLimit(2)
                                if index==selected { Image(systemName:"checkmark") }
                            }.frame(minHeight:44)
                        }
                    }
                    Button("Ny flik",action:newTab)
                    Button("Stäng aktuell flik",role:.destructive) { close(selected) }
                }.navigationTitle("Öppna flikar")
                    .toolbar { Button("Klar") { showTabs=false } }
            }
        }
        .task(id:ticket) {
            guard let url=current.url, current.refusal == nil else { return }
            let id=ticket
            do {
                let result = try await readPage(url,search:current.query != nil,siteSearch:current.isSiteSearch)
                guard ticket==id, !Task.isCancelled else { return }
                let displayed = tabs[selected].loaded(result)
                documentURL = displayed
                if !editing { field = displayed.absoluteString }
                rows=result.rows
                panels=result.panels
                siteSearch=result.siteSearch
                if let refusal=result.refusal { message=refusal.advice(search:current.query != nil) }
                else if rows.isEmpty && panels.isEmpty && siteSearch==nil { message="Ingen läsbar text. Sidan kan kräva JavaScript." }
            } catch {
                guard ticket==id, !Task.isCancelled else { return }
                if let refusal = error as? AccessRefused {
                    tabs[selected].refusal = refusal
                    message = refusal.advice(search:current.query != nil)
                } else {
                    message="Sidan kunde inte öppnas. Kontrollera adressen. Läsläget stöder textsidor upp till 2 MB."
                }
            }
            loading=false
        }
    }
}
