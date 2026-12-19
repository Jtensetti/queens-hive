import AppKit
#if QH_SMOKE
import AVFoundation
#endif

private func symbolButton(_ symbol: String, _ label: String, _ target: AnyObject, _ action: Selector) -> NSButton {
    let b = NSButton(image: NSImage(systemSymbolName: symbol, accessibilityDescription: label) ?? NSImage(),
                     target: target, action: action)
    b.bezelStyle = .accessoryBarAction
    b.isBordered = false
    b.toolTip = label
    b.setAccessibilityLabel(label)
    return b
}

// Only materialize the bounded matches returned by Bee. Scroll the list, never the page.
private final class PaletteRows: NSView {
    override var isFlipped: Bool { true }
}

private final class PaletteRow: NSButton {
    static let height: CGFloat = 36
    let label = NSTextField(labelWithString:"")
    let detail = NSTextField(labelWithString:"")

    override func hitTest(_ point: NSPoint) -> NSView? {
        super.hitTest(point) == nil ? nil : self
    }

    func configure(_ choice: Choice) {
        title = ""; isBordered = false
        wantsLayer = true; layer?.cornerRadius = 9
        label.stringValue = choice.label; detail.stringValue = choice.detail
        detail.font = .systemFont(ofSize:12, weight:.medium)
        detail.alignment = .right
        for field in [label,detail] {
            field.maximumNumberOfLines = 1
            field.lineBreakMode = .byTruncatingMiddle
            field.setAccessibilityElement(false)
            addSubview(field)
        }
        setAccessibilityLabel(choice.label + ", " + choice.detail)
        toolTip = choice.label + "  " + choice.detail
    }

    override func layout() {
        super.layout()
        // The text field's intrinsic width already reflects truncation after
        // a layout pass. Reserve the trailing column even for short glyphs.
        let w = floor(bounds.width * 0.46)
        detail.frame = NSRect(x:bounds.width-w-16,y:9,width:w,height:18)
        label.frame = NSRect(x:14,y:8,width:max(0,detail.frame.minX-26),height:20)
    }

    func mark(_ active: Bool, tint: NSColor) {
        setAccessibilitySelected(active)
        layer?.backgroundColor = (active ? tint.withAlphaComponent(0.38) : NSColor.clear).cgColor
        label.font = .systemFont(ofSize:14,weight:active ? .semibold : .regular)
        label.textColor = ink
        detail.textColor = active ? ink : .secondaryLabelColor
    }
}

private extension Page {
    func allowsMedia(_ target: MediaTarget) -> Bool {
        guard let site = Workspaces.site(address), site.hasPrefix("https://") else { return false }
        if Workspaces.site(target.url) == site { return true }
        return provisional != true && javascript == "active" && interactive && httpStatus == 200 &&
            refusal == nil && mediaSource?.matches(target,site:site) == true
    }
}

final class Browser: NSObject, NSApplicationDelegate, NSWindowDelegate, NSTextFieldDelegate {
    private struct ScriptMediaBinding {
        let tab: Tab
        let sequence, id: Int
        let address, operation: String
        let target: MediaTarget
    }

    private struct DeferredHistory {
        let tab: Tab
        let sequence: Int
        var request: Int
        let delta: Int
    }

    private var window: NSWindow!
    private let movie = VideoPlayerController()
    private let mediaDownload = MediaDownload()
    private var mediaTarget: MediaTarget?
    private var scriptMedia: ScriptMediaBinding?
    private var scriptPlayback: (binding: ScriptMediaBinding, address: String)?
    private var deferredMediaAck: (binding: ScriptMediaBinding, ok: Bool, active: Bool,
                                   paused: Bool, currentTime: Double)?
    private var deferredMediaState: (binding: ScriptMediaBinding,
                                     reason: VideoPlayerController.MediaStateReason,
                                     active: Bool, paused: Bool, currentTime: Double)?
    private var deferredHistory: DeferredHistory?
    private lazy var startPage: Page? = {
        guard let url = Bundle.main.url(forResource:"Start", withExtension:"json"),
              let data = try? Data(contentsOf:url),
              let page = try? JSONDecoder().decode(Page.self, from:data),
              page.address == "hive:home", !page.interactive, page.cookies.isEmpty else { return nil }
        return page
    }()
    private var shelfWidth: NSLayoutConstraint!
    private var viewportLeft: NSLayoutConstraint!
    private let handle = EdgeMark()
    private let rail = NSStackView()
    private let shelf = NSVisualEffectView()
    private let toolbar = NSVisualEffectView()
    private let spaces = Workspaces()
    private var cookies: [String:SiteCookie] = [:]
    private var switching = false
    private var authSerial = 0
    private var shelfHot = false
    private var toolbarHot = false
    private let scroll = NSScrollView()
    private let canvas = Canvas()
    private var previewY: CGFloat?
    private var filterFocus: (request: Int, node: Int)?
    private let origin = NSTextField(labelWithString: "")
    private let status = NSTextField(labelWithString: "")
    private lazy var connectionChoice = NSButton(title:"Välj anslutning för fliken…",target:self,action:#selector(chooseConnection))
    private lazy var changeSearch = NSButton(title:"Välj en annan sökmotor…",target:self,action:#selector(editSearch))
    private lazy var switchSearch = NSButton(title:"Byt sökmotor…",target:self,action:#selector(editSearch))
    private let errorLabel = NSTextField(wrappingLabelWithString: "")
    private let emptyPanel = NSStackView()
    private let emptyHeading = NSTextField(labelWithString:"")
    private let emptyDetail = NSTextField(wrappingLabelWithString: "")
    private lazy var emptyBack = NSButton(title:"Gå tillbaka",target:self,action:#selector(back))
    private let sitePanel = NSStackView()
    private let siteCaption = NSTextField(labelWithString:"")
    private let siteField = NSTextField()
    private weak var searchTab: Tab?
    private var siteSearch: SiteSearch?
    private let pageNotice = NSTextField(labelWithString: "")
    private let palette = NSTextField()
    private let providerPicker = NSPopUpButton(frame:.zero,pullsDown:false)
    private let providerMenu = NSMenu(title:"Välj sökmotor")
    private var paletteEnd: NSLayoutConstraint!
    private let addressBox = NSVisualEffectView()
    private lazy var go = symbolButton("arrow.right.circle.fill","Öppna",self,#selector(submit))
    private var outsideMonitor: Any?
    private let suggestions = NSScrollView()
    private let matches = PaletteRows()
    private var suggestionHeight: NSLayoutConstraint!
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
    private var lastViewport = NSSize.zero

    func applicationDidFinishLaunching(_ note: Notification) {
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1040, height: 720),
                          styleMask: [.titled, .closable, .resizable, .miniaturizable], backing: .buffered, defer: false)
        window.title = "Queen’s Hive"
        window.minSize = NSSize(width: 520, height: 360)
        window.delegate = self
        window.appearance = NSAppearance(named: .aqua)
        window.collectionBehavior.insert(.fullScreenPrimary)
        window.setFrameAutosaveName("QueensHiveWide")
        NSWorkspace.shared.notificationCenter.addObserver(self,selector:#selector(lockOnSystemEvent(_:)),name:NSWorkspace.sessionDidResignActiveNotification,object:nil)
        DistributedNotificationCenter.default().addObserver(self,selector:#selector(lockOnSystemEvent(_:)),name:Notification.Name("com.apple.screenIsLocked"),object:nil)
        tab.mode = defaultPolicy
        configureMenu()
        configureWindow()
        monitor = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] event in
            self?.key(event) == true ? nil : event
        }
        outsideMonitor = NSEvent.addLocalMonitorForEvents(matching:[.leftMouseDown,.rightMouseDown]) { [weak self] event in
            guard let self, event.window === self.window, !self.palette.isHidden else { return event }
            for view in [self.addressBox,self.suggestions] as [NSView] where !view.isHidden {
                if view.bounds.contains(view.convert(event.locationInWindow,from:nil)) { return event }
            }
            self.dismiss()
            return event
        }
        if let frame = window.screen?.visibleFrame, window.frame.width < frame.width * 0.6 {
            window.setFrame(frame.insetBy(dx:frame.width*0.04,dy:frame.height*0.04), display:false)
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
        for (s,k,a) in [("Öppna webbsida…","k",#selector(openPalette)),("Ny flik","t",#selector(newTab)),
                        ("Stäng flik","w",#selector(closeTab)),("Bakåt","[",#selector(back)),
                        ("Framåt","]",#selector(forward)),("Ladda om sidan","r",#selector(reloadPage))] {
            nav.addItem(withTitle: s, action: a, keyEquivalent: k).target = self
        }
        nav.addItem(withTitle:"Visa öppna flikar", action:#selector(showTabs), keyEquivalent:"").target = self
        nav.addItem(withTitle:"Visa kortkommandon", action:#selector(showKeys), keyEquivalent:"").target = self
        nav.addItem(withTitle:"Testa Crownboard", action:#selector(showEngine), keyEquivalent:"").target = self
        let restore = nav.addItem(withTitle: "Öppna stängd flik", action: #selector(reopenTab), keyEquivalent: "t")
        restore.target = self; restore.keyEquivalentModifierMask = [.command, .shift]
        nav.addItem(withTitle: "Sök på sidan…", action: #selector(openFind), keyEquivalent: "f").target = self
        let search = nav.addItem(withTitle:providerMenu.title, action:nil, keyEquivalent:"")
        search.submenu = providerMenu
        for provider in SearchProvider.allCases {
            let item = providerMenu.addItem(withTitle:provider.rawValue, action:#selector(selectProvider(_:)), keyEquivalent:"")
            item.target = self
        }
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
        let desk = NSMenu(title:"Arbetsyta")
        let deskItem = NSMenuItem(title:desk.title,action:nil,keyEquivalent:"")
        deskItem.submenu = desk; bar.addItem(deskItem)
        for (name,key,selector) in [
            ("Byt eller skapa profil…","p",#selector(profilesPanel)), ("Lås profilen","",#selector(lockProfile)),
            ("Lösenordsvalv…","v",#selector(vaultPanel)), ("Spara inloggning…","",#selector(saveLogin)),
            ("Skript och sidstil…","j",#selector(studio)), ("Ändra utseende…","",#selector(appearancePanel)),
            ("Fäst eller dölj flikfältet","s",#selector(toggleShelf))] {
            let item = desk.addItem(withTitle:name,action:selector,keyEquivalent:key)
            item.target = self; item.keyEquivalentModifierMask = [.command,.option]
        }
        NSApp.mainMenu = bar
    }

    func window(_ window: NSWindow, willUseFullScreenContentSize proposedSize: NSSize) -> NSSize {
        guard let screen = window.screen else { return proposedSize }
        return NSSize(width:screen.frame.width,height:proposedSize.height)
    }

    func windowWillEnterFullScreen(_ notification: Notification) { scroll.hasVerticalScroller = false }
    func windowDidEnterFullScreen(_ notification: Notification) {
        shelfHot = false
        toolbarHot = false
        updateViewport()
    }
    func windowDidExitFullScreen(_ notification: Notification) { updateViewport() }
    func windowDidChangeScreen(_ notification: Notification) { updateViewport() }

    private func updateViewport() {
        guard viewportLeft != nil else { return }
        refreshChrome()
        scroll.hasVerticalScroller = !window.styleMask.contains(.fullScreen) && NSScroller.preferredScrollerStyle == .overlay
        window.contentView?.layoutSubtreeIfNeeded()
        canvas.reflow()
        scheduleLayout()
    }

    private func configureWindow() {
        let root = ChromeRoot()
        window.contentView = root
        window.titlebarAppearsTransparent = true
        window.titleVisibility = .visible
        window.acceptsMouseMovedEvents = true
        let strip = shelf
        shelf.identifier = NSUserInterfaceItemIdentifier("QueenHiveTabShelf")
        for glass in [shelf,toolbar] {
            glass.material = .popover; glass.state = .active; glass.blendingMode = .withinWindow
            glass.appearance = NSAppearance(named:.aqua)
            glass.wantsLayer = true; glass.layer?.cornerRadius = 12
            glass.layer?.masksToBounds = true
        }
        root.move = { [weak self,weak root] point in
            guard let self, let root else { return }
            guard let point, root.bounds.contains(point) else { self.hideTransientControls(); return }
            // Leave the corners free. The floating shelf starts 8 points from each end.
            self.shelfHot = point.y >= 8 && point.y <= root.bounds.height - 8 &&
                point.x <= (self.shelf.isHidden ? 12 : self.shelfWidth.constant + 20)
            self.toolbarHot = root.bounds.height - point.y <= (self.toolbar.isHidden ? 8 : 62)
            self.refreshChrome()
        }
        let railScroll = NSScrollView()
        railScroll.drawsBackground = false; railScroll.hasVerticalScroller = true
        railScroll.scrollerStyle = .overlay; railScroll.autohidesScrollers = true
        rail.orientation = .vertical; rail.spacing = 4; rail.alignment = .centerX
        railScroll.documentView = rail
        rail.translatesAutoresizingMaskIntoConstraints = false
        let plus = symbolButton("plus", "Ny flik (⌘T)", self, #selector(newTab))
        plus.contentTintColor = .labelColor
        let profile = symbolButton("person.crop.circle", "Profiler", self, #selector(profilesPanel))
        let settings = symbolButton("slider.horizontal.3", "Ändra utseende", self, #selector(appearancePanel))
        handle.wantsLayer = true
        handle.layer?.cornerRadius = 2
        shelfWidth = strip.widthAnchor.constraint(equalToConstant: 54)
        viewportLeft = scroll.leadingAnchor.constraint(equalTo:root.leadingAnchor)
        let header = NSStackView()
        header.spacing = 9; header.orientation = .horizontal
        backButton = symbolButton("chevron.backward", "Bakåt (⌘[)", self, #selector(back))
        forwardButton = symbolButton("chevron.forward", "Framåt (⌘])", self, #selector(forward))
        let open = symbolButton("magnifyingglass","Sök eller skriv en webbadress",self,#selector(openPalette))
        open.toolTip = "Skriv en webbadress (⌘L)"
        let list = symbolButton("square.on.square","Visa flikar",self,#selector(showTabs))
        let reload = symbolButton("arrow.clockwise","Ladda om sidan (⌘R)",self,#selector(reloadPage))
        origin.setContentCompressionResistancePriority(.init(240),for:.horizontal)
        status.setContentCompressionResistancePriority(.init(200),for:.horizontal)
        origin.font = .systemFont(ofSize: 13, weight: .semibold); origin.lineBreakMode = .byTruncatingMiddle
        origin.maximumNumberOfLines = 1
        status.font = .systemFont(ofSize: 11, weight: .regular); status.textColor = .secondaryLabelColor
        status.lineBreakMode = .byTruncatingTail
        let spring = NSView()
        switchSearch.identifier = NSUserInterfaceItemIdentifier("QueenHiveSwitchSearch")
        switchSearch.controlSize = .small
        switchSearch.isHidden = true
        switchSearch.toolTip = "Behåll frågan och välj sökmotor. Tryck på retur för att söka."
        for v in [backButton!,forwardButton!,reload,origin,spring,switchSearch,list,open] { header.addArrangedSubview(v) }
        spring.setContentHuggingPriority(.init(1), for: .horizontal)
        scroll.scrollerStyle = .overlay; scroll.autohidesScrollers = true; scroll.documentView = canvas
        scroll.hasVerticalScroller = NSScroller.preferredScrollerStyle == .overlay
        canvas.playVideo = { [weak self] node,url in
            self?.openControl(MediaTarget(node:node,url:url,audioOnly:false))
        }
        canvas.playAudio = { [weak self] node,url in
            self?.openControl(MediaTarget(node:node,url:url,audioOnly:true))
        }
        canvas.videoLayoutChanged = { [weak self] in
            guard let self, let target = self.mediaTarget else { return }
            guard let box = self.canvas.mediaFrame(target) else { self.stopVideo(); return }
            self.movie.updateInlineFrame(box)
        }
        canvas.follow = { [weak self] url in
            guard let self else { return }
            if self.tab.address == "hive:home" {
                switch url {
                case "hive:tabs": self.showTabs(); return
                case "hive:new": self.newTab(); return
                case "hive:open": self.openPalette(); return
                case "hive:profiles": self.profilesPanel(); return
                case "hive:style": self.appearancePanel(); return
                default: break
                }
            }
            self.visit(url, fromPage:true)
        }
        canvas.edited = { [weak self] node, value in
            guard let self else { return }
            if self.tab.pendingClick != nil {
                self.tab.pendingClick = nil
                self.showPageNotice("Åtgärden avbröts när texten ändrades.", in:self.tab)
            }
            self.tab.edits[node] = value
        }
        canvas.clickNode = { [weak self] node, pointer in self?.click(node, pointer: pointer) }
        canvas.submitField = { [weak self] field in
            guard let self, let page = self.tab.page, let control = page.controls[String(field)] else { return }
            if control.form >= 0 && control.implicitSearch != true {
                if let id = page.submitTargets?[String(control.form)] { self.click(id) }
                return
            }
            // Return confirms just the search text. A buttonless form
            // needs no script, and never receives drafts from other fields.
            let tab = self.tab
            guard control.kind == "search", control.implicitSearch == true || page.javascript == "active",
                  let value = tab.edits[field], tab.input != nil else { return }
            guard page.provisional != true, !tab.waiting else {
                self.showPageNotice("Sidan laddas. Försök igen om en stund.", in:tab)
                return
            }
            if self.send(["op":"commitSearch","node":field,"value":String(value.unicodeScalars.prefix(4096)),
                          "cookies":self.cookieSeed(Workspaces.site(tab.address) ?? "")], to:tab) {
                tab.edits.removeValue(forKey:field)
            }
        }
        toolbar.addSubview(header); header.translatesAutoresizingMaskIntoConstraints = false
        for v in [scroll,handle,errorLabel,connectionChoice,emptyPanel,pageNotice,changeSearch,strip,toolbar,addressBox,suggestions] as [NSView] {
            v.translatesAutoresizingMaskIntoConstraints = false; root.addSubview(v)
        }
        for v in [railScroll,plus,profile,settings] as [NSView] { v.translatesAutoresizingMaskIntoConstraints = false; strip.addSubview(v) }
        connectionChoice.isHidden = true
        connectionChoice.controlSize = .large
        changeSearch.isHidden = true
        changeSearch.identifier = NSUserInterfaceItemIdentifier("QueenHiveChangeSearch")
        changeSearch.controlSize = .large
        changeSearch.toolTip = "Välj sökmotor och tryck på returtangenten för att söka igen."
        errorLabel.textColor = .labelColor; errorLabel.font = .systemFont(ofSize: 16)
        errorLabel.drawsBackground = true; errorLabel.backgroundColor = .windowBackgroundColor
        errorLabel.isSelectable = true; errorLabel.isHidden = true
        emptyHeading.font = .systemFont(ofSize:20,weight:.semibold)
        emptyDetail.font = .systemFont(ofSize:14)
        emptyDetail.alignment = .center
        emptyDetail.setContentCompressionResistancePriority(.defaultLow,for:.horizontal)
        emptyDetail.isSelectable = true
        let edit = NSButton(title:"Ändra adress",target:self,action:#selector(openPalette))
        edit.toolTip = "Sök eller skriv en webbadress (⌘L)"
        emptyBack.toolTip = "Gå tillbaka till föregående sida (⌘[)"
        edit.controlSize = .large; emptyBack.controlSize = .large
        emptyPanel.identifier = NSUserInterfaceItemIdentifier("QueenHiveEmptyPage")
        emptyPanel.orientation = .vertical; emptyPanel.alignment = .centerX
        emptyPanel.spacing = 12
        emptyPanel.edgeInsets = NSEdgeInsets(top:20,left:16,bottom:20,right:16)
        emptyPanel.wantsLayer = true; emptyPanel.layer?.cornerRadius = 16
        emptyPanel.layer?.backgroundColor = NSColor.windowBackgroundColor.cgColor
        emptyPanel.addArrangedSubview(emptyHeading)
        emptyPanel.addArrangedSubview(emptyDetail)
        siteCaption.font = .systemFont(ofSize:13,weight:.medium)
        siteCaption.lineBreakMode = .byTruncatingMiddle
        siteCaption.alignment = .center
        siteCaption.setContentCompressionResistancePriority(.defaultLow,for:.horizontal)
        siteField.identifier = NSUserInterfaceItemIdentifier("QueenHiveSiteSearch")
        siteField.controlSize = .large
        siteField.bezelStyle = .roundedBezel
        siteField.placeholderString = "Sökord"
        siteField.cell?.sendsActionOnEndEditing = false
        siteField.target = self
        siteField.action = #selector(submitSiteSearch)
        siteField.setContentCompressionResistancePriority(.defaultLow,for:.horizontal)
        let search = NSButton(title:"Sök",target:self,action:#selector(submitSiteSearch))
        search.controlSize = .large
        search.setContentHuggingPriority(.required,for:.horizontal)
        let row = NSStackView(views:[siteField,search])
        sitePanel.orientation = .vertical
        sitePanel.alignment = .centerX
        sitePanel.spacing = 6
        sitePanel.addArrangedSubview(siteCaption)
        sitePanel.addArrangedSubview(row)
        sitePanel.isHidden = true
        let searchWidth = row.widthAnchor.constraint(equalToConstant:300)
        searchWidth.priority = .defaultHigh
        searchWidth.isActive = true
        siteCaption.widthAnchor.constraint(equalTo:row.widthAnchor).isActive = true
        emptyPanel.addArrangedSubview(sitePanel)
        emptyPanel.addArrangedSubview(NSStackView(views:[emptyBack,edit]))
        let panelWidth = emptyPanel.widthAnchor.constraint(equalToConstant:416)
        panelWidth.priority = .defaultHigh
        pageNotice.isBezeled = true; pageNotice.bezelStyle = .roundedBezel
        pageNotice.drawsBackground = true; pageNotice.backgroundColor = .controlBackgroundColor
        pageNotice.alignment = .center; pageNotice.lineBreakMode = .byTruncatingTail
        pageNotice.isHidden = true
        palette.identifier = NSUserInterfaceItemIdentifier("QueenHiveCommandPalette")
        palette.placeholderString = "Öppna webbadress…"
        addressBox.material = .popover; addressBox.state = .active
        addressBox.blendingMode = .withinWindow; addressBox.wantsLayer = true
        addressBox.layer?.backgroundColor = NSColor.windowBackgroundColor.withAlphaComponent(0.98).cgColor
        addressBox.layer?.cornerRadius = 18; addressBox.layer?.masksToBounds = true
        addressBox.layer?.borderWidth = 1; addressBox.layer?.borderColor = NSColor.separatorColor.cgColor
        addressBox.isHidden = true
        for v in [palette,providerPicker,go] as [NSView] { v.translatesAutoresizingMaskIntoConstraints = false; addressBox.addSubview(v) }
        providerPicker.addItems(withTitles:SearchProvider.allCases.map(\.rawValue))
        providerPicker.controlSize = .small
        providerPicker.toolTip = "Välj sökmotor för den här profilen"
        providerPicker.setAccessibilityLabel("Välj sökmotor")
        providerPicker.target = self
        providerPicker.action = #selector(selectProvider(_:))
        paletteEnd = palette.trailingAnchor.constraint(equalTo:go.leadingAnchor,constant:-120)
        go.contentTintColor = .controlAccentColor
        go.image = go.image?.withSymbolConfiguration(.init(pointSize:22,weight:.medium))
        palette.isBordered = false; palette.drawsBackground = false; palette.focusRingType = .none
        palette.font = .systemFont(ofSize: 17); palette.lineBreakMode = .byTruncatingMiddle
        palette.cell?.usesSingleLineMode = true
        palette.cell?.isScrollable = true
        palette.target = self; palette.action = #selector(submit); palette.delegate = self
        palette.isHidden = true
        suggestions.identifier = NSUserInterfaceItemIdentifier("QueenHiveSuggestions")
        suggestions.documentView = matches
        suggestions.hasVerticalScroller = true; suggestions.scrollerStyle = .overlay
        suggestions.autohidesScrollers = true; suggestions.backgroundColor = .windowBackgroundColor
        suggestions.wantsLayer = true; suggestions.layer?.cornerRadius = 12
        suggestions.layer?.masksToBounds = true; suggestions.layer?.borderWidth = 1
        suggestions.layer?.borderColor = NSColor.separatorColor.cgColor
        suggestions.isHidden = true
        suggestionHeight = suggestions.heightAnchor.constraint(equalToConstant:0)
        suggestionHeight.isActive = true
        NSLayoutConstraint.activate([
            strip.leadingAnchor.constraint(equalTo:root.leadingAnchor,constant:8), strip.topAnchor.constraint(equalTo:root.topAnchor,constant:8),
            strip.bottomAnchor.constraint(equalTo:root.bottomAnchor,constant:-8), shelfWidth,
            handle.leadingAnchor.constraint(equalTo:root.leadingAnchor,constant:3),
            handle.centerYAnchor.constraint(equalTo:root.centerYAnchor),
            handle.widthAnchor.constraint(equalToConstant:4), handle.heightAnchor.constraint(equalToConstant:46),
            profile.centerXAnchor.constraint(equalTo:strip.centerXAnchor),
            profile.bottomAnchor.constraint(equalTo:settings.topAnchor,constant:-4),
            settings.centerXAnchor.constraint(equalTo:strip.centerXAnchor),
            settings.bottomAnchor.constraint(equalTo:strip.bottomAnchor,constant:-10),
            profile.heightAnchor.constraint(equalToConstant:32), settings.heightAnchor.constraint(equalToConstant:32),
            plus.centerXAnchor.constraint(equalTo:strip.centerXAnchor), plus.topAnchor.constraint(equalTo:strip.topAnchor,constant:12),
            plus.widthAnchor.constraint(equalToConstant:40), plus.heightAnchor.constraint(equalToConstant:32),
            railScroll.topAnchor.constraint(equalTo:plus.bottomAnchor,constant:14), railScroll.leadingAnchor.constraint(equalTo:strip.leadingAnchor),
            railScroll.trailingAnchor.constraint(equalTo:strip.trailingAnchor), railScroll.bottomAnchor.constraint(equalTo:profile.topAnchor,constant:-8),
            rail.widthAnchor.constraint(equalTo:railScroll.contentView.widthAnchor),
            rail.topAnchor.constraint(equalTo:railScroll.contentView.topAnchor), rail.leadingAnchor.constraint(equalTo:railScroll.contentView.leadingAnchor),
            toolbar.centerXAnchor.constraint(equalTo:scroll.centerXAnchor),
            toolbar.widthAnchor.constraint(lessThanOrEqualTo:scroll.widthAnchor,constant:-16),
            toolbar.widthAnchor.constraint(lessThanOrEqualToConstant:440),
            toolbar.topAnchor.constraint(equalTo:root.topAnchor,constant:8), toolbar.heightAnchor.constraint(equalToConstant:35),
            header.leadingAnchor.constraint(equalTo:toolbar.leadingAnchor,constant:12),
            header.trailingAnchor.constraint(equalTo:toolbar.trailingAnchor,constant:-12),
            header.centerYAnchor.constraint(equalTo:toolbar.centerYAnchor),
            scroll.topAnchor.constraint(equalTo:root.topAnchor), viewportLeft,
            scroll.trailingAnchor.constraint(equalTo:root.trailingAnchor), scroll.bottomAnchor.constraint(equalTo:root.bottomAnchor),
            errorLabel.leadingAnchor.constraint(equalTo:scroll.leadingAnchor,constant:32), errorLabel.trailingAnchor.constraint(equalTo:scroll.trailingAnchor,constant:-32),
            errorLabel.topAnchor.constraint(equalTo:scroll.topAnchor,constant:68),
            emptyPanel.centerXAnchor.constraint(equalTo:scroll.centerXAnchor),
            emptyPanel.centerYAnchor.constraint(equalTo:scroll.centerYAnchor),
            panelWidth, emptyPanel.widthAnchor.constraint(lessThanOrEqualTo:scroll.widthAnchor,constant:-24),
            emptyDetail.widthAnchor.constraint(equalTo:emptyPanel.widthAnchor,constant:-32),
            connectionChoice.leadingAnchor.constraint(equalTo:errorLabel.leadingAnchor),
            connectionChoice.topAnchor.constraint(equalTo:errorLabel.bottomAnchor,constant:18),
            changeSearch.centerXAnchor.constraint(equalTo:scroll.centerXAnchor),
            changeSearch.bottomAnchor.constraint(equalTo:pageNotice.topAnchor,constant:-8),
            pageNotice.centerXAnchor.constraint(equalTo:root.centerXAnchor),
            pageNotice.widthAnchor.constraint(lessThanOrEqualTo:root.widthAnchor,constant:-40),
            pageNotice.bottomAnchor.constraint(equalTo:root.bottomAnchor,constant:-16),
            addressBox.centerXAnchor.constraint(equalTo:scroll.centerXAnchor),
            addressBox.centerYAnchor.constraint(equalTo:scroll.centerYAnchor),
            addressBox.widthAnchor.constraint(lessThanOrEqualToConstant:528),
            addressBox.widthAnchor.constraint(lessThanOrEqualTo:scroll.widthAnchor,constant:-40),
            addressBox.heightAnchor.constraint(equalToConstant:54),
            palette.leadingAnchor.constraint(equalTo:addressBox.leadingAnchor,constant:20),
            palette.centerYAnchor.constraint(equalTo:addressBox.centerYAnchor),
            paletteEnd,
            providerPicker.trailingAnchor.constraint(equalTo:go.leadingAnchor,constant:-6),
            providerPicker.centerYAnchor.constraint(equalTo:addressBox.centerYAnchor),
            providerPicker.widthAnchor.constraint(equalToConstant:106),
            go.centerYAnchor.constraint(equalTo:addressBox.centerYAnchor),
            go.trailingAnchor.constraint(equalTo:addressBox.trailingAnchor,constant:-10),
            go.widthAnchor.constraint(equalToConstant:34),go.heightAnchor.constraint(equalToConstant:34),
            suggestions.topAnchor.constraint(equalTo:addressBox.bottomAnchor,constant:5),
            suggestions.leadingAnchor.constraint(equalTo:addressBox.leadingAnchor),
            suggestions.trailingAnchor.constraint(equalTo:addressBox.trailingAnchor)
        ])
        // A preferred equality to the viewport would cap the window at 528 + 40 points.
        let stretch = addressBox.widthAnchor.constraint(equalToConstant:528)
        stretch.priority = .defaultHigh; stretch.isActive = true
        refreshChrome()
        scroll.contentView.postsFrameChangedNotifications = true
        NotificationCenter.default.addObserver(self, selector: #selector(resized), name: NSView.frameDidChangeNotification, object: scroll.contentView)
    }

    @objc private func resized() {
        guard lastViewport != scroll.contentSize || tab.address == "hive:home" else { return }
        lastViewport = scroll.contentSize
        if !suggestions.isHidden { layoutChoices() }
        canvas.reflow()
        scheduleLayout()
    }

    private var resizeWork: DispatchWorkItem?
    private func viewport(_ t: Tab) -> Int {
        max(240,min(8192,Int(scroll.contentSize.width / t.zoom)))
    }
    private func viewportHeight(_ t: Tab) -> Int {
        max(1,min(8192,Int(scroll.contentSize.height / t.zoom)))
    }
    private func viewportMatches(_ t: Tab) -> Bool {
        t.layoutWidth == viewport(t) && t.layoutHeight == viewportHeight(t)
    }

    #if QH_SMOKE
    // A scroll request is consumed once. A later resize can replace the
    // frame, so observe it at delivery rather than retaining it in Page.
    var isGuest: Bool { spaces.id == "guest" }
    func completedMovie(for item: AVPlayerItem) -> URL? { movie.completedFile(for:item) }
    var observeScroll: ((Double)->Void)?
    var interceptSiteSearch: ((String)->Void)?
    var offlineSitePages: [Page]?

    func displayAndFlushLayout() {
        display()
        resizeWork?.perform()
    }

    func pauseAcrossHistory(_ target: MediaTarget, update: Page, paused: Page) {
        precondition(scriptPlayback == nil && deferredMediaState == nil && !tab.waiting)
        let binding = ScriptMediaBinding(tab:tab,sequence:tab.sequence,id:1,address:tab.address,operation:"play",target:target)
        scriptPlayback = (binding,binding.address)
        tab.waiting = true
        reportMediaState(binding,in:tab,reason:.pause,active:true,paused:true,currentTime:3)
        precondition(deferredMediaState != nil)
        received(update,error:nil,in:tab)
        precondition(tab.waiting && deferredMediaState == nil && tab.historyStep(-1) == nil)
        received(paused,error:nil,in:tab)
        precondition(acceptsMediaState(binding,in:tab,active:true))
    }

    func closeDuringNavigation(_ replacement: Page) {
        guard let binding = scriptPlayback?.binding else { preconditionFailure("Missing active playback") }
        tab.waiting = true
        reportMediaState(binding,in:tab,reason:.close,active:false,paused:true,currentTime:3)
        precondition(deferredMediaState != nil)
        received(replacement,error:nil,in:tab)
        precondition(!tab.waiting && scriptPlayback == nil && deferredMediaState == nil)
    }

    func closeReplacedPlayback(_ target: MediaTarget) {
        precondition(scriptPlayback == nil && deferredMediaState == nil && !tab.waiting)
        func binding(_ id: Int) -> ScriptMediaBinding {
            ScriptMediaBinding(tab:tab,sequence:tab.sequence,id:id,address:tab.address,operation:"play",target:target)
        }
        let stale = binding(1), current = binding(2)
        scriptPlayback = (stale,stale.address)
        tab.waiting = true
        reportMediaState(stale,in:tab,reason:.close,active:false,paused:true,currentTime:12)
        tab.waiting = false
        precondition(deferredMediaState != nil)
        scriptPlayback = (current,current.address)
        precondition(!settleMediaState(in:tab,action:nil) && deferredMediaState == nil)
        reportMediaState(stale,in:tab,reason:.close,active:false,paused:true,currentTime:12)
        reportMediaState(current,in:tab,reason:.end,active:true,paused:true,currentTime:25)
        precondition(!tab.waiting && scriptPlayback != nil)
        reportMediaState(current,in:tab,reason:.close,active:false,paused:true,currentTime:25)
        precondition(scriptPlayback == nil)
    }

    func withPendingAudioRequest(_ check: () -> Void) {
        precondition(scriptMedia == nil)
        scriptMedia = ScriptMediaBinding(tab:tab,sequence:tab.sequence,id:1,address:tab.address,operation:"play",
                                         target:MediaTarget(node:5,url:tab.address+"tone.m4a",audioOnly:true))
        defer { scriptMedia = nil }
        check()
    }

    // Exercise the real controls with an offline response in a disposable tab.
    func withTestPage(_ page: Page, requested: String? = nil, check: (Tab) -> Void) {
        let old = selected
        let sample = freshTab()
        sample.visit(requested ?? page.address)
        tabs.append(sample)
        selected = tabs.count - 1
        received(page,error:nil,in:sample)
        defer {
            dismiss()
            sample.stop()
            tabs.removeLast()
            selected = old
            display()
        }
        check(sample)
    }

    // A resize can still be queued after the final image frame.
    var settledPage: Page? {
        guard let page = tab.page, !tab.loading, !tab.waiting, page.provisional != true,
              page.address == tab.address,
              page.responsive != true || viewportMatches(tab) else { return nil }
        return page
    }
    #endif

    private func scheduleLayout() {
        resizeWork?.cancel()
        let t = tab
        guard t.page?.responsive == true, !t.waiting, !viewportMatches(t) else { return }
        let generation = t.sequence
        let work = DispatchWorkItem { [weak self, weak t] in
            guard let self, let t, t === self.tab, generation == t.sequence, !t.waiting,
                  !self.viewportMatches(t) else { return }
            let width = self.viewport(t), height = self.viewportHeight(t)
            // A pending media request can block resize. Its reply schedules layout again.
            guard self.send(["op":"resize","width":width,"height":height],to:t) else { return }
            t.layoutWidth = width
            t.layoutHeight = height
        }
        resizeWork = work
        DispatchQueue.main.asyncAfter(deadline:.now()+0.18,execute:work)
    }

    private func refreshRail() {
        let compact = spaces.active.compactTabs != false
        shelfWidth.constant = compact ? 46 : 186
        refreshChrome()
        for v in rail.arrangedSubviews { rail.removeArrangedSubview(v); v.removeFromSuperview() }
        for (i,t) in tabs.enumerated() {
            let local = t.address.hasPrefix("hive:")
            let base = URL(string:t.address)?.host ?? ""
            let letter = String(base.replacingOccurrences(of:"www.",with:"",options:.anchored).prefix(1)).uppercased()
            let b = NSButton(title: local ? "⬢" : (letter.isEmpty ? "◇" : letter), target: self, action: #selector(choose(_:)))
            if !compact {
                b.title = "  " + b.title + "    " + String(t.title.prefix(80))
                b.alignment = .left
                b.cell?.lineBreakMode = .byTruncatingTail
            }
            b.tag = i; b.toolTip = t.title + "\n" + t.address
            b.setAccessibilityLabel("Flik \(i+1), \(t.title)")
            b.isBordered = false; b.wantsLayer = true
            b.layer?.cornerRadius = 11
            b.layer?.backgroundColor = (i == selected ? spaces.active.tint : NSColor.clear).cgColor
            b.attributedTitle = NSAttributedString(string:b.title,attributes:[.foregroundColor:i == selected ? ink : NSColor.secondaryLabelColor,
                                                                      .font:NSFont.systemFont(ofSize:compact ? 14 : 13,weight:.semibold)])
            rail.addArrangedSubview(b)
            b.widthAnchor.constraint(equalToConstant:shelfWidth.constant - 10).isActive = true; b.heightAnchor.constraint(equalToConstant:34).isActive = true
        }
        if rail.arrangedSubviews.indices.contains(selected) {
            let button = rail.arrangedSubviews[selected]
            rail.layoutSubtreeIfNeeded(); button.scrollToVisible(button.bounds)
        }
    }

    private func display(completing: Bool = false, restoringFilter: Int? = nil, restoreImages: Bool = false) {
        // Any tab change, fresh load or unrelated redraw invalidates the request.
        filterFocus = nil
        if !mediaDownload.pending { pageNotice.isHidden = true }
        refreshProvider()
        backButton.isEnabled = tab.historyStep(-1) != nil
        forwardButton.isEnabled = tab.historyStep(1) != nil
        let u = URL(string:tab.address)
        origin.stringValue = tab.address.hasPrefix("hive:") ? "Queen’s Hive" : ((u?.host ?? tab.address) + (u?.port.map { ":\($0)" } ?? ""))
        origin.toolTip = tab.address + "\n" + (tab.page?.security ?? tab.mode.name)
        status.stringValue = tab.loading ? "Laddar…" : (tab.page?.security ?? tab.mode.name)
        status.toolTip = status.stringValue
        if let page = tab.page {
            if page.javascript == "blocked-profile" { status.stringValue = "JS av · " + page.security; status.toolTip = status.stringValue }
            if page.javascript == "blocked-csp" { status.toolTip = status.stringValue + " · Sidans CSP begränsar skript" }
            if page.javascript == "stopped" { status.toolTip = status.stringValue + " · Sidskript stoppades" }
            if page.scriptErrors > 0 { status.toolTip = status.stringValue + " · Skriptfel: " + String(page.scriptErrors) }
            if let limit = page.scriptSizeNotice { status.toolTip = (status.toolTip ?? status.stringValue) + " · " + limit }
        }
        for item in policyMenu.items { item.state = (item.representedObject as? String) == tab.mode.rawValue ? .on : .off }
        window.title = (tab.address.hasPrefix("hive:") ? "Queen’s Hive" : origin.stringValue) + "   ·   " + spaces.active.name
        connectionChoice.isHidden = !tab.canChooseConnection
        errorLabel.toolTip = tab.errorDetail
        let emptyMessage = tab.page?.emptyNotice
        let blockedSearch = tab.page?.accessNotice != nil || tab.page?.verificationPrompt == true
        let needsRecovery = blockedSearch || emptyMessage != nil || tab.error != nil
        // Script restrictions do not establish that a search failed. Only offer
        // a neutral action in the transient toolbar, never overlay the results.
        let limitedScripts = tab.page.map { page in
            page.address == tab.address && page.httpStatus == 200 && page.provisional != true &&
                ["blocked-csp", "blocked-profile", "stopped"].contains(page.javascript)
        } ?? false
        let canEdit = !tab.loading && (needsRecovery || limitedScripts)
            && editableSearch(tab.requestAddress,provider:spaces.active.searchProvider) != nil
        changeSearch.isHidden = !canEdit || !needsRecovery
        switchSearch.isHidden = !canEdit || needsRecovery || !limitedScripts
        errorLabel.stringValue = tab.error ?? (blockedSearch ? emptyMessage : nil) ?? ""
        errorLabel.isHidden = tab.loading || errorLabel.stringValue.isEmpty
        let stopped = tab.siteSearchStopped
        emptyHeading.stringValue = stopped ? "Sökningen skickades" : "Sidan kunde inte visas"
        let prefix = stopped ? "Queen’s Hive kunde inte visa sökresultatet. " : ""
        let detail = tab.loading || tab.error != nil || blockedSearch ? "" : prefix + (emptyMessage ?? "")
        let changed = detail != emptyDetail.stringValue
        emptyDetail.stringValue = detail
        emptyBack.isEnabled = backButton.isEnabled
        let search = !stopped && !detail.isEmpty && tab.page?.address == tab.address ? tab.page?.siteSearch : nil
        if searchTab !== tab || search != siteSearch { clearSiteQuery() }
        searchTab = tab
        siteSearch = search
        sitePanel.isHidden = search == nil
        if let search {
            let label = "Queen’s Hive · Sök på " + search.domain
            siteCaption.stringValue = label
            siteCaption.toolTip = label
            siteField.setAccessibilityLabel(label)
        }
        refreshRail()
        if changed && !emptyPanel.isHidden { NSAccessibility.post(element:emptyDetail,notification:.valueChanged) }
        if tab.loading && !mediaDownload.pending {
            pageNotice.stringValue = tab.page?.provisional == true ? "Hämtar bilder…" : "Öppnar " + origin.stringValue + "…"
            pageNotice.toolTip = pageNotice.stringValue
            pageNotice.isHidden = false
        }
        canvas.show(tab.page?.runs ?? [], images:tab.page?.images ?? [:], frames:tab.page?.frames ?? [:], scale:tab.zoom, edits:tab.edits, controls:tab.page?.controls ?? [:], home:tab.address == "hive:home", tint:spaces.active.tint, provisional:tab.page?.provisional == true, completing:completing,
                    submitTargets:tab.page?.submitTargets ?? [:], restoringFilter:restoringFilter)
        // The new document can be taller than the previous one. Constrain
        // against its new size, then update the clip view and scroll bars together.
        let clip = scroll.contentView
        if restoreImages { tab.restoreImages(canvas.imageBoxes) }
        let target = NSRect(origin:NSPoint(x:0,y:tab.y),size:clip.bounds.size)
        clip.scroll(to:clip.constrainBoundsRect(target).origin)
        scroll.reflectScrolledClipView(clip)
        previewY = tab.page?.provisional == true ? clip.bounds.minY : nil
        scheduleLayout()
    }

    private func load(_ t: Tab, startScript: String? = nil, restoring: Bool = false) {
        if t === tab { stopVideo(); hideTransientControls() }
        guard t.beginLoad(restoring:restoring) else {
            if t === tab { display() } else { refreshRail() }
            return
        }
        if t.address == "hive:home", spaces.active.tools[t.address] == nil,
           startScript == nil, let page = startPage {
            t.loading = false
            t.page = page
            if t === tab { display() }
            return
        }
        let generation = t.sequence
        if t === tab { display() }
        #if QH_SMOKE
        if let pages = offlineSitePages {
            received(pages.first { $0.address == t.address },error:nil,in:t)
            return
        }
        #endif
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
            var stream = PageFrames()
            while true {
                let chunk = reader.availableData
                if chunk.isEmpty { break }
                guard let frames = stream.append(chunk) else {
                    DispatchQueue.main.async {
                        guard t.sequence == generation else { return }
                        self.failed("Document exceeds the size limit.", in:t)
                    }
                    break
                }
                for line in frames {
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
                if t.waiting || t.page != nil {
                    self.failed("Dokumentprocessen avslutades.", in: t)
                } else { t.stop() }
            }
        }
        let site = Workspaces.site(t.address) ?? ""
        let config = spaces.active.tools[site] ?? SiteTools()
        let seed = cookieSeed(site)
        t.layoutWidth = viewport(t)
        t.layoutHeight = viewportHeight(t)
        let blocked = spaces.active.blockJS == true
        var job: [String:Any] = ["address":t.address,"width":t.layoutWidth,"height":t.layoutHeight, "mode":t.mode.rawValue, "live":true, "progressive":true, "initiator":t.initiator,
              "blockJS":blocked, "cookies":seed, "custom":["site":site, "css":config.css, "js":startScript ?? config.js]]
        #if QH_SMOKE
        job["styleProbe"] = true
        #endif
        if let storage = t.storageSeed(for:site,blocked:blocked) { job["webStorage"] = storage }
        if let focus = t.imageFocus { job["imageFocus"] = focus }
        send(job, to:t)
    }

    private func cookieSeed(_ site: String) -> Any {
        let rows = cookies.values.filter { $0.site == site && ($0.expires == 0 || $0.expires > Date().timeIntervalSince1970) }
        let encoded = (try? JSONEncoder().encode(Array(rows))) ?? Data("[]".utf8)
        return (try? JSONSerialization.jsonObject(with:encoded)) ?? []
    }

    private func clearScriptMedia(in t: Tab) {
        if scriptMedia?.tab === t { scriptMedia = nil }
        if scriptPlayback?.binding.tab === t { scriptPlayback = nil }
        if deferredMediaAck?.binding.tab === t { deferredMediaAck = nil }
        if deferredMediaState?.binding.tab === t { deferredMediaState = nil }
        if deferredHistory?.tab === t { deferredHistory = nil }
    }

    private func failed(_ message: String, in t: Tab) {
        if t.page?.provisional == true { t.page = nil }
        let failedTarget = mediaTarget
        let failedMedia = scriptMedia?.tab === t || scriptPlayback?.binding.tab === t ||
            deferredMediaAck?.binding.tab === t || deferredMediaState?.binding.tab === t
        clearScriptMedia(in:t)
        t.stop()
        if failedMedia, let target = failedTarget {
            // A failed pipe must not keep native playback alive or retain a global
            // script binding. Close after the current AVPlayer callback returns.
            DispatchQueue.main.async { [weak self] in
                guard let self, self.tab === t, self.mediaTarget == target else { return }
                self.stopVideo()
            }
        }
        let detail: String
        if message.contains("ALERT_HANDSHAKE_FAILURE") || message.contains("outside the active policy") {
            detail = "Webbplatsen och Queen’s Hive kunde inte enas om en säker anslutning. Du kan se dina krav i menyn Anslutning."
        } else if message.contains("CERTIFICATE_VERIFY_FAILED") {
            detail = "Det gick inte att bekräfta webbplatsens identitet. Kontrollera webbadressen."
        } else if message.contains("Invalid address") || message.contains("Enter an HTTPS") || message.contains("IDNA") {
            detail = "Välj Öppna webbsida och skriv en adress, till exempel example.org. Använd HTTPS och utelämna lösenord."
        } else if message.contains("timed out") || message.contains("Tidsgränsen") {
            detail = "Webbplatsen svarade inte i tid. Välj Ladda om sidan för att försöka igen."
        } else if message.contains("Connection reset") || message.contains("Remote end closed") {
            detail = "Anslutningen till webbplatsen bröts. Välj Ladda om sidan för att försöka igen."
        } else if message.contains("nodename nor servname") || message.contains("Name or service not known") {
            detail = "Det gick inte att hitta webbplatsen. Kontrollera stavningen i adressen."
        } else if message.contains("HTTP 404") {
            detail = "Sidan finns inte på den här adressen. Kontrollera länken eller välj Bakåt."
        } else if message == "Webbplatsen skickade dig vidare för många gånger." ||
                  message == "Webbplatsen skickade ingen adress att gå vidare till." {
            detail = message + " Välj Bakåt eller öppna en annan adress med ⌘L."
        } else if message.contains("Document exceeds") || message.contains("exceeds the size limit") || message.contains("Compressed response exceeds") {
            detail = "Sidan är för stor eller för komplex för den här versionen av Queen’s Hive."
        } else if message.contains("HTTP 429") {
            detail = "För många förfrågningar. Vänta innan du försöker igen."
        } else if message.contains("HTTP 403") {
            detail = "Webbplatsen nekade åtkomst till sidan."
        } else if message.contains("Server returned HTTP 5") {
            detail = "Webbplatsens server svarade med ett fel. Försök igen senare."
        } else if message.contains("Unsupported content type") {
            detail = "Queen’s Hive kan ännu inte visa den här filtypen."
        } else {
            detail = "Kontrollera webbadressen och internetanslutningen. Välj Ladda om sidan för att försöka igen."
        }
        t.recordFailure(message,description:"Sidan kunde inte öppnas.\n\n" + detail + "\n\n" + t.mode.name)
        if t === tab { display() }
    }

    @discardableResult private func send(_ message: [String:Any], to t: Tab) -> Bool {
        let op = message["op"] as? String
        if let pending = scriptMedia, pending.tab === t {
            if pending.sequence != t.sequence || pending.address != t.address {
                scriptMedia = nil
                if let deferred = deferredMediaAck, same(deferred.binding,pending) { deferredMediaAck = nil }
            } else if op != "mediaAck", op != "mediaState" { return false }
        }
        guard let input = t.input, !t.waiting else { return false }
        do {
            // Sample the clip view once per interaction. Scrolling alone must
            // not trigger a render, and a new document starts at its own origin.
            var message = message
            if t === tab, op != nil, op != "mediaAck", op != "mediaState" {
                let y = Double(scroll.contentView.bounds.origin.y / t.zoom)
                if y.isFinite { message["scrollY"] = min(16_777_216, max(0,y)) }
            }
            var data = try JSONSerialization.data(withJSONObject: message)
            data.append(10)
            // The host reads at most 1 MiB for the initial job, including LF.
            if message["live"] as? Bool == true && data.count > 1024 * 1024 {
                failed("Document exceeds the size limit.", in:t)
                return false
            }
            try input.write(contentsOf: data)
        } catch { failed(error.localizedDescription, in: t); return false }
        t.waiting = true
        t.request += 1
        let request = t.request, generation = t.sequence
        DispatchQueue.main.asyncAfter(deadline: .now()+30) {
            guard t.sequence == generation && t.request == request && t.waiting else { return }
            self.failed("Tidsgränsen för sidan passerades.", in: t)
        }
        return true
    }

    private func received(_ page: Page?, error: String?, in t: Tab) {
        guard var page else { failed(error ?? "Ogiltigt svar från dokumentprocessen.", in: t); return }
        if page.webStorage != nil || page.submittedStorage != nil {
            let previous = t.page.flatMap { Workspaces.site($0.address) }
            t.acceptStorage(from:&page, site:Workspaces.site(page.address), submittedSite:previous,
                            blocked:spaces.active.blockJS == true)
        }
        let isSearch = SearchProvider.originalQuery(t.requestAddress) != nil
        if page.provisional == true {
            guard t.page == nil, t.loading && t.waiting else { return }
            t.accept(page,isSearch:isSearch)
            if t === tab { display() } else { refreshRail() }
            return
        }
        let completing = t.page?.provisional == true && t.page?.address == page.address
        let queuedClick = t.pendingClick
        t.pendingClick = nil
        for cookie in page.cookies {
            let key = [cookie.site,cookie.path,cookie.name].joined(separator:"\n")
            if cookie.deleted { cookies.removeValue(forKey:key) }
            else if cookies[key] != nil || cookies.count < 1500 { cookies[key] = cookie }
        }
        let first = t.page == nil
        let login = t.pendingLogin
        t.pendingLogin = nil
        if t === tab { rememberScroll() }
        if page.navigated == true {
            // A form can replace the document yet reuse its address, nodes and media URLs.
            clearScriptMedia(in:t)
            if t === tab { stopVideo(); hideTransientControls() }
            t.visit(page.address); t.edits = [:]
        }
        t.waiting = false; t.loading = false
        // A playing handler can update history before the first native pause arrives.
        if let playing = scriptPlayback, playing.address != page.address, t === tab,
           page.navigated != true, page.follow == nil, page.javascript == "active",
           page.interactive, page.httpStatus == 200, page.refusal == nil,
           page.accessNotice == nil, !page.verificationPrompt,
           let site = Workspaces.site(playing.address), site.hasPrefix("https://"),
           site == Workspaces.site(page.address), page.allowsMedia(playing.binding.target),
           acceptsMediaState(playing.binding,in:t,active:true),
           page.runs.contains(where:playing.binding.target.matches) {
            scriptPlayback?.address = page.address
        }
        // A click can replace the current search URL and follow a link at once.
        // Save the replacement before visit appends the destination.
        let previousControls = t.page?.controls
        t.accept(page,isSearch:isSearch)
        if !first, let url = page.follow {
            t.initiator = Workspaces.site(t.address) ?? ""; t.visit(url); load(t); return
        }
        if page.scrollIndex == nil, let y = page.scrollY, y.isFinite, y >= 0, y <= 16_777_216 {
            t.y = CGFloat(y) * t.zoom
            #if QH_SMOKE
            if t === tab { observeScroll?(y) }
            #endif
        }
        // A script can replace or change the type of the original password
        // control while the document process is handling a click.
        t.edits = t.edits.filter { id,_ in
            guard let before = previousControls?[String(id)], before.kind == "password" else { return true }
            guard let after = page.controls[String(id)] else { return false }
            return after.kind == "password" && after.name == before.name && after.form == before.form
        }
        if t === tab {
            canvas.requestedRun = page.scrollIndex
            let preserve = !first && !completing && page.navigated != true && filterFocus?.request == t.request
            display(completing:completing, restoringFilter:preserve ? filterFocus?.node : nil,
                    restoreImages:first || completing)
            if let y = canvas.requestedY, page.scrollIndex != nil {
                canvas.scroll(NSPoint(x:0,y:y))
                t.y = scroll.contentView.bounds.origin.y
            }
            canvas.requestedRun = nil
            if completing, let queuedClick, page.runs.contains(where: { $0.target == queuedClick }) {
                click(queuedClick)
            }
            if let login, page.navigated == true, (page.httpStatus ?? 200) < 400, spaces.id != "guest", Workspaces.site(page.address) == login.site {
                confirmSave(Vault(profile:spaces.id,site:login.site), name:login.username, password:login.password)
            } else if let notice = page.notice { showPageNotice(notice, in:t) }
            if first || completing || page.navigated == true, let notice = page.accessNotice {
                showPageNotice(notice,in:t)
            } else if first || completing, SearchProvider.originalQuery(t.requestAddress) != nil,
               page.verificationPrompt {
                showPageNotice("Sökmotorn kräver verifiering.",in:t)
            }
            if first || completing, let fragment = URL(string: t.address)?.fragment?.removingPercentEncoding { canvas.reveal(fragment) }
            if flushMediaAck(in:t) { return }
            if settleMediaState(in:t,action:page.mediaAction) { return }
            if let action = page.mediaAction { perform(action,in:t) }
            resumeDeferredHistory(in:t)
        } else {
            if flushMediaAck(in:t) { return }
            if settleMediaState(in:t,action:page.mediaAction) { return }
            if let action = page.mediaAction, (1...64).contains(action.id) {
                send(["op":"mediaAck","id":action.id,"ok":false,"active":false,
                      "paused":true,"currentTime":0],to:t)
            }
            if deferredHistory?.tab === t { deferredHistory = nil }
            refreshRail()
        }
    }

    private func resumeDeferredHistory(in t: Tab) {
        guard let deferred = deferredHistory, deferred.tab === t,
              deferred.sequence == t.sequence, deferred.request == t.request,
              t === tab, !t.waiting, scriptMedia == nil else { return }
        DispatchQueue.main.async { [weak self,weak t] in
            guard let self, let t, let current = self.deferredHistory,
                  current.tab === deferred.tab, current.sequence == deferred.sequence,
                  current.request == deferred.request, current.delta == deferred.delta,
                  t === self.tab, t.sequence == current.sequence, t.request == current.request,
                  !t.waiting, self.scriptMedia == nil else { return }
            self.deferredHistory = nil
            self.moveHistory(current.delta)
        }
    }

    private func perform(_ action: MediaAction, in t: Tab) {
        guard t === tab, t.page?.address == t.address,
              t.page?.provisional != true, t.page?.javascript == "active" else { return }
        guard scriptMedia == nil, let target = action.target else {
            if (1...64).contains(action.id) {
                send(["op":"mediaAck","id":action.id,"ok":false,"active":false,
                      "paused":true,"currentTime":0],to:t)
            }
            return
        }
        let binding = ScriptMediaBinding(tab:t,sequence:t.sequence,id:action.id,
                                         address:t.address,operation:action.operation,target:target)
        guard (1...64).contains(action.id), action.node > 0,
              target.url.utf8.count <= 8192,
              t.page?.allowsMedia(target) == true,
              let control = canvas.mediaControl(target,on:t.page),
              target.audioOnly || action.operation != "play" || movie.canStartInline(control.frame,in:canvas) else {
            scriptMedia = binding
            finish(binding,in:t,ok:false,active:false,paused:true,currentTime:0)
            return
        }
        switch action.operation {
        case "play","pause": guard action.currentTime == nil else {
            scriptMedia = binding; finish(binding,in:t,ok:false,active:false,paused:true,currentTime:0); return
        }
        case "seek": guard let seconds = action.currentTime, seconds.isFinite,
                           seconds >= 0, seconds <= 86_400 else {
            scriptMedia = binding; finish(binding,in:t,ok:false,active:false,paused:true,currentTime:0); return
        }
        default:
            scriptMedia = binding; finish(binding,in:t,ok:false,active:false,paused:true,currentTime:0); return
        }
        scriptMedia = binding
        DispatchQueue.main.asyncAfter(deadline:.now()+22) { [weak self,weak t] in
            guard let self, let t, self.matches(binding,in:t) else { return }
            self.stopVideo(abandonScript:false)
            self.finish(binding,in:t,ok:false,active:false,paused:true,currentTime:0)
        }
        let completion: VideoPlayerController.ScriptedCompletion = { [weak self,weak t] ok,active,paused,current in
            guard let self, let t else { return }
            self.finish(binding,in:t,ok:ok,active:active,paused:paused,currentTime:current)
        }
        switch action.operation {
        case "play":
            if mediaTarget == target, movie.scriptedPlay(completion) { return }
            startMedia(page:t.address,target:target,onStarted:completion)
        case "pause":
            guard mediaTarget == target else {
                finish(binding,in:t,ok:false,active:false,paused:true,currentTime:0)
                return
            }
            if !movie.scriptedPause(completion) {
                finish(binding,in:t,ok:false,active:movie.hasActiveItem,
                       paused:true,currentTime:0)
            }
        case "seek":
            guard mediaTarget == target else {
                finish(binding,in:t,ok:false,active:false,paused:true,currentTime:0)
                return
            }
            if !movie.scriptedSeek(action.currentTime!,completion:completion) {
                finish(binding,in:t,ok:false,active:movie.hasActiveItem,
                       paused:true,currentTime:0)
            }
        default: break
        }
    }

    @discardableResult private func acknowledge(_ binding: ScriptMediaBinding, in t: Tab, ok: Bool,
                                                active: Bool, paused: Bool, currentTime: Double) -> Bool {
        guard matches(binding,in:t) else { return false }
        let time = currentTime.isFinite && currentTime >= 0 ? min(currentTime,86_400) : 0
        guard send(["op":"mediaAck","id":binding.id,"ok":ok,"active":active,
                    "paused":paused,"currentTime":time],to:t) else {
            if let pending = scriptMedia, same(pending,binding) { scriptMedia = nil }
            if let deferred = deferredMediaAck, same(deferred.binding,binding) { deferredMediaAck = nil }
            return false
        }
        if let pending = scriptMedia, same(pending,binding) { scriptMedia = nil }
        if !active, let playing = scriptPlayback, playing.binding.tab === binding.tab,
           playing.binding.sequence == binding.sequence, playing.address == binding.address,
           playing.binding.target == binding.target {
            scriptPlayback = nil
        }
        if ok, binding.operation == "play", !paused {
            scriptPlayback = (binding,binding.address)
            movie.observeScriptedState { [weak self,weak t] reason,active,paused,current in
                guard let self, let t else { return }
                self.reportMediaState(binding,in:t,reason:reason,active:active,
                                      paused:paused,currentTime:current)
            }
        }
        return true
    }

    private func finish(_ binding: ScriptMediaBinding, in t: Tab, ok: Bool, active: Bool,
                        paused: Bool, currentTime: Double) {
        guard matches(binding,in:t) else { return }
        if t.waiting {
            deferredMediaAck = (binding,ok,active,paused,currentTime)
            return
        }
        guard !acknowledge(binding,in:t,ok:ok,active:active,
                           paused:paused,currentTime:currentTime),
              matches(binding,in:t) else { return }
        t.stop()
        scriptMedia = nil
        deferredMediaAck = nil
        if deferredMediaState?.binding.tab === t { deferredMediaState = nil }
    }

    private func flushMediaAck(in t: Tab) -> Bool {
        guard let deferred = deferredMediaAck else { return false }
        guard matches(deferred.binding,in:t) else {
            if deferred.binding.tab === t { deferredMediaAck = nil }
            return false
        }
        guard acknowledge(deferred.binding,in:t,ok:deferred.ok,active:deferred.active,
                          paused:deferred.paused,
                          currentTime:deferred.currentTime) else {
            t.stop()
            if let pending = scriptMedia, same(pending,deferred.binding) { scriptMedia = nil }
            if let queued = deferredMediaAck, same(queued.binding,deferred.binding) { deferredMediaAck = nil }
            return false
        }
        deferredMediaAck = nil
        if deferredHistory?.tab === t { deferredHistory?.request = t.request }
        return true
    }

    private func same(_ first: ScriptMediaBinding, _ second: ScriptMediaBinding) -> Bool {
        first.id == second.id && first.tab === second.tab && first.sequence == second.sequence &&
            first.address == second.address && first.target == second.target && first.operation == second.operation
    }

    private func matches(_ binding: ScriptMediaBinding, in t: Tab) -> Bool {
        guard let pending = scriptMedia, same(pending,binding), binding.tab === t else { return false }
        return t.sequence == binding.sequence && t.address == binding.address
    }

    private func acceptsMediaState(_ binding: ScriptMediaBinding, in t: Tab, active: Bool) -> Bool {
        guard let playing = scriptPlayback, same(playing.binding,binding), binding.tab === t,
              binding.sequence == t.sequence, playing.address == t.address,
              let page = t.page, page.address == playing.address else { return false }
        return page.runs.contains { run in
            guard let url = binding.target.source(in:run) else { return false }
            if url == binding.target.url { return page.allowsMedia(binding.target) }
            // An ended listener may have replaced src. Only close can retire the old URL.
            guard !active, let site = Workspaces.site(binding.address) else { return false }
            return Workspaces.site(url) == site
        }
    }

    private func reportMediaState(_ binding: ScriptMediaBinding, in t: Tab,
                                  reason: VideoPlayerController.MediaStateReason,
                                  active: Bool, paused: Bool, currentTime: Double) {
        guard active == (reason != .close),
              (reason != .play || !paused),
              (![.pause,.end,.close].contains(reason) || paused),
              t === tab, acceptsMediaState(binding,in:t,active:active) else { return }
        if !active, mediaTarget == binding.target { mediaTarget = nil }
        let time = currentTime.isFinite && currentTime >= 0 ? min(currentTime,86_400) : 0
        guard !t.waiting else {
            deferredMediaState = (binding,reason,active,paused,time)
            return
        }
        if send(["op":"mediaState","node":binding.target.node,binding.target.urlKey:binding.target.url,
                 "reason":reason.rawValue,"active":active,
                 "paused":paused,"currentTime":time],to:t) {
            if !active { scriptPlayback = nil }
        } else if t.input == nil {
            scriptPlayback = nil
            deferredMediaState = nil
        }
    }

    private func settleMediaState(in t: Tab, action: MediaAction?) -> Bool {
        guard let state = deferredMediaState else { return false }
        let binding = state.binding
        guard acceptsMediaState(binding,in:t,active:state.active) else {
            if binding.tab === t { deferredMediaState = nil }
            return false
        }
        if let action, (1...64).contains(action.id) {
            if send(["op":"mediaAck","id":action.id,"ok":false,"active":state.active,
                     "paused":state.paused,"currentTime":state.currentTime],to:t),
               deferredHistory?.tab === t {
                deferredHistory?.request = t.request
            }
        } else {
            if send(["op":"mediaState","node":binding.target.node,binding.target.urlKey:binding.target.url,
                     "reason":state.reason.rawValue,"active":state.active,
                     "paused":state.paused,"currentTime":state.currentTime],to:t) {
                deferredMediaState = nil
                if !state.active { scriptPlayback = nil }
                if deferredHistory?.tab === t { deferredHistory?.request = t.request }
            }
        }
        return true
    }

    private func showPageNotice(_ text: String, in t: Tab) {
        let request = t.request
        pageNotice.stringValue = text
        pageNotice.toolTip = text
        pageNotice.isHidden = false
        NSAccessibility.post(element:pageNotice, notification:.valueChanged)
        DispatchQueue.main.asyncAfter(deadline:.now()+5) { [weak self, weak t] in
            guard let self, let t, self.tab === t, t.request == request, !self.mediaDownload.pending else { return }
            self.pageNotice.isHidden = true
        }
    }

    private func click(_ node: Int, pointer: Bool = false) {
        guard tab.page?.interactive == true else { return }
        hideTransientControls()
        if tab.page?.provisional == true {
            if tab.page?.pendingSearchTargets?.contains(node) != true {
                showPageNotice("Sidan laddas. Försök igen om en stund.", in:tab)
            } else if tab.pendingClick == nil {
                tab.pendingClick = node
                showPageNotice("Söker när sidan har laddats. Esc avbryter.", in:tab)
            }
            return
        }
        guard !tab.waiting else { return }
        let edits = Dictionary(uniqueKeysWithValues: tab.edits.map { (String($0.key), String($0.value.prefix(4096))) })
        guard send(["op": "click", "node": node, "pointer": pointer, "edits": edits,
                    "cookies":cookieSeed(Workspaces.site(tab.address) ?? "")], to: tab) else { return }
        if spaces.id != "guest", let (site,user,pass) = loginFields(), let form = tab.page?.controls[String(pass)]?.form,
           tab.page?.submitTargets?[String(form)] == node, tab.edits[pass] != nil {
            let name = canvas.value(user), password = canvas.value(pass)
            if !name.isEmpty && !password.isEmpty { tab.pendingLogin = (site,name,password) }
        }
        // A toggle redraws the same form. Passwords never come back over
        // the paint channel, so keep those drafts local to this tab.
        if tab.page?.runs.contains(where:{ ($0.kind == "toggle" || $0.visual == "filter-label") && $0.target == node }) == true {
            tab.edits = tab.edits.filter { tab.page?.controls[String($0.key)]?.kind == "password" }
        } else {
            tab.edits = [:]
        }
        if canvas.keyboardFilter == node {
            filterFocus = (tab.request,node)
        }
    }

    private func stopVideo(abandonScript: Bool = true) {
        let pending = abandonScript ? scriptMedia : nil
        if abandonScript { deferredHistory = nil }
        mediaTarget = nil
        if mediaDownload.pending { pageNotice.isHidden = true }
        mediaDownload.cancel()
        movie.close()
        if let pending, matches(pending,in:pending.tab) {
            finish(pending,in:pending.tab,ok:false,active:false,paused:true,currentTime:0)
        }
    }

    private func openControl(_ target: MediaTarget) {
        guard tab.page?.runs.contains(where:target.matches) == true else { return }
        startMedia(page:tab.address,target:target)
    }

    private func startMedia(page: String, target: MediaTarget? = nil,
                            onStarted: VideoPlayerController.ScriptedCompletion? = nil) {
        guard let dir = Bundle.main.resourceURL else { onStarted?(false,false,true,0); return }
        if let target, target.url.hasPrefix("blob:") {
            guard !tab.waiting, tab.error == nil, let current = tab.page, current.address == page,
                  current.allowsMedia(target), canvas.mediaControl(target,on:current) != nil
                else { onStarted?(false,false,true,0); return }
        }
        stopVideo(abandonScript:onStarted == nil)
        let audioOnly = target?.audioOnly == true
        mediaTarget = target
        let current = tab, generation = current.sequence
        pageNotice.stringValue = audioOnly ? "Hämtar ljud…  Esc för att avbryta" : "Hämtar video…  Esc för att avbryta"
        pageNotice.toolTip = pageNotice.stringValue
        pageNotice.isHidden = false
        mediaDownload.start(page:page,control:target,source:current.page?.mediaSource,
                            mode:current.mode,resources:dir) { [weak self,weak current] file,stream in
            guard let self, let current, self.tab === current, current.sequence == generation else {
                stream?.onCancel?()
                if let file { try? FileManager.default.removeItem(at:file) }
                onStarted?(false,false,true,0)
                return
            }
            self.pageNotice.isHidden = true
            guard let file else {
                self.mediaTarget = nil
                onStarted?(false,false,true,0)
                self.showPageNotice(audioOnly ? "Ljudet kunde inte öppnas." : "Videon kunde inte öppnas. Välj en tillgänglig MP4-fil på högst 32 MiB.", in:current)
                return
            }
            var muted = false
            if let target {
                guard current.address == page, self.mediaTarget == target,
                      let control = self.canvas.mediaControl(target,on:current.page),
                      audioOnly || onStarted == nil || self.movie.canStartInline(control.frame,in:self.canvas) else {
                    stream?.onCancel?()
                    try? FileManager.default.removeItem(at:file)
                    self.mediaTarget = nil
                    onStarted?(false,false,true,0)
                    return
                }
                let box = control.frame
                muted = control.muted
                // Only an explicit native action may open a fullscreen window.
                if audioOnly || onStarted != nil || (box.width >= 260 && box.height >= 146) {
                    self.movie.present(file:file,from:self.window,inlineIn:self.canvas,frame:box,
                                       muted:muted,progressive:stream,audioOnly:audioOnly,onStarted:onStarted)
                    return
                }
            }
            guard !audioOnly, onStarted == nil else {
                stream?.onCancel?(); try? FileManager.default.removeItem(at:file)
                self.mediaTarget = nil; onStarted?(false,false,true,0); return
            }
            self.movie.present(file:file,from:self.window,muted:muted,progressive:stream)
        }
    }

    private func rememberScroll() {
        // A shorter preview can clamp the restored offset until its images arrive.
        let y = scroll.contentView.bounds.minY
        guard tab.page != nil, tab.error == nil, y != previewY else { return }
        tab.y = y
        tab.rememberImages(canvas.imageBoxes,in:scroll.contentView.bounds)
    }

    private func visit(_ address: String, fromPage: Bool = false, siteSearch: Bool = false) {
        if !fromPage, let url = URL(string:address), url.scheme == "https", url.pathExtension.lowercased() == "mp4" {
            startMedia(page:address)
            return
        }
        tab.initiator = fromPage ? Workspaces.site(tab.address) ?? "" : ""
        let replacing = fromPage && !siteSearch && tab.page?.continuation == address
        rememberScroll()
        tab.visit(address,replacing:replacing,siteSearch:siteSearch); load(tab)
    }
    private func select(_ i: Int) {
        guard tabs.indices.contains(i), i != selected else { return }
        stopVideo()
        tab.pendingClick = nil
        rememberScroll()
        selected = i; dismiss(); display()
    }
    @objc private func choose(_ b: NSButton) { select(b.tag) }
    private var defaultPolicy: Policy {
        Policy(rawValue: spaces.active.defaultPolicy ?? "") ?? .compatible
    }

    private func freshTab() -> Tab {
        let fresh = Tab()
        fresh.mode = defaultPolicy
        return fresh
    }

    @objc private func newTab() {
        stopVideo()
        tab.pendingClick = nil
        rememberScroll()
        tabs.append(freshTab()); selected = tabs.count - 1; load(tab); openPalette()
    }
    @objc private func closeTab() {
        stopVideo()
        rememberScroll()
        tab.discardSession(); recentlyClosed.append(tab)
        if recentlyClosed.count > 16 { recentlyClosed.removeFirst() }
        tabs.remove(at:selected)
        if tabs.isEmpty { tabs = [freshTab()]; selected = 0; dismiss(); load(tab) }
        else { selected = min(selected,tabs.count-1); dismiss(); display() }
    }
    @objc private func reopenTab() {
        guard let restored = recentlyClosed.popLast() else { return }
        stopVideo()
        tab.pendingClick = nil
        rememberScroll()
        tabs.append(restored); selected = tabs.count - 1; dismiss()
        if restored.task == nil || restored.page == nil { load(restored,restoring:true) } else { display() }
    }
    private func moveHistory(_ delta: Int) {
        guard let step = tab.historyStep(delta) else { return }
        switch step {
        case .traverse:
            let target = tab
            stopVideo()
            if target.waiting {
                deferredHistory = DeferredHistory(tab:target,sequence:target.sequence,
                                                  request:target.request,delta:delta)
                backButton.isEnabled = false
                emptyBack.isEnabled = false
                forwardButton.isEnabled = false
                return
            }
            hideTransientControls()
            send(["op":"traverse", "delta":delta], to:tab)
            if tab.waiting {
                backButton.isEnabled = false
                emptyBack.isEnabled = false
                forwardButton.isEnabled = false
            }
        case .load:
            rememberScroll()
            tab.index += delta
            load(tab,restoring:true)
        }
    }
    @objc private func back() { moveHistory(-1) }
    @objc private func forward() { moveHistory(1) }
    @objc private func reloadPage() { rememberScroll(); load(tab) }
    @objc private func chooseConnection() {
        let target = tab, sequence = tab.sequence
        guard target.canChooseConnection else { return }
        let alert = workspaceAlert()
        alert.messageText = "Hur vill du ansluta till " + (URL(string:target.address)?.host ?? "webbplatsen") + "?"
        alert.informativeText = "Hybrid kräver fortfarande kvantsäkert nyckelutbyte men tillåter även ML-KEM-768. Kompatibelt tillåter också klassiskt nyckelutbyte. Båda kräver HTTPS och ett giltigt certifikat. Valet gäller hela fliken, även när du går vidare."
        alert.addButton(withTitle:"Avbryt")
        if target.mode == .strict { alert.addButton(withTitle:"Försök med hybridläge") }
        alert.addButton(withTitle:"Försök med kompatibelt läge")
        let answer = alert.runModal()
        guard target === tab, target.sequence == sequence, target.canChooseConnection else { return }
        switch answer {
        case .alertSecondButtonReturn: target.mode = target.mode == .strict ? .hybrid : .compatible
        case .alertThirdButtonReturn where target.mode == .strict: target.mode = .compatible
        default: return
        }
        load(target)
    }
    @objc private func setPolicy(_ item: NSMenuItem) {
        guard let raw = item.representedObject as? String, let p = Policy(rawValue:raw), p != tab.mode else { return }
        tab.mode = p; load(tab)
    }
    @objc private func showKeys() { dismiss(); visit("hive:keys") }
    @objc private func showEngine() { dismiss(); visit("hive:engine") }
    @objc private func showTabs() {
        dismiss()
        let menu = NSMenu(title:"Flikar")
        menu.addItem(withTitle:"Öppna ny flik",action:#selector(newTab),keyEquivalent:"").target = self
        menu.addItem(withTitle:"Stäng aktuell flik",action:#selector(closeTab),keyEquivalent:"").target = self
        menu.addItem(.separator())
        for (i,t) in tabs.enumerated() {
            let item = menu.addItem(withTitle:String(t.title.prefix(72)),action:#selector(choose(_:)),keyEquivalent:"")
            item.tag = i; item.target = self; item.toolTip = t.address
            item.state = i == selected ? .on : .off
        }
        menu.popUp(positioning:nil, at:NSPoint(x:20,y:window.contentView!.bounds.height-54), in:window.contentView)
    }
    private func refreshProvider() {
        let name = spaces.active.searchProvider.rawValue
        providerPicker.selectItem(withTitle:name)
        for item in providerMenu.items { item.state = item.title == name ? .on : .off }
    }

    @objc private func selectProvider(_ sender: Any) {
        let title = (sender as? NSMenuItem)?.title ?? providerPicker.titleOfSelectedItem
        guard let title, let provider = SearchProvider(rawValue:title) else { return }
        var profile = spaces.active
        profile.searchProvider = provider
        spaces.update(profile)
        refreshProvider()
        guard !palette.isHidden, !finding else { return }
        // A provider change only prepares a new search. The user must confirm it.
        if palette.stringValue == tab.address,
           let query = editableSearch(tab.requestAddress,provider:provider) {
            palette.stringValue = query
            palette.selectText(nil)
        }
        window.makeFirstResponder(palette)
        refreshChoices()
    }

    @objc private func editSearch() {
        guard let query = editableSearch(tab.requestAddress,provider:spaces.active.searchProvider) else { return }
        openPalette()
        palette.stringValue = query
        palette.selectText(nil)
        refreshChoices()
        window.makeFirstResponder(providerPicker)
    }

    private func clearSiteQuery() {
        if siteField.currentEditor() != nil { _ = siteField.abortEditing() }
        siteField.stringValue = ""
    }

    @objc private func submitSiteSearch() {
        guard !siteField.isHiddenOrHasHiddenAncestor, palette.isHidden, searchTab === tab,
              !tab.loading, !tab.waiting, tab.error == nil, let page = tab.page,
              page.address == tab.address, let search = siteSearch, page.siteSearch == search else { return }
        guard let address = search.address(for:siteField.stringValue) else {
            window.makeFirstResponder(siteField)
            siteField.selectText(nil)
            return
        }
        clearSiteQuery()
        window.makeFirstResponder(canvas)
        #if QH_SMOKE
        if let interceptSiteSearch { interceptSiteSearch(address); return }
        #endif
        visit(address,fromPage:true,siteSearch:true)
    }

    @objc private func openPalette() {
        clearSiteQuery()
        providerPicker.isHidden = false; paletteEnd.constant = -120
        finding = false; palette.placeholderString = "Sök eller skriv en webbadress"
        go.setAccessibilityLabel("Öppna")
        palette.setAccessibilityLabel("Sök eller skriv en webbadress")
        addressBox.isHidden = false; palette.isHidden = false; refreshChrome(); palette.stringValue = tab.address == "hive:home" ? "" : tab.address
        window.makeFirstResponder(palette); palette.selectText(nil); refreshChoices()
    }
    @objc private func openFind() {
        clearSiteQuery()
        providerPicker.isHidden = true; paletteEnd.constant = -6
        palette.setAccessibilityLabel("Sök på sidan"); go.setAccessibilityLabel("Sök på sidan")
        suggestions.isHidden = true; finding = true; palette.placeholderString = "Sök på sidan…"; palette.stringValue = ""
        addressBox.isHidden = false; palette.isHidden = false; refreshChrome(); window.makeFirstResponder(palette)
    }
    private func dismiss() {
        revision += 1; pendingMatch?.cancel()
        addressBox.isHidden = true; palette.isHidden = true; suggestions.isHidden = true; pageNotice.isHidden = true
        hideTransientControls()
        window.makeFirstResponder(canvas)
    }
    func controlTextDidChange(_ notification: Notification) {
        if !finding && !palette.isHidden { pageNotice.isHidden = true; refreshChoices() }
    }

    private func refreshChoices() {
        revision += 1
        let ticket = revision, query = palette.stringValue, names = tabNames, provider = spaces.active.searchProvider
        pendingMatch?.cancel()
        options = []; highlighted = 0; showChoices()
        let work = DispatchWorkItem { [weak self] in
            let rows = navigationChoices(query, tabs:names, provider:provider)
            DispatchQueue.main.async {
                guard let self, self.revision == ticket, !self.palette.isHidden, !self.finding else { return }
                self.options = rows; self.showChoices()
            }
        }
        pendingMatch = work
        matchingQueue.asyncAfter(deadline:.now()+0.04, execute:work)
    }

    private func showChoices() {
        matches.subviews.forEach { $0.removeFromSuperview() }
        suggestions.isHidden = options.isEmpty || palette.isHidden || finding
        guard !suggestions.isHidden else { return }
        for (i,c) in options.enumerated() {
            let b = PaletteRow(frame:.zero)
            b.configure(c); b.tag = i
            b.target = self; b.action = #selector(pickChoice(_:))
            matches.addSubview(b)
        }
        layoutChoices()
    }

    private func layoutChoices() {
        let rowHeight = PaletteRow.height
        // Center field half-height 27, gap 5, outer margin 10, inner padding 8.
        let capacity = max(1,Int((scroll.bounds.height/2-50)/rowHeight))
        suggestionHeight.constant = CGFloat(min(capacity,options.count))*rowHeight+8
        // Measure the actual clip, including a non-overlay system scroller.
        suggestions.superview?.layoutSubtreeIfNeeded()
        suggestions.layoutSubtreeIfNeeded()
        // Autohiding a legacy scroller changes the clip width *after*
        // assigning the document height. Fit rows to this final viewport.
        matches.autoresizingMask = [.width]
        matches.setFrameSize(NSSize(width:suggestions.contentView.bounds.width,
                                    height:CGFloat(options.count)*rowHeight+8))
        suggestions.tile()
        suggestions.layoutSubtreeIfNeeded()
        let width = suggestions.contentView.bounds.width
        matches.setFrameSize(NSSize(width:width,height:matches.frame.height))
        for row in matches.subviews {
            row.autoresizingMask = [.width]
            row.frame = NSRect(x:4,y:4+CGFloat(row.tag)*rowHeight,width:max(0,width-8),height:rowHeight)
        }
        suggestions.layoutSubtreeIfNeeded()
        markChoice()
    }

    private func markChoice() {
        for case let row as PaletteRow in matches.subviews {
            row.mark(row.tag == highlighted,tint:spaces.active.tint)
            guard row.tag == highlighted else { continue }
            // Use document coordinates. An animated scroll can trail repeated
            // key events and leave Return targeting a row outside the clip.
            let clip = suggestions.contentView
            let visible = matches.visibleRect
            let top = max(0, row.frame.minY - 4)
            let bottom = row.frame.maxY + 4
            var y = visible.minY
            if top < y { y = top }
            else if bottom > visible.maxY { y = bottom - visible.height }
            clip.scroll(to: NSPoint(x:0,y:max(0,y)))
            suggestions.reflectScrolledClipView(clip)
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
        case "studio": studio()
        case "profiles": profilesPanel()
        case "vault": vaultPanel()
        case "saveLogin": saveLogin()
        case "pin": toggleShelf()
        case "theme": appearancePanel()
        case "lock": lockProfile()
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
        let current = navigationChoices(palette.stringValue, tabs:tabNames, provider:spaces.active.searchProvider)
        guard current.indices.contains(highlighted) else {
            if palette.stringValue.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty { dismiss(); return }
            pageNotice.stringValue = "Kontrollera adressen eller sökordet."; pageNotice.isHidden = false
            palette.selectText(nil); return
        }
        apply(current[highlighted])
    }
    private func key(_ e: NSEvent) -> Bool {
        guard e.window === window, NSApp.modalWindow == nil, window.attachedSheet == nil else { return false }
        if palette.isHidden && movie.handleInlineKey(e) { return true }
        let mods = e.modifierFlags.intersection(.deviceIndependentFlagsMask)
        let c = e.charactersIgnoringModifiers?.lowercased() ?? ""
        if !palette.isHidden && !finding && !options.isEmpty && [125,126].contains(e.keyCode) {
            highlighted = (highlighted + (e.keyCode == 125 ? 1 : options.count - 1)) % options.count
            markChoice(); return true
        }
        if e.keyCode == 53 {
            if mediaDownload.pending {
                if let pending = scriptMedia {
                    stopVideo(abandonScript:false)
                    finish(pending,in:pending.tab,ok:false,active:false,paused:true,currentTime:0)
                } else { stopVideo() }
                return true
            }
            if !palette.isHidden { dismiss(); return true }
            if tab.pendingClick != nil { tab.pendingClick = nil; pageNotice.isHidden = true; return true }
            if tab.loading { tab.page = nil; tab.stop(); tab.error = "Laddningen avbröts."; display(); return true }
        }
        if mods.contains(.control) && e.keyCode == 48 {
            select((selected + (mods.contains(.shift) ? tabs.count-1 : 1)) % tabs.count); return true
        }
        if tab.address == "hive:home" && palette.isHidden && window.firstResponder === canvas &&
            mods.intersection([.command,.control,.option]).isEmpty, let text = e.characters, !text.isEmpty,
            text.unicodeScalars.allSatisfy({ !$0.properties.isWhitespace && $0.value >= 32 && $0.value < 0xF700 }) {
            openPalette(); palette.stringValue = text; palette.currentEditor()?.selectedRange = NSRange(location:text.utf16.count,length:0)
            refreshChoices(); return true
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
            rememberScroll()
            tab.zoom = c == "0" ? 1 : min(2.5,max(0.65,tab.zoom + (c == "-" ? -0.15 : 0.15))); display()
        default: return false
        }
        return true
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ notification: Notification) { stopVideo(); tabs.forEach { $0.discardSession() } }
}

extension Browser {
    private func hideTransientControls() {
        shelfHot = false
        toolbarHot = false
        refreshChrome()
    }

    private func refreshChrome() {
        let pinned = spaces.active.pinned && !window.styleMask.contains(.fullScreen)
        shelf.isHidden = !(pinned || shelfHot)
        handle.isHidden = true
        handle.layer?.backgroundColor = spaces.active.tint.blended(withFraction:0.36,of:ink)?.cgColor
        viewportLeft.constant = pinned ? shelfWidth.constant + 16 : 0
        let overlay = !palette.isHidden || (!shelf.isHidden && !spaces.active.pinned)
        emptyPanel.isHidden = emptyDetail.stringValue.isEmpty || overlay
        toolbar.isHidden = (!toolbarHot && errorLabel.isHidden && emptyPanel.isHidden) || overlay
    }
    @objc private func toggleShelf() {
        var p = spaces.active; p.pinned.toggle(); spaces.update(p)
        shelfHot = false; refreshChrome()
    }

    private func message(_ text: String) {
        let alert = workspaceAlert()
        alert.messageText = text; alert.addButton(withTitle:"OK")
        alert.beginSheetModal(for:window)
    }
    @objc private func appearancePanel() {
        let alert = workspaceAlert()
        let colors = NSPopUpButton(frame:NSRect(x:0,y:0,width:230,height:28))
        colors.addItems(withTitles:["Bärnsten","Salvia","Iris","Korall","Lagun"]); colors.selectItem(withTitle:spaces.active.accent)
        let editing = spaces.id
        let compact = NSButton(checkboxWithTitle:"Visa bara flikikoner",target:nil,action:nil)
        compact.state = spaces.active.compactTabs != false ? .on : .off
        let scripts = NSButton(checkboxWithTitle:"Blockera JavaScript på webben",target:nil,action:nil)
        scripts.state = spaces.active.blockJS == true ? .on : .off
        let note = NSTextField(labelWithString:"Skriptvalet gäller från nästa sidladdning.")
        note.font = .systemFont(ofSize:11)
        let modeLabel = NSTextField(labelWithString:"Anslutning i nya flikar")
        let modes = NSPopUpButton()
        modes.addItems(withTitles: Policy.allCases.map { $0.name })
        modes.selectItem(withTitle:defaultPolicy.name)
        let stack = NSStackView(views:[NSTextField(labelWithString:"Accentfärg"),colors,compact,modeLabel,modes,scripts,note])
        stack.orientation = .vertical; stack.alignment = .leading; stack.spacing = 9
        stack.frame.size = stack.fittingSize
        alert.messageText = "Utseende och anslutning · " + spaces.active.name
        alert.accessoryView = stack; alert.addButton(withTitle:"Spara"); alert.addButton(withTitle:"Avbryt")
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        guard spaces.id == editing else { return }
        var p = spaces.active
        p.compactTabs = compact.state == .on
        p.blockJS = scripts.state == .on
        p.defaultPolicy = Policy.allCases.first { $0.name == modes.titleOfSelectedItem }?.rawValue
        p.accent = colors.titleOfSelectedItem ?? "Bärnsten"
        spaces.update(p); display()
    }
    @objc private func profilesPanel() {
        let alert = workspaceAlert()
        alert.messageText = "Profiler"
        alert.informativeText = "Aktiv profil · " + spaces.active.name
        let names = NSPopUpButton(frame:NSRect(x:0,y:0,width:260,height:28))
        names.addItems(withTitles:spaces.profiles.map(\.name)); names.selectItem(withTitle:spaces.active.name)
        alert.accessoryView = names
        for title in ["Öppna","Ny profil…","Avbryt"] { alert.addButton(withTitle:title) }
        switch alert.runModal() {
        case .alertFirstButtonReturn:
            let target = spaces.profiles[names.indexOfSelectedItem]
            if target.id != spaces.id { switchTo(target) }
        case .alertSecondButtonReturn:
            let create = workspaceAlert()
            create.messageText = "Ny profil"
            create.informativeText = "Profilen öppnas med Touch ID eller ditt Mac-lösenord."
            let name = NSTextField(frame:NSRect(x:0,y:0,width:260,height:28))
            name.placeholderString = "Profilnamn"; create.accessoryView = name
            create.addButton(withTitle:"Skapa"); create.addButton(withTitle:"Avbryt"); create.window.initialFirstResponder = name
            guard create.runModal() == .alertFirstButtonReturn else { return }
            let value = String(name.stringValue.trimmingCharacters(in:.whitespacesAndNewlines).prefix(80))
            guard !value.isEmpty, !spaces.profiles.contains(where:{$0.name.caseInsensitiveCompare(value) == .orderedSame}) else {
                message("Ange ett ledigt profilnamn."); return
            }
            switchTo(Workspace(id:UUID().uuidString,name:value))
        default: break
        }
    }
    @objc private func lockOnSystemEvent(_ note: Notification) { lockProfile() }
    @objc private func lockProfile() {
        stopVideo()
        authSerial += 1; switching = false
        guard spaces.id != "guest" else { return }
        reset(to:spaces.profiles.first(where:{$0.id=="guest"}) ?? .guest)
    }
    private func switchTo(_ profile: Workspace) {
        if profile.id=="guest" { reset(to:profile); return }
        guard !switching else { return }
        switching = true; authSerial += 1
        let token = authSerial
        Workspaces.authenticate(profile.name) { [weak self] ok in
            guard let self, self.authSerial == token else { return }
            self.switching = false
            if ok { self.reset(to:profile) }
            else { self.message("Profilen kunde inte låsas upp.") }
        }
    }
    private func reset(to profile: Workspace) {
        stopVideo()
        if let sheet = window.attachedSheet { window.endSheet(sheet, returnCode:.cancel) }
        for t in tabs + recentlyClosed { t.discardSession() }
        spaces.select(profile)
        recentlyClosed = []; tabs = [freshTab()]; selected = 0; cookies = [:]
        revision += 1; pendingMatch?.cancel(); options = []; palette.stringValue = ""
        showChoices()
        dismiss(); shelfHot = false; refreshChrome(); load(tab)
    }
    @objc private func finishScriptSheet(_ button: NSButton) {
        guard let sheet = button.window, sheet.sheetParent === window else { return }
        window.endSheet(sheet, returnCode: NSApplication.ModalResponse(rawValue: button.tag))
    }

    @objc private func studio() {
        guard window.attachedSheet == nil, let page = tab.page, let site = Workspaces.site(page.address), !tab.waiting else { return }
        let profileID = spaces.id, initialTab = tab
        let config = spaces.active.tools[site] ?? SiteTools()
        let panel = NSPanel(contentRect: NSRect(x:0,y:0,width:510,height:326),
                            styleMask:[.titled], backing:.buffered, defer:false)
        panel.title = "Skript och sidstil"
        let content = NSView()
        panel.contentView = content
        let context = NSTextField(labelWithString: site + "   ·   " + spaces.active.name)
        context.textColor = .secondaryLabelColor
        context.lineBreakMode = .byTruncatingMiddle
        let editors = NSTabView()
        let (jsScroll,js) = editor(config.js), (cssScroll,css) = editor(config.css)
        for (title,view) in [("JavaScript",jsScroll),("CSS",cssScroll)] {
            let item = NSTabViewItem(identifier:title); item.label = title; item.view = view; editors.addTabViewItem(item)
        }
        let buttons = NSStackView()
        buttons.spacing = 8
        let actions: [(String, NSApplication.ModalResponse)] = [
            ("Avbryt", .cancel), ("Kör JavaScript en gång", .alertSecondButtonReturn), ("Spara och läs om", .alertFirstButtonReturn)
        ]
        for (title, response) in actions {
            let button = NSButton(title:title, target:self, action:#selector(finishScriptSheet(_:)))
            button.bezelStyle = .rounded
            button.tag = response.rawValue
            if response == .cancel { button.keyEquivalent = "\u{1b}" }
            buttons.addArrangedSubview(button)
        }
        for view in [context, editors, buttons] as [NSView] {
            view.translatesAutoresizingMaskIntoConstraints = false
            content.addSubview(view)
        }
        NSLayoutConstraint.activate([
            context.leadingAnchor.constraint(equalTo:content.leadingAnchor,constant:20),
            context.trailingAnchor.constraint(equalTo:content.trailingAnchor,constant:-20),
            context.topAnchor.constraint(equalTo:content.topAnchor,constant:14),
            editors.leadingAnchor.constraint(equalTo:context.leadingAnchor),
            editors.trailingAnchor.constraint(equalTo:context.trailingAnchor),
            editors.topAnchor.constraint(equalTo:context.bottomAnchor,constant:10),
            editors.bottomAnchor.constraint(equalTo:buttons.topAnchor,constant:-12),
            buttons.trailingAnchor.constraint(equalTo:context.trailingAnchor),
            buttons.bottomAnchor.constraint(equalTo:content.bottomAnchor,constant:-14)
        ])
        panel.initialFirstResponder = js
        window.beginSheet(panel) { [weak self, weak panel] result in
            panel?.orderOut(nil)
            guard let self, result == .alertFirstButtonReturn || result == .alertSecondButtonReturn,
                  self.tab === initialTab, self.spaces.id == profileID, self.tab.page?.address == page.address else { return }
            guard js.string.utf8.count <= 65536 && css.string.utf8.count <= 32768 else {
                self.message("Anpassningen är för stor."); return
            }
            if result == .alertFirstButtonReturn {
                var p = self.spaces.active
                p.tools[site] = js.string.isEmpty && css.string.isEmpty ? nil : SiteTools(css:css.string,js:js.string)
                self.spaces.update(p); self.load(self.tab)
            } else {
                if self.tab.task == nil && page.address == "hive:home" {
                    self.load(self.tab, startScript: js.string)
                    return
                }
                self.send(["op":"script","source":js.string], to:self.tab)
            }
        }
    }

    private func loginFields() -> (String, Int, Int)? {
        guard let p = tab.page, let site = Workspaces.site(p.address), site.hasPrefix("https://") else { return nil }
        let controls = p.controls.compactMap { key,value -> (Int,Control)? in Int(key).map { ($0,value) } }.sorted { $0.0 < $1.0 }
        let passwords = controls.filter { $0.1.kind == "password" && $0.1.login && !$0.1.autocomplete.contains("new-password") }
        guard passwords.count == 1, let password = passwords.first else { return nil }
        let users = controls.filter { $0.1.form == password.1.form && ["email","text","tel"].contains($0.1.kind) }
        guard let user = users.first(where:{$0.1.autocomplete.contains("username") || $0.1.kind=="email"}) ?? users.last else { return nil }
        return (site,user.0,password.0)
    }
    private func loginContext() -> (Vault,Int,Int)? {
        guard spaces.id != "guest" else { message("Öppna en personlig profil via Arbetsyta → Profiler."); return nil }
        guard let (site,user,pass) = loginFields() else { message("Öppna ett inloggningsformulär med användarnamn och lösenord på samma HTTPS-webbplats."); return nil }
        return (Vault(profile:spaces.id,site:site),user,pass)
    }
    @objc private func saveLogin() {
        guard let (vault,user,pass) = loginContext() else { return }
        let name = canvas.value(user), password = canvas.value(pass)
        guard !name.isEmpty && !password.isEmpty else { message("Fyll i användarnamn och lösenord på sidan först."); return }
        confirmSave(vault,name:name,password:password)
    }
    private func confirmSave(_ vault: Vault, name: String, password: String) {
        let alert = workspaceAlert()
        alert.messageText = "Spara inloggningen i Nyckelring?"
        alert.informativeText = vault.site + "\n" + name + " · " + spaces.active.name
        alert.addButton(withTitle:"Spara"); alert.addButton(withTitle:"Avbryt")
        if alert.runModal() == .alertFirstButtonReturn, spaces.id == vault.profile {
            do {
                try vault.save(name,password)
                var p = spaces.active
                p.savedSites = Array(Set((p.savedSites ?? []) + [vault.site])).sorted()
                spaces.update(p)
            } catch { message(error.localizedDescription) }
        }
    }
    @objc private func vaultPanel() {
        guard spaces.id != "guest" else { message("Öppna en personlig profil via Arbetsyta → Profiler."); return }
        let current = loginFields()
        let sites = Array(Set((spaces.active.savedSites ?? []) + [current?.0].compactMap{$0})).sorted()
        guard !sites.isEmpty else { message("Valvet är tomt. Spara en inloggning från ett HTTPS-formulär."); return }
        var site = current?.0 ?? sites[0]
        if sites.count > 1 {
            let choose = workspaceAlert(); choose.messageText = "Webbplatser i " + spaces.active.name
            let picker = NSPopUpButton(frame:NSRect(x:0,y:0,width:300,height:28))
            picker.addItems(withTitles:sites); picker.selectItem(withTitle:site); choose.accessoryView = picker
            choose.addButton(withTitle:"Visa konton"); choose.addButton(withTitle:"Avbryt")
            guard choose.runModal() == .alertFirstButtonReturn, let picked = picker.titleOfSelectedItem else { return }
            site = picked
        }
        let vault = Vault(profile:spaces.id,site:site)
        do {
            let accounts = try vault.accounts()
            guard !accounts.isEmpty else { message("Inga sparade inloggningar för " + vault.site); return }
            let alert = workspaceAlert(); alert.messageText = "Lösenordsvalv"
            alert.informativeText = vault.site + " · " + spaces.active.name
            let picker = NSPopUpButton(frame:NSRect(x:0,y:0,width:260,height:28))
            picker.addItems(withTitles:accounts); alert.accessoryView = picker
            for title in [current?.0 == site ? "Fyll i" : "Öppna webbplats","Ta bort…","Avbryt"] { alert.addButton(withTitle:title) }
            let decision = alert.runModal()
            guard spaces.id == vault.profile, let name = picker.titleOfSelectedItem else { return }
            if decision == .alertFirstButtonReturn {
                if let fields = loginFields(), fields.0 == vault.site {
                    let password = try vault.read(name); canvas.fill(fields.1,name); canvas.fill(fields.2,password)
                } else { visit(vault.site) }
            } else if decision == .alertSecondButtonReturn {
                let confirm = workspaceAlert(); confirm.messageText = "Ta bort " + name + " från " + vault.site + "?"
                confirm.addButton(withTitle:"Avbryt"); confirm.addButton(withTitle:"Ta bort")
                if confirm.runModal() == .alertSecondButtonReturn, spaces.id == vault.profile {
                    try vault.remove(name)
                    if try vault.accounts().isEmpty {
                        var p = spaces.active; p.savedSites?.removeAll(where:{ $0 == vault.site }); spaces.update(p)
                    }
                }
            }
        } catch { message(error.localizedDescription) }
    }
}
