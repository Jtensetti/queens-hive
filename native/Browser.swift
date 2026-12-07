import AppKit

private func symbolButton(_ symbol: String, _ label: String, _ target: AnyObject, _ action: Selector) -> NSButton {
    let b = NSButton(image: NSImage(systemSymbolName: symbol, accessibilityDescription: label) ?? NSImage(),
                     target: target, action: action)
    b.bezelStyle = .accessoryBarAction
    b.isBordered = false
    b.toolTip = label
    b.setAccessibilityLabel(label)
    return b
}

final class Browser: NSObject, NSApplicationDelegate, NSWindowDelegate, NSTextFieldDelegate {
    private var window: NSWindow!
    private let rail = NSStackView()
    private let scroll = NSScrollView()
    private let canvas = Canvas()
    private let origin = NSTextField(labelWithString: "")
    private let status = NSTextField(labelWithString: "")
    private let errorLabel = NSTextField(wrappingLabelWithString: "")
    private let palette = NSTextField()
    private let suggestions = NSStackView()
    private var options: [Choice] = []
    private var highlighted = 0
    private var revision = 0
    private let matchingQueue = DispatchQueue(label:"io.tensetti.queens-hive.palette", qos:.userInitiated)
    private var pendingMatch: DispatchWorkItem?
    private var tabNames: [[String:String]] { tabs.map { ["title":$0.title,"address":$0.address] } }
    private var backButton: NSButton!
    private var forwardButton: NSButton!
    private let policyMenu = NSMenu(title: "Anslutning")
    private var monitor: Any?
    private var tabs = [Tab()]
    private var recentlyClosed: [Tab] = []
    private var finding = false
    private var selected = 0
    private var tab: Tab { tabs[selected] }
    private var lastWidth: CGFloat = 0

    func applicationDidFinishLaunching(_ note: Notification) {
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1040, height: 720),
                          styleMask: [.titled, .closable, .resizable, .miniaturizable], backing: .buffered, defer: false)
        window.title = "Queen’s Hive"
        window.minSize = NSSize(width: 520, height: 360)
        window.delegate = self
        window.appearance = NSAppearance(named: .aqua)
        window.setFrameAutosaveName("QueensHive")
        configureMenu()
        configureWindow()
        monitor = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] event in
            self?.key(event) == true ? nil : event
        }
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        load(tab)
    }

    private func configureMenu() {
        let bar = NSMenu()
        let app = NSMenu()
        let root = NSMenuItem()
        root.submenu = app; bar.addItem(root)
        app.addItem(withTitle: "Avsluta Queen’s Hive", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let nav = NSMenu(title: "Navigering")
        let item = NSMenuItem(title: nav.title, action: nil, keyEquivalent: "")
        item.submenu = nav; bar.addItem(item)
        for (s,k,a) in [("Öppna…","k",#selector(openPalette)),("Ny flik","t",#selector(newTab)),
                        ("Stäng flik","w",#selector(closeTab)),("Bakåt","[",#selector(back)),
                        ("Framåt","]",#selector(forward)),("Läs om","r",#selector(reloadPage))] {
            nav.addItem(withTitle: s, action: a, keyEquivalent: k).target = self
        }
        let restore = nav.addItem(withTitle: "Öppna stängd flik", action: #selector(reopenTab), keyEquivalent: "t")
        restore.target = self; restore.keyEquivalentModifierMask = [.command, .shift]
        nav.addItem(withTitle: "Sök på sidan…", action: #selector(openFind), keyEquivalent: "f").target = self
        let edit = NSMenu(title: "Redigera")
        let editing = NSMenuItem(title: edit.title, action: nil, keyEquivalent: "")
        editing.submenu = edit; bar.addItem(editing)
        for (s,k,a) in [("Kopiera","c","copy:"),("Klistra in","v","paste:"),("Markera allt","a","selectAll:")] {
            edit.addItem(withTitle: s, action: Selector(a), keyEquivalent: k)
        }
        let security = NSMenuItem(title: policyMenu.title, action: nil, keyEquivalent: "")
        security.submenu = policyMenu; bar.addItem(security)
        for mode in Policy.allCases {
            let item = policyMenu.addItem(withTitle: mode.name, action: #selector(setPolicy(_:)), keyEquivalent: "")
            item.representedObject = mode.rawValue; item.target = self
        }
        NSApp.mainMenu = bar
    }

    private func configureWindow() {
        let root = NSView()
        window.contentView = root
        let strip = NSView()
        strip.wantsLayer = true; strip.layer?.backgroundColor = ink.cgColor
        let railScroll = NSScrollView()
        railScroll.drawsBackground = false; railScroll.hasVerticalScroller = true
        railScroll.scrollerStyle = .overlay; railScroll.autohidesScrollers = true
        rail.orientation = .vertical; rail.spacing = 7; rail.alignment = .centerX
        railScroll.documentView = rail
        rail.translatesAutoresizingMaskIntoConstraints = false
        let plus = symbolButton("plus", "Ny flik (⌘T)", self, #selector(newTab))
        plus.contentTintColor = .white
        let header = NSStackView()
        header.spacing = 9; header.orientation = .horizontal
        backButton = symbolButton("chevron.backward", "Bakåt (⌘[)", self, #selector(back))
        forwardButton = symbolButton("chevron.forward", "Framåt (⌘])", self, #selector(forward))
        let open = symbolButton("command", "Öppna (⌘K)", self, #selector(openPalette))
        origin.font = .systemFont(ofSize: 13, weight: .semibold); origin.lineBreakMode = .byTruncatingMiddle
        origin.maximumNumberOfLines = 1
        status.font = .monospacedSystemFont(ofSize: 10, weight: .regular); status.textColor = .secondaryLabelColor
        status.lineBreakMode = .byTruncatingTail
        status.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        let spring = NSView()
        for v in [backButton!,forwardButton!,origin,spring,status,open] { header.addArrangedSubview(v) }
        spring.setContentHuggingPriority(.init(1), for: .horizontal)
        scroll.hasVerticalScroller = true; scroll.autohidesScrollers = true; scroll.documentView = canvas
        canvas.follow = { [weak self] url in self?.visit(url) }
        canvas.edited = { [weak self] node, value in self?.tab.edits[node] = value }
        canvas.clickNode = { [weak self] node in self?.click(node) }
        let edge = NSBox(); edge.boxType = .separator
        for v in [strip,header,edge,scroll,errorLabel,palette,suggestions] as [NSView] {
            v.translatesAutoresizingMaskIntoConstraints = false; root.addSubview(v)
        }
        for v in [railScroll,plus] as [NSView] { v.translatesAutoresizingMaskIntoConstraints = false; strip.addSubview(v) }
        errorLabel.textColor = ink; errorLabel.font = .systemFont(ofSize: 16)
        errorLabel.isSelectable = true; errorLabel.isHidden = true
        palette.placeholderString = "Öppna webbadress…"
        palette.font = .systemFont(ofSize: 20); palette.bezelStyle = .roundedBezel
        palette.target = self; palette.action = #selector(submit); palette.delegate = self
        palette.isHidden = true
        suggestions.orientation = .vertical; suggestions.spacing = 2; suggestions.alignment = .leading
        suggestions.wantsLayer = true; suggestions.layer?.backgroundColor = NSColor.windowBackgroundColor.cgColor
        suggestions.layer?.cornerRadius = 8; suggestions.isHidden = true
        NSLayoutConstraint.activate([
            strip.leadingAnchor.constraint(equalTo:root.leadingAnchor), strip.topAnchor.constraint(equalTo:root.topAnchor),
            strip.bottomAnchor.constraint(equalTo:root.bottomAnchor), strip.widthAnchor.constraint(equalToConstant:62),
            plus.centerXAnchor.constraint(equalTo:strip.centerXAnchor), plus.topAnchor.constraint(equalTo:strip.topAnchor,constant:12),
            plus.widthAnchor.constraint(equalToConstant:40), plus.heightAnchor.constraint(equalToConstant:32),
            railScroll.topAnchor.constraint(equalTo:plus.bottomAnchor,constant:14), railScroll.leadingAnchor.constraint(equalTo:strip.leadingAnchor),
            railScroll.trailingAnchor.constraint(equalTo:strip.trailingAnchor), railScroll.bottomAnchor.constraint(equalTo:strip.bottomAnchor),
            rail.widthAnchor.constraint(equalTo:railScroll.contentView.widthAnchor),
            rail.topAnchor.constraint(equalTo:railScroll.contentView.topAnchor), rail.leadingAnchor.constraint(equalTo:railScroll.contentView.leadingAnchor),
            header.leadingAnchor.constraint(equalTo:strip.trailingAnchor,constant:12), header.trailingAnchor.constraint(equalTo:root.trailingAnchor,constant:-14),
            header.topAnchor.constraint(equalTo:root.topAnchor), header.heightAnchor.constraint(equalToConstant:46),
            edge.topAnchor.constraint(equalTo:header.bottomAnchor), edge.leadingAnchor.constraint(equalTo:strip.trailingAnchor),
            edge.trailingAnchor.constraint(equalTo:root.trailingAnchor),
            scroll.topAnchor.constraint(equalTo:edge.bottomAnchor), scroll.leadingAnchor.constraint(equalTo:strip.trailingAnchor),
            scroll.trailingAnchor.constraint(equalTo:root.trailingAnchor), scroll.bottomAnchor.constraint(equalTo:root.bottomAnchor),
            errorLabel.leadingAnchor.constraint(equalTo:scroll.leadingAnchor,constant:32), errorLabel.trailingAnchor.constraint(equalTo:scroll.trailingAnchor,constant:-32),
            errorLabel.topAnchor.constraint(equalTo:scroll.topAnchor,constant:42),
            palette.centerXAnchor.constraint(equalTo:scroll.centerXAnchor), palette.topAnchor.constraint(equalTo:scroll.topAnchor,constant:18),
            palette.widthAnchor.constraint(lessThanOrEqualToConstant:570), palette.widthAnchor.constraint(lessThanOrEqualTo:scroll.widthAnchor,constant:-36),
            palette.heightAnchor.constraint(equalToConstant:44),
            suggestions.topAnchor.constraint(equalTo:palette.bottomAnchor,constant:3),
            suggestions.leadingAnchor.constraint(equalTo:palette.leadingAnchor),
            suggestions.trailingAnchor.constraint(equalTo:palette.trailingAnchor)
        ])
        let stretch = palette.widthAnchor.constraint(equalTo:scroll.widthAnchor,constant:-36)
        stretch.priority = .defaultHigh; stretch.isActive = true
        scroll.contentView.postsFrameChangedNotifications = true
        NotificationCenter.default.addObserver(self, selector: #selector(resized), name: NSView.frameDidChangeNotification, object: scroll.contentView)
    }

    @objc private func resized() {
        guard lastWidth != scroll.contentSize.width else { return }
        lastWidth = scroll.contentSize.width
        canvas.reflow()
    }

    private func refreshRail() {
        for v in rail.arrangedSubviews { rail.removeArrangedSubview(v); v.removeFromSuperview() }
        for (i,t) in tabs.enumerated() {
            let local = t.address.hasPrefix("hive:")
            let base = URL(string:t.address)?.host ?? ""
            let letter = String(base.replacingOccurrences(of:"www.",with:"",options:.anchored).prefix(1)).uppercased()
            let b = NSButton(title: local ? "⬢" : (letter.isEmpty ? "◇" : letter), target: self, action: #selector(choose(_:)))
            b.tag = i; b.toolTip = t.title + "\n" + t.address
            b.setAccessibilityLabel("Flik \(i+1), \(t.title)")
            b.isBordered = false; b.wantsLayer = true
            b.layer?.cornerRadius = 11
            b.layer?.backgroundColor = (i == selected ? NSColor(srgbRed:0.98,green:0.73,blue:0.30,alpha:1) : NSColor(white:0.25,alpha:1)).cgColor
            b.attributedTitle = NSAttributedString(string:b.title,attributes:[.foregroundColor:i == selected ? ink : NSColor.white,
                                                                      .font:NSFont.systemFont(ofSize:19,weight:.semibold)])
            rail.addArrangedSubview(b)
            b.widthAnchor.constraint(equalToConstant:40).isActive = true; b.heightAnchor.constraint(equalToConstant:40).isActive = true
        }
        if rail.arrangedSubviews.indices.contains(selected) {
            let button = rail.arrangedSubviews[selected]
            rail.layoutSubtreeIfNeeded(); button.scrollToVisible(button.bounds)
        }
    }

    private func display() {
        refreshRail()
        backButton.isEnabled = tab.index > 0
        forwardButton.isEnabled = tab.index + 1 < tab.history.count
        let u = URL(string:tab.address)
        origin.stringValue = tab.address.hasPrefix("hive:") ? "Queen’s Hive" : ((u?.host ?? tab.address) + (u?.port.map { ":\($0)" } ?? ""))
        origin.toolTip = tab.address
        status.stringValue = tab.loading ? "Laddar…" : (tab.page?.security ?? tab.mode.name)
        status.toolTip = status.stringValue
        if let page = tab.page {
            if page.javascript == "blocked-csp" { status.toolTip = status.stringValue + " · Sidans CSP begränsar skript" }
            if page.javascript == "stopped" { status.toolTip = status.stringValue + " · Sidskript stoppades" }
            if page.scriptErrors > 0 { status.toolTip = status.stringValue + " · Skriptfel: " + String(page.scriptErrors) }
        }
        for item in policyMenu.items { item.state = (item.representedObject as? String) == tab.mode.rawValue ? .on : .off }
        window.title = tab.title + " · Queen’s Hive"
        errorLabel.stringValue = tab.error ?? ""; errorLabel.isHidden = tab.error == nil
        canvas.show(tab.page?.runs ?? [], images:tab.page?.images ?? [:], scale:tab.zoom, edits:tab.edits)
        canvas.scroll(NSPoint(x:0,y:tab.y))
    }

    private func load(_ t: Tab) {
        t.stop()
        t.edits = [:]; t.page = nil; t.error = nil; t.loading = true
        let generation = t.sequence
        if t === tab { display() }
        guard let dir = Bundle.main.resourceURL else { return }
        let choices: [String?] = [dir.appendingPathComponent("python/bin/python3.15").path, ProcessInfo.processInfo.environment["QH_PYTHON"], "/opt/homebrew/opt/python@3.15/bin/python3.15",
                       "/usr/local/opt/python@3.15/bin/python3.15","/Library/Frameworks/Python.framework/Versions/3.15/bin/python3.15"]
        guard let python = choices.compactMap({$0}).first(where:{FileManager.default.isExecutableFile(atPath:$0)}) else {
            t.error = "Installera Python 3.15 med brew install python@3.15 och läs sedan om sidan."; t.loading = false
            if t === tab { display() }; return
        }
        let child = Process()
        child.executableURL = URL(fileURLWithPath:python)
        child.arguments = ["-E", "-s", "-B", dir.appendingPathComponent("host/browser.py").path, dir.appendingPathComponent("hive-page").path]
        let input = Pipe(), output = Pipe()
        child.standardInput = input; child.standardOutput = output
        do { try child.run() } catch {
            t.error = error.localizedDescription; t.loading = false; if t === tab { display() }; return
        }
        t.task = child
        t.input = input.fileHandleForWriting
        DispatchQueue.global(qos: .userInitiated).async {
            let reader = output.fileHandleForReading
            var buffer = Data()
            while true {
                let chunk = reader.availableData
                if chunk.isEmpty { break }
                buffer.append(chunk)
                if buffer.count > 32 * 1024 * 1024 { break }
                while let end = buffer.firstIndex(of: 10) {
                    let line = Data(buffer[..<end])
                    buffer.removeSubrange(...end)
                    let page = try? JSONDecoder().decode(Page.self, from: line)
                    let error = page == nil ? (try? JSONSerialization.jsonObject(with: line) as? [String:Any])?["error"] as? String : nil
                    DispatchQueue.main.async {
                        guard t.sequence == generation else { return }
                        self.received(page, error: error, in: t)
                    }
                }
            }
            try? reader.close()
            DispatchQueue.main.async {
                guard t.sequence == generation else { return }
                if t.waiting || t.page?.interactive == true {
                    self.failed("Dokumentprocessen avslutades.", in: t)
                } else { t.stop() }
            }
        }
        send(["address": t.address, "mode": t.mode.rawValue, "live": true], to: t)
    }

    private func failed(_ message: String, in t: Tab) {
        t.stop()
        t.error = message + "\n\nAnslutningsläge: " + t.mode.name
        if t === tab { display() }
    }

    private func send(_ message: [String:Any], to t: Tab) {
        guard let input = t.input, !t.waiting else { return }
        do {
            var data = try JSONSerialization.data(withJSONObject: message)
            data.append(10)
            try input.write(contentsOf: data)
        } catch { failed(error.localizedDescription, in: t); return }
        t.waiting = true
        t.request += 1
        let request = t.request, generation = t.sequence
        DispatchQueue.main.asyncAfter(deadline: .now()+30) {
            guard t.sequence == generation && t.request == request && t.waiting else { return }
            self.failed("Tidsgränsen för sidan passerades.", in: t)
        }
    }

    private func received(_ page: Page?, error: String?, in t: Tab) {
        guard let page else { failed(error ?? "Ogiltigt svar från dokumentprocessen.", in: t); return }
        let first = t.page == nil
        t.waiting = false; t.loading = false
        if !first, let url = page.follow {
            t.visit(url); load(t); return
        }
        if !first && t === tab { t.y = scroll.contentView.bounds.origin.y }
        t.page = page; t.history[t.index] = page.address
        if !page.interactive { try? t.input?.close(); t.input = nil }
        if t === tab {
            display()
            if first, let fragment = URL(string: t.address)?.fragment?.removingPercentEncoding { canvas.reveal(fragment) }
        } else { refreshRail() }
    }

    private func click(_ node: Int) {
        guard tab.page?.interactive == true && !tab.waiting else { return }
        let edits = Dictionary(uniqueKeysWithValues: tab.edits.map { (String($0.key), String($0.value.prefix(4096))) })
        tab.edits = [:]
        send(["op": "click", "node": node, "edits": edits], to: tab)
    }

    private func visit(_ address: String) {
        tab.visit(address); load(tab)
    }
    private func select(_ i: Int) {
        guard tabs.indices.contains(i), i != selected else { return }
        tab.y = scroll.contentView.bounds.origin.y
        selected = i; dismiss(); display()
    }
    @objc private func choose(_ b: NSButton) { select(b.tag) }
    @objc private func newTab() {
        tab.y = scroll.contentView.bounds.origin.y
        tabs.append(Tab()); selected = tabs.count - 1; load(tab); openPalette()
    }
    @objc private func closeTab() {
        tab.y = scroll.contentView.bounds.origin.y
        tab.stop(); recentlyClosed.append(tab)
        if recentlyClosed.count > 16 { recentlyClosed.removeFirst() }
        tabs.remove(at:selected)
        if tabs.isEmpty { tabs = [Tab()]; selected = 0; dismiss(); load(tab) }
        else { selected = min(selected,tabs.count-1); dismiss(); display() }
    }
    @objc private func reopenTab() {
        guard let restored = recentlyClosed.popLast() else { return }
        tab.y = scroll.contentView.bounds.origin.y
        tabs.append(restored); selected = tabs.count - 1; dismiss()
        if restored.page == nil || restored.page?.interactive == true { load(restored) } else { display() }
    }
    @objc private func back() { if tab.index > 0 { tab.index -= 1; tab.y = 0; load(tab) } }
    @objc private func forward() { if tab.index + 1 < tab.history.count { tab.index += 1; tab.y = 0; load(tab) } }
    @objc private func reloadPage() { load(tab) }
    @objc private func setPolicy(_ item: NSMenuItem) {
        guard let raw = item.representedObject as? String, let p = Policy(rawValue:raw), p != tab.mode else { return }
        tab.mode = p; load(tab)
    }
    @objc private func openPalette() {
        finding = false; palette.placeholderString = "Webbadress, @flik eller :kommando"
        palette.isHidden = false; palette.stringValue = tab.address == "hive:home" ? "" : tab.address
        window.makeFirstResponder(palette); palette.selectText(nil); refreshChoices()
    }
    @objc private func openFind() {
        suggestions.isHidden = true; finding = true; palette.placeholderString = "Sök på sidan…"; palette.stringValue = ""
        palette.isHidden = false; window.makeFirstResponder(palette)
    }
    private func dismiss() { palette.isHidden = true; suggestions.isHidden = true; window.makeFirstResponder(canvas) }
    func controlTextDidChange(_ notification: Notification) {
        if !finding && !palette.isHidden { refreshChoices() }
    }

    private func refreshChoices() {
        revision += 1
        let ticket = revision, query = palette.stringValue, names = tabNames
        pendingMatch?.cancel()
        options = []; highlighted = 0; showChoices()
        let work = DispatchWorkItem { [weak self] in
            let rows = choices(for:query, tabs:names)
            DispatchQueue.main.async {
                guard let self, self.revision == ticket, !self.palette.isHidden, !self.finding else { return }
                self.options = rows; self.showChoices()
            }
        }
        pendingMatch = work
        matchingQueue.asyncAfter(deadline:.now()+0.04, execute:work)
    }

    private func showChoices() {
        for v in suggestions.arrangedSubviews { suggestions.removeArrangedSubview(v); v.removeFromSuperview() }
        suggestions.isHidden = options.isEmpty || palette.isHidden || finding
        for (i,c) in options.enumerated() {
            let b = NSButton(title:"  " + c.label + "    " + c.detail, target:self, action:#selector(pickChoice(_:)))
            b.tag = i; b.isBordered = false; b.alignment = .left; b.lineBreakMode = .byTruncatingTail
            b.font = .systemFont(ofSize:13,weight:i == highlighted ? .semibold : .regular)
            b.contentTintColor = i == highlighted ? amber : ink
            suggestions.addArrangedSubview(b)
            b.widthAnchor.constraint(equalTo:suggestions.widthAnchor).isActive = true
            b.heightAnchor.constraint(equalToConstant:30).isActive = true
        }
    }

    @objc private func pickChoice(_ b: NSButton) {
        if options.indices.contains(b.tag) { apply(options[b.tag]) }
    }

    private func copyAddress() {
        NSPasteboard.general.clearContents(); NSPasteboard.general.setString(tab.address, forType:.string)
    }

    private func apply(_ choice: Choice) {
        if ["tabs","commands"].contains(choice.action) {
            palette.stringValue = choice.action == "tabs" ? "@" : ":"
            window.makeFirstResponder(palette)
            if let editor = palette.currentEditor() { editor.selectedRange = NSRange(location:1,length:0) }
            refreshChoices(); return
        }
        dismiss()
        switch choice.action {
        case "open": visit(choice.target)
        case "tab": select(choice.index)
        case "new": newTab()
        case "restore": reopenTab()
        case "find": openFind()
        case "copy": copyAddress()
        case "keys": visit("hive:keys")
        default:
            if let mode = Policy(rawValue:choice.action) { tab.mode = mode; load(tab) }
        }
    }

    @objc private func submit() {
        if finding {
            let term = palette.stringValue; dismiss()
            if !canvas.find(term) && !term.isEmpty { NSSound.beep() }
            return
        }
        let current = choices(for:palette.stringValue, tabs:tabNames)
        guard current.indices.contains(highlighted) else { NSSound.beep(); return }
        apply(current[highlighted])
    }
    private func key(_ e: NSEvent) -> Bool {
        let mods = e.modifierFlags.intersection(.deviceIndependentFlagsMask)
        let c = e.charactersIgnoringModifiers?.lowercased() ?? ""
        if !palette.isHidden && !finding && !options.isEmpty && [125,126].contains(e.keyCode) {
            highlighted = (highlighted + (e.keyCode == 125 ? 1 : options.count - 1)) % options.count
            showChoices(); return true
        }
        if e.keyCode == 53 {
            if !palette.isHidden { dismiss(); return true }
            if tab.loading { tab.stop(); tab.error = "Laddningen avbröts."; display(); return true }
        }
        if mods.contains(.control) && e.keyCode == 48 {
            select((selected + (mods.contains(.shift) ? tabs.count-1 : 1)) % tabs.count); return true
        }
        guard mods.contains(.command) else { return false }
        if let n = Int(c), n > 0 && n <= 9 { select(n-1); return true }
        switch c {
        case "k","l": openPalette()
        case "t": if mods.contains(.shift) { reopenTab() } else { newTab() }
        case "f": openFind()
        case "g": if !canvas.find(reverse:mods.contains(.shift)) { NSSound.beep() }
        case "c" where mods.contains(.shift):
            copyAddress()
        case "w": closeTab()
        case "r": reloadPage()
        case "[": back()
        case "]": forward()
        case "+","=","-","0":
            tab.y = scroll.contentView.bounds.origin.y
            tab.zoom = c == "0" ? 1 : min(2.5,max(0.65,tab.zoom + (c == "-" ? -0.15 : 0.15))); display()
        default: return false
        }
        return true
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ notification: Notification) { tabs.forEach { $0.stop() } }
}
