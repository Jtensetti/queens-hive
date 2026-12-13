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
    final JPanel root=new JPanel(new BorderLayout(8,8));
    final JPanel body=new JPanel(new BorderLayout());
    final JPanel bar=new JPanel(new BorderLayout(8,6));
    final JTextField input=new JTextField();
    final JComboBox<Reader.SearchEngine> engines=new JComboBox<>(Reader.SearchEngine.values());
    final Preferences settings;
    final ArrayList<Reader.Tab> tabs=new ArrayList<>();
    final JButton back=button("Bakåt",()->move(-1)), forward=button("Framåt",()->move(1));
    final JButton list=button("Flikar",this::list);
    Reader.Tab tab;
    SwingWorker<Reader.Page,Void> job;
    long serial;

    JButton button(String name,Runnable action) {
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
        b.setBackground(new Color(0xe4eeea));b.setForeground(green);
        b.setContentAreaFilled(false);b.setOpaque(false);b.setRolloverEnabled(true);
        b.setBorder(new EmptyBorder(8,7,8,7));
        b.setFont(new Font("SansSerif",Font.PLAIN,14));

        b.addActionListener(e->action.run());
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
        JPanel nav=new JPanel(new FlowLayout(FlowLayout.LEFT,2,0)); nav.setOpaque(false);
        nav.add(back); nav.add(forward); nav.add(button("Ladda om",this::show));
        nav.add(list); nav.add(button("Ny flik",this::newTab));
        nav.add(button("Stäng flik",this::close));
        nav.add(button("Webbadress",this::editAddress));
        root.add(nav,BorderLayout.NORTH);
        input.getAccessibleContext().setAccessibleName("Sök eller skriv en webbadress");
        input.setFont(new Font("SansSerif",Font.PLAIN,17));
        input.setBorder(BorderFactory.createCompoundBorder(BorderFactory.createLineBorder(new Color(0x9aaca7)),new EmptyBorder(9,12,9,12)));
        input.setToolTipText("Sök eller skriv en webbadress (Ctrl+L)");
        input.addActionListener(e->submit());
        bar.add(input);
        JButton go=button("Öppna",this::submit);
        input.getDocument().addDocumentListener(new javax.swing.event.DocumentListener(){
            void update(){go.setText(Reader.isQuery(input.getText())?"Sök":"Öppna");}
            public void changedUpdate(javax.swing.event.DocumentEvent e){update();}
            public void insertUpdate(javax.swing.event.DocumentEvent e){update();}
            public void removeUpdate(javax.swing.event.DocumentEvent e){update();}
        });
        JPanel settingsRow=new JPanel(new FlowLayout(FlowLayout.LEFT,4,0));
        settingsRow.setOpaque(false);
        JLabel label=new JLabel("Sökmotor");
        label.setLabelFor(engines);label.setForeground(green);settingsRow.add(label);
        engines.setSelectedItem(Reader.SearchEngine.fromSetting(settings.get("searchEngine","")));
        engines.addActionListener(e->{
            settings.put("searchEngine",engines.getSelectedItem().toString());
            input.requestFocusInWindow();
        });
        settingsRow.add(engines);
        bar.add(settingsRow,BorderLayout.SOUTH);
        go.setBackground(green); go.setForeground(Color.WHITE);
        bar.add(go,BorderLayout.EAST);
        JLayeredPane stage=new JLayeredPane(){
            @Override public void doLayout(){
                body.setBounds(0,0,getWidth(),getHeight());
                int width=Math.min(540,getWidth()-20), height=bar.getPreferredSize().height;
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
        input.setText(tab.current());bar.setVisible(true);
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
    void open(String address){
        try {tab.visit(Reader.address(address));show();}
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
        bar.setVisible(url.isEmpty());
        input.setText(url); back.setEnabled(tab.position>=0);forward.setEnabled(tab.position+1<tab.history.size());
        list.setText("Flikar ("+tabs.size()+")");
        window.setTitle("Queen’s Hive · Läsläge");
        if(url.isEmpty()){
            JPanel home=new JPanel(new GridBagLayout());home.setOpaque(false);
            JLabel title=new JLabel("Queen’s Hive");
            title.setFont(new Font("SansSerif",Font.BOLD,24));title.setForeground(ink);
            GridBagConstraints c=new GridBagConstraints();c.gridy=0;c.insets=new Insets(0,0,146,0);
            home.add(title,c);c.gridy=1;c.insets=new Insets(0,0,0,0);
            home.add(new JLabel("Sök eller skriv en webbadress   ·   Ctrl + L"),c);
            display(home);
            input.requestFocusInWindow();return;
        }
        message("Öppnar sidan…",URI.create(url).getHost());
        job=new SwingWorker<>(){
            protected Reader.Page doInBackground() throws Exception {return Reader.load(url);}
            protected void done(){
                if(ticket!=serial)return;
                try{
                    Reader.Page page=get();
                    tab.history.set(tab.position,page.url);if(!bar.isVisible())input.setText(page.url);
                    window.setTitle(URI.create(page.url).getHost()+" · Queen’s Hive");
                    render(page);
                }catch(Exception e){message("Sidan kunde inte öppnas","Kontrollera adressen eller välj Ladda om. Läsläget stöder HTTPS och text.");}
            }
        };
        job.execute();
    }
    void render(Reader.Page p) throws BadLocationException {
        if(p.rows.isEmpty()){message("Ingen läsbar text","Sidan kan kräva JavaScript.");return;}
        JTextPane text=new JTextPane(); text.setEditable(false);text.setBackground(paper);
        text.setMargin(new Insets(12,8,12,8));
        StyledDocument doc=text.getStyledDocument();
        for(Reader.Row row:p.rows){
            SimpleAttributeSet attrs=new SimpleAttributeSet();
            StyleConstants.setFontFamily(attrs,row.heading?"Serif":"SansSerif");
            StyleConstants.setFontSize(attrs,row.heading?26:17);StyleConstants.setBold(attrs,row.heading);
            StyleConstants.setForeground(attrs,row.link.isEmpty()?ink:green);
            if(!row.link.isEmpty()){StyleConstants.setUnderline(attrs,true);attrs.addAttribute("url",row.link);}
            doc.insertString(doc.getLength(),row.text,attrs);doc.insertString(doc.getLength(),"\n\n",SimpleAttributeSet.EMPTY);
        }
        MouseAdapter links=new MouseAdapter(){
            String url(MouseEvent e){int i=text.viewToModel2D(e.getPoint());return (String)doc.getCharacterElement(i).getAttributes().getAttribute("url");}
            public void mouseMoved(MouseEvent e){String target=url(e);text.setToolTipText(target);text.setCursor(Cursor.getPredefinedCursor(target==null?Cursor.TEXT_CURSOR:Cursor.HAND_CURSOR));}
            public void mouseClicked(MouseEvent e){String target=url(e);if(target!=null&&SwingUtilities.isLeftMouseButton(e))open(target);}
        };
        text.addMouseListener(links);text.addMouseMotionListener(links);text.setCaretPosition(0);
        JScrollPane scroll=new JScrollPane(text);scroll.setBorder(null);display(scroll);
    }
    public static void main(String[] args){ SwingUtilities.invokeLater(Hive::new); }
}
