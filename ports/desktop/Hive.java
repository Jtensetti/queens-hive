package io.tensetti.hive;

import javax.swing.*;
import javax.swing.border.EmptyBorder;
import javax.swing.text.*;
import java.awt.*;
import java.awt.event.*;
import java.net.URI;
import java.util.ArrayList;
import java.util.prefs.Preferences;

public final class Hive {
    final Color paper=new Color(0xfafaf9), ink=new Color(0x24211e), green=new Color(0x075952);
    final JFrame window=new JFrame("Queen’s Hive");
    final JPanel root=new JPanel(new BorderLayout()){
        @Override public void paint(Graphics g){
            Graphics2D ctx=(Graphics2D)g.create();
            ctx.setRenderingHint(RenderingHints.KEY_TEXT_ANTIALIASING,RenderingHints.VALUE_TEXT_ANTIALIAS_ON);
            super.paint(ctx);
            ctx.dispose();
        }
    };
    final JPanel body=new JPanel(new BorderLayout());
    final JPanel bar=new JPanel(new BorderLayout(0,10));
    final JTextField input=new JTextField(){
        @Override protected void paintComponent(Graphics g){
            super.paintComponent(g);
            if(getDocument().getLength()!=0)return;
            Graphics2D ctx=(Graphics2D)g.create();
            ctx.setColor(new Color(0x596760));
            ctx.setFont(getFont());
            FontMetrics m=ctx.getFontMetrics();
            ctx.drawString(getAccessibleContext().getAccessibleName(),getInsets().left+2,
                           (getHeight()-m.getHeight())/2+m.getAscent());
            ctx.dispose();
        }
    };
    final JComboBox<Reader.SearchEngine> engines=new JComboBox<>(Reader.SearchEngine.values());
    final Preferences settings;
    final ArrayList<Reader.Tab> tabs=new ArrayList<>();
    final JButton back=button("Bakåt",()->move(-1)), forward=button("Framåt",()->move(1));
    final JButton list=button("Flikar",this::list);
    Reader.Tab tab;
    String documentURL;
    SwingWorker<Reader.Page,Void> job;
    long serial;

    JButton button(String name,Runnable action) {
        JButton b=button(name);
        b.addActionListener(e->action.run());
        return b;
    }
    JButton button(String name) {
        JButton b=new JButton(name){
            @Override protected void paintComponent(Graphics g){
                Graphics2D ctx=(Graphics2D)g.create();
                ctx.setRenderingHint(RenderingHints.KEY_ANTIALIASING,RenderingHints.VALUE_ANTIALIAS_ON);
                Color fill=getBackground();
                if(getModel().isPressed())fill=fill.darker();
                else if(getModel().isRollover())fill=fill.equals(green)?green.darker():new Color(0xd2e5df);
                ctx.setColor(isEnabled()?fill:paper);
                ctx.fillRoundRect(2,2,getWidth()-4,getHeight()-4,24,24);
                if(isFocusOwner()){
                    ctx.setStroke(new BasicStroke(2));ctx.setColor(ink);
                    ctx.drawRoundRect(1,1,getWidth()-3,getHeight()-3,26,26);
                }
                ctx.dispose();
                super.paintComponent(g);
            }
        };
        b.setUI(new javax.swing.plaf.basic.BasicButtonUI());
        b.setBackground(paper);b.setForeground(green);
        b.setContentAreaFilled(false);b.setOpaque(false);b.setRolloverEnabled(true);
        b.setBorder(new EmptyBorder(8,9,8,9));
        b.setFont(new Font("SansSerif",Font.PLAIN,13));

        return b;
    }
    void bind(String key,Runnable action) {
        root.getInputMap(JComponent.WHEN_IN_FOCUSED_WINDOW).put(KeyStroke.getKeyStroke(key),key);
        root.getActionMap().put(key,new AbstractAction(){public void actionPerformed(ActionEvent e){ action.run(); }});
    }
    Hive(){this(Preferences.userNodeForPackage(Hive.class));}
    Hive(Preferences preferences){
        settings=preferences;
        window.setDefaultCloseOperation(JFrame.EXIT_ON_CLOSE);
        window.setMinimumSize(new Dimension(620,430));
        window.setSize(1000,720);
        root.setBorder(new EmptyBorder(4,6,4,6));
        root.setBackground(paper); body.setBackground(paper);
        bar.setBackground(paper);bar.setBorder(new EmptyBorder(10,10,10,10));
        JPanel nav=new JPanel(); nav.setOpaque(false);
        nav.setLayout(new BoxLayout(nav,BoxLayout.X_AXIS));
        nav.add(back); nav.add(forward); nav.add(button("Ladda om",()->{tab.retry();show();}));
        nav.add(Box.createHorizontalGlue());
        nav.add(list); nav.add(button("Ny flik",this::newTab));
        nav.add(button("Stäng flik",this::close));
        JButton address=button("Webbadress",this::editAddress);
        address.setBackground(new Color(0xe4eeea));
        address.setToolTipText("Sök eller skriv en webbadress (Ctrl+L)");
        nav.add(address);
        root.add(nav,BorderLayout.NORTH);
        input.getAccessibleContext().setAccessibleName("Sök eller skriv en webbadress");
        input.setFont(new Font("SansSerif",Font.PLAIN,17));
        input.setOpaque(false);
        input.setBorder(new EmptyBorder(8,0,8,4));
        input.setForeground(ink);input.setCaretColor(green);
        input.setToolTipText("Sök eller skriv en webbadress (Ctrl+L)");
        input.addActionListener(e->submit());
        JPanel entry=searchBox(input,false);
        bar.add(entry);
        JButton go=button("Öppna",this::submit);
        go.setBorder(new EmptyBorder(12,21,12,21));
        go.setFont(new Font("SansSerif",Font.BOLD,14));
        input.getDocument().addDocumentListener(new javax.swing.event.DocumentListener(){
            void update(){go.setText(Reader.isQuery(input.getText())?"Sök":"Öppna");}
            public void changedUpdate(javax.swing.event.DocumentEvent e){update();}
            public void insertUpdate(javax.swing.event.DocumentEvent e){update();}
            public void removeUpdate(javax.swing.event.DocumentEvent e){update();}
        });
        JPanel settingsRow=new JPanel(new FlowLayout(FlowLayout.LEFT,4,0));
        settingsRow.setOpaque(false);
        JLabel label=new JLabel("Sökmotor ");
        label.setFont(new Font("SansSerif",Font.PLAIN,13));
        engines.setFont(new Font("SansSerif",Font.PLAIN,13));
        engines.setBackground(paper);engines.setForeground(ink);
        engines.setUI(new javax.swing.plaf.basic.BasicComboBoxUI(){
            @Override protected JButton createArrowButton(){
                JButton arrow=new JButton(){
                    @Override protected void paintComponent(Graphics g){
                        Graphics2D ctx=(Graphics2D)g.create();
                        ctx.setRenderingHint(RenderingHints.KEY_ANTIALIASING,RenderingHints.VALUE_ANTIALIAS_ON);
                        ctx.setColor(green);ctx.setStroke(new BasicStroke(1.6f));
                        int x=getWidth()/2,y=getHeight()/2;
                        ctx.drawPolyline(new int[]{x-4,x,x+4},new int[]{y-2,y+2,y-2},3);
                        ctx.dispose();
                    }
                };
                arrow.setFocusable(false);arrow.setOpaque(false);arrow.setBorder(null);
                return arrow;
            }
        });
        engines.setBorder(new EmptyBorder(3,5,3,2));
        label.setLabelFor(engines);label.setForeground(green);settingsRow.add(label);
        engines.setSelectedItem(Reader.SearchEngine.fromSetting(settings.get("searchEngine","")));
        engines.addActionListener(e->{
            settings.put("searchEngine",engines.getSelectedItem().toString());
            input.requestFocusInWindow();
        });
        settingsRow.add(engines);
        JPanel below=new JPanel(new BorderLayout());below.setOpaque(false);
        below.setBorder(new EmptyBorder(0,9,0,12));
        below.add(settingsRow,BorderLayout.WEST);
        JLabel shortcut=new JLabel("Ctrl + L");
        shortcut.setFont(new Font("SansSerif",Font.PLAIN,12));shortcut.setForeground(new Color(0x586660));
        below.add(shortcut,BorderLayout.EAST);
        bar.add(below,BorderLayout.SOUTH);
        go.setBackground(green); go.setForeground(Color.WHITE);
        entry.add(go,BorderLayout.EAST);
        JLayeredPane stage=new JLayeredPane(){
            @Override public void doLayout(){
                body.setBounds(0,0,getWidth(),getHeight());
                int width=Math.min(604,getWidth()-20), height=bar.getPreferredSize().height;
                bar.setBounds((getWidth()-width)/2,(getHeight()-height)/2,width,height);
            }
        };
        stage.add(body,JLayeredPane.DEFAULT_LAYER);
        stage.add(bar,JLayeredPane.PALETTE_LAYER);
        root.add(stage);
        bind("control L",this::editAddress);
        bind("ESCAPE",()->{if(!tab.current().isEmpty())bar.setVisible(false);});
        bind("control T",this::newTab); bind("control W",this::close);
        bind("alt LEFT",()->move(-1)); bind("alt RIGHT",()->move(1));
        window.setContentPane(root); window.setLocationRelativeTo(null);
        window.setVisible(true); newTab();
    }
    void editAddress(){
        input.setText(documentURL);bar.setVisible(true);
        input.requestFocusInWindow();input.selectAll();
    }
    void newTab(){tab=new Reader.Tab(); tabs.add(tab); show();}
    void close(){
        int i=tabs.indexOf(tab); tabs.remove(i);
        if(tabs.isEmpty()) newTab(); else {tab=tabs.get(Math.min(i,tabs.size()-1));show();}
    }
    void list(){
        JPopupMenu menu=new JPopupMenu();
        for(Reader.Tab t:tabs){
            String name=t.current().isEmpty()?"Ny flik":t.current();
            JMenuItem item=new JCheckBoxMenuItem(name.substring(0,Math.min(name.length(),80)),t==tab);
            item.addActionListener(e->{tab=t;show();}); menu.add(item);
        }
        menu.show(list,0,list.getHeight());
    }
    void move(int delta){ int n=tab.position+delta; if(n>=-1&&n<tab.history.size()){tab.position=n;show();} }
    void submit(){
        try{
            Reader.SearchEngine engine=(Reader.SearchEngine)engines.getSelectedItem();
            tab.submit(input.getText(),engine);show();
        }catch(IllegalArgumentException ex){
            input.requestFocusInWindow();input.selectAll();
            JOptionPane.showMessageDialog(window,"Skriv ett sökord eller en giltig HTTPS-adress, till exempel example.org.");
        }
    }
    void open(String address,boolean continuation){
        try {tab.follow(Reader.address(address),continuation);show();}
        catch(IllegalArgumentException ex){input.requestFocusInWindow();input.selectAll();JOptionPane.showMessageDialog(window,"Skriv en webbadress, till exempel example.org. Bara HTTPS stöds.");}
    }
    void display(JComponent view){
        body.removeAll();
        if(!tab.query().isEmpty()){
            JPanel options=new JPanel(new FlowLayout(FlowLayout.LEFT,0,0));options.setOpaque(false);
            options.add(button("Byt sökmotor",()->{
                input.setText(tab.query());bar.setVisible(true);bar.validate();
                engines.requestFocusInWindow();engines.showPopup();
            }));
            body.add(options,BorderLayout.NORTH);
        }
        body.add(view);body.revalidate();body.repaint();
    }
    void message(String title,String detail){
        JPanel p=new JPanel(new GridBagLayout()); p.setOpaque(false);
        JPanel card=new JPanel();card.setLayout(new BoxLayout(card,BoxLayout.Y_AXIS));card.setOpaque(false);
        JLabel brand=new JLabel("QUEEN’S HIVE     /     LÄSLÄGE");
        brand.setFont(new Font("Monospaced",Font.BOLD,13));brand.setForeground(new Color(0x874124));
        card.add(brand);card.add(Box.createVerticalStrut(12));
        JLabel h=new JLabel(title); h.setForeground(ink);h.setFont(new Font("Serif",Font.BOLD,38));card.add(h);
        card.add(Box.createVerticalStrut(10));
        JTextArea label=new JTextArea(detail);
        label.setOpaque(false);label.setEditable(false);label.setFocusable(false);
        label.setLineWrap(true);label.setWrapStyleWord(true);label.setForeground(ink);
        label.setFont(new Font("SansSerif",Font.PLAIN,16));
        label.setSize(445,Short.MAX_VALUE);label.setPreferredSize(new Dimension(445,label.getPreferredSize().height));
        label.setAlignmentX(Component.LEFT_ALIGNMENT);card.add(label);
        p.add(card);display(p);
    }
    void show(){
        long ticket=++serial;
        if(job!=null) job.cancel(true);
        String url=tab.current();
        documentURL=url;
        bar.setVisible(url.isEmpty());
        input.setText(url); back.setEnabled(tab.position>=0);forward.setEnabled(tab.position+1<tab.history.size());
        list.setText("Flikar ("+tabs.size()+")");
        window.setTitle("Queen’s Hive · Läsläge");
        if(url.isEmpty()){
            JPanel home=new JPanel(new GridBagLayout());home.setOpaque(false);
            JLabel title=new JLabel("Queen’s Hive",new Icon(){
                public int getIconWidth(){return 40;}
                public int getIconHeight(){return 40;}
                public void paintIcon(Component c,Graphics g,int x,int y){
                    Graphics2D ctx=(Graphics2D)g.create();
                    ctx.translate(x,y);
                    ctx.setRenderingHint(RenderingHints.KEY_ANTIALIASING,RenderingHints.VALUE_ANTIALIAS_ON);
                    ctx.setColor(green);
                    ctx.fillPolygon(new int[]{20,37,37,20,3,3},new int[]{0,10,30,40,30,10},6);
                    ctx.setColor(new Color(0xffda85));
                    ctx.fillPolygon(new int[]{9,16,20,24,31,27,13},new int[]{14,18,11,18,14,24,24},7);
                    ctx.fillRoundRect(13,26,14,2,2,2);
                    ctx.dispose();
                }
            },SwingConstants.CENTER);
            title.setIconTextGap(12);
            title.setFont(new Font("SansSerif",Font.BOLD,26));title.setForeground(ink);
            GridBagConstraints c=new GridBagConstraints();
            c.insets=new Insets(0,0,bar.getPreferredSize().height+92,0);
            home.add(title,c);
            display(home);
            input.requestFocusInWindow();return;
        }
        if(tab.refusal()!=null){message("Sidan kunde inte öppnas",tab.refusal());return;}
        message("Öppnar sidan…",URI.create(url).getHost());
        Reader.Request request=tab.request();
        job=new SwingWorker<>(){
            protected Reader.Page doInBackground() throws Exception {return Reader.load(url,request);}
            protected void done(){
                if(ticket!=serial)return;
                try{
                    render(get());
                }catch(Exception e){
                    if(e.getCause() instanceof Reader.AccessRefused refusal)tab.refuse(refusal);
                    message("Sidan kunde inte öppnas",tab.refusal()!=null ? tab.refusal() :
                        "Kontrollera adressen eller välj Ladda om. Läsläget stöder HTTPS och text.");
                }
            }
        };
        job.execute();
    }
    JPanel searchBox(JTextField field,boolean compact){
        JPanel entry=new JPanel(new BorderLayout(8,0)){
            @Override protected void paintComponent(Graphics g){
                Graphics2D ctx=(Graphics2D)g.create();
                ctx.setRenderingHint(RenderingHints.KEY_ANTIALIASING,RenderingHints.VALUE_ANTIALIAS_ON);
                ctx.setColor(Color.WHITE);
                ctx.fillRoundRect(2,2,getWidth()-4,getHeight()-4,32,32);
                ctx.setColor(field.isFocusOwner()?green:new Color(0x91a7a1));
                ctx.setStroke(new BasicStroke(field.isFocusOwner()?2:1));
                ctx.drawRoundRect(2,2,getWidth()-5,getHeight()-5,32,32);
                int y=getHeight()/2;
                ctx.setColor(green);ctx.setStroke(new BasicStroke(2,BasicStroke.CAP_ROUND,BasicStroke.JOIN_ROUND));
                ctx.drawOval(19,y-9,13,13);ctx.drawLine(31,y+3,36,y+8);
                ctx.dispose();
            }
        };
        entry.setOpaque(false);entry.setBorder(compact?new EmptyBorder(6,46,6,6):new EmptyBorder(7,46,7,7));
        field.addFocusListener(new FocusAdapter(){
            public void focusGained(FocusEvent e){entry.repaint();}
            public void focusLost(FocusEvent e){entry.repaint();}
        });
        entry.add(field);
        return entry;
    }
    // Keep the site form in the document flow. The reading surface takes
    // the viewport width and the form leaves the screen with the first line.
    static final class Article extends JPanel implements Scrollable {
        Article(JPanel form,JTextPane text) {
            super(new BorderLayout());
            setBackground(text.getBackground());
            add(form,BorderLayout.NORTH);
            add(text);
        }
        public Dimension getPreferredScrollableViewportSize(){return getPreferredSize();}
        public boolean getScrollableTracksViewportWidth(){return true;}
        public boolean getScrollableTracksViewportHeight(){return false;}
        public int getScrollableUnitIncrement(Rectangle view,int orientation,int direction){return 21;}
        public int getScrollableBlockIncrement(Rectangle view,int orientation,int direction){return Math.max(21,view.height-21);}
    }
    JPanel siteSearch(Reader.SiteSearch form){
        long ticket=serial;
        JPanel row=new JPanel(new BorderLayout(8,0));row.setBackground(paper);
        row.setBorder(new EmptyBorder(6,8,6,8));
        JLabel label=new JLabel(form.label);
        label.setFont(new Font("SansSerif",Font.PLAIN,14));
        label.setToolTipText(form.label);
        label.setPreferredSize(new Dimension(Math.min(label.getPreferredSize().width,240),label.getPreferredSize().height));
        label.setForeground(ink);row.add(label,BorderLayout.WEST);
        JTextField field=new JTextField();label.setLabelFor(field);
        field.getAccessibleContext().setAccessibleName(form.label);
        field.setFont(new Font("SansSerif",Font.PLAIN,16));
        field.setOpaque(false);field.setBorder(new EmptyBorder(4,0,4,0));
        field.setForeground(ink);field.setCaretColor(green);
        JPanel box=searchBox(field,true);row.add(box);
        Runnable submitSearch=()->{
            if(ticket!=serial || bar.isVisible() || !field.isShowing())return;
            try {tab.searchSite(form,field.getText());show();}
            catch(IllegalArgumentException invalid){
                JOptionPane.showMessageDialog(window,"Skriv ett sökord eller en kortare sökfras.");
                field.requestFocusInWindow();field.selectAll();
            }
        };
        field.addActionListener(e->submitSearch.run());
        JButton submit=button("Sök",submitSearch);
        submit.setBackground(green);submit.setForeground(Color.WHITE);
        submit.setBorder(new EmptyBorder(8,18,8,18));box.add(submit,BorderLayout.EAST);
        return row;
    }
    void insertRows(StyledDocument doc, int at, java.util.List<Reader.Row> rows) throws BadLocationException {
        for(Reader.Row row:rows){
            SimpleAttributeSet attrs=new SimpleAttributeSet();
            StyleConstants.setFontFamily(attrs,row.heading?"Serif":"SansSerif");
            StyleConstants.setFontSize(attrs,row.heading?26:17);StyleConstants.setBold(attrs,row.heading);
            StyleConstants.setForeground(attrs,row.link.isEmpty()?ink:green);
            if(!row.link.isEmpty()){StyleConstants.setUnderline(attrs,true);attrs.addAttribute("url",row.link);}
            doc.insertString(at,row.text,attrs);at+=row.text.length();
            doc.insertString(at,"\n\n",SimpleAttributeSet.EMPTY);at+=2;
        }
    }
    JPanel panelControls(JTextPane text,java.util.List<Reader.Row> panels) {
        long ticket=serial;
        JPanel row=new JPanel(new FlowLayout(FlowLayout.LEADING,0,0));row.setBackground(paper);
        JButton reveal=button("Visa sidans paneler");
        reveal.addActionListener(new ActionListener(){
            int inserted;
            public void actionPerformed(ActionEvent event){
                if(ticket!=serial || bar.isVisible() || !row.isShowing())return;
                StyledDocument doc=text.getStyledDocument();
                try {
                    if(inserted==0){
                        int before=doc.getLength();
                        insertRows(doc,0,panels);
                        inserted=doc.getLength()-before;
                    } else {
                        doc.remove(0,inserted);
                        inserted=0;
                    }
                    text.setCaretPosition(0);
                    reveal.setText(inserted==0?"Visa sidans paneler":"Dölj sidans paneler");
                } catch(BadLocationException ex){throw new IllegalStateException(ex);}
            }
        });
        row.add(reveal);
        return row;
    }
    void render(Reader.Page p) throws BadLocationException {
        documentURL=tab.loaded(p);
        if(!bar.isVisible())input.setText(documentURL);
        window.setTitle(URI.create(documentURL).getHost()+" · Queen’s Hive");
        if(p.rows.isEmpty() && p.panels.isEmpty() && !p.verification && p.siteSearch==null){message("Ingen läsbar text","Sidan kan kräva JavaScript.");return;}
        if(p.rows.size()==1 && p.rows.get(0).continuation){
            Reader.Row choice=p.rows.get(0);
            long ticket=serial;
            JPanel prompt=new JPanel(new GridBagLayout());prompt.setOpaque(false);
            JButton confirm=button(choice.text,()->{if(ticket==serial)open(choice.link,true);});
            confirm.setBackground(green);confirm.setForeground(Color.WHITE);
            confirm.setFont(new Font("SansSerif",Font.PLAIN,16));
            confirm.setBorder(new EmptyBorder(12,18,12,18));
            confirm.setToolTipText(choice.link);
            GridBagConstraints c=new GridBagConstraints();
            if(confirm.getPreferredSize().width>420){
                // Keep the entire destination visible even for a long hostname.
                JTextArea target=new JTextArea(choice.text);
                target.setLineWrap(true);target.setEditable(false);target.setOpaque(false);
                target.setFont(confirm.getFont());target.setForeground(ink);
                target.setSize(400,Short.MAX_VALUE);
                target.setPreferredSize(new Dimension(400,target.getPreferredSize().height));
                prompt.add(target,c);c.gridy=1;c.insets=new Insets(14,0,0,0);
                confirm.setText("Fortsätt");
                confirm.getAccessibleContext().setAccessibleName(choice.text);
            }
            prompt.add(confirm,c);display(prompt);
            return;
        }
        JTextPane text=new JTextPane(); text.setEditable(false);text.setBackground(paper);
        text.setMargin(new Insets(12,8,12,8));
        StyledDocument doc=text.getStyledDocument();
        if(p.verification) {
            SimpleAttributeSet notice=new SimpleAttributeSet();
            StyleConstants.setFontFamily(notice,"SansSerif");
            StyleConstants.setFontSize(notice,17);StyleConstants.setBold(notice,true);
            doc.insertString(0,tab.refusal()+"\n\n",notice);
        }
        insertRows(doc,doc.getLength(),p.rows);
        MouseAdapter links=new MouseAdapter(){
            String url(MouseEvent e){int i=text.viewToModel2D(e.getPoint());return (String)doc.getCharacterElement(i).getAttributes().getAttribute("url");}
            public void mouseMoved(MouseEvent e){String target=url(e);text.setToolTipText(target);text.setCursor(Cursor.getPredefinedCursor(target==null?Cursor.TEXT_CURSOR:Cursor.HAND_CURSOR));}
            public void mouseClicked(MouseEvent e){String target=url(e);if(target!=null&&SwingUtilities.isLeftMouseButton(e))open(target,false);}
        };
        text.addMouseListener(links);text.addMouseMotionListener(links);text.setCaretPosition(0);
        JPanel controls=p.siteSearch!=null && !p.verification ? siteSearch(p.siteSearch) : null;
        if(!p.verification && !p.panels.isEmpty()){
            JPanel reveal=panelControls(text,p.panels);
            if(controls==null)controls=reveal;
            else controls.add(reveal,BorderLayout.SOUTH);
        }
        JComponent article=controls==null ? text : new Article(controls,text);
        JScrollPane scroll=new JScrollPane(article);scroll.setBorder(null);
        scroll.getViewport().setBackground(paper);
        display(scroll);
    }
    public static void main(String[] args){ SwingUtilities.invokeLater(Hive::new); }
}
