package io.tensetti.hive;

import javax.swing.*;
import javax.swing.border.EmptyBorder;
import javax.swing.text.*;
import java.awt.*;
import java.awt.event.*;
import java.net.URI;
import java.util.ArrayList;

public final class Hive {
    final Color paper=new Color(0xf7f4ed), ink=new Color(0x24211e), green=new Color(0x075952);
    final JFrame window=new JFrame("Queen’s Hive");
    final JPanel root=new JPanel(new BorderLayout(8,8));
    final JPanel body=new JPanel(new BorderLayout());
    final JTextField input=new JTextField();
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
        b.setBorder(new EmptyBorder(11,10,11,10));
        b.setFont(new Font("SansSerif",Font.BOLD,14));

        b.addActionListener(e->action.run());
        return b;
    }
    void bind(String key,Runnable action) {
        root.getInputMap(JComponent.WHEN_IN_FOCUSED_WINDOW).put(KeyStroke.getKeyStroke(key),key);
        root.getActionMap().put(key,new AbstractAction(){public void actionPerformed(ActionEvent e){ action.run(); }});
    }
    Hive(){
        window.setDefaultCloseOperation(JFrame.EXIT_ON_CLOSE);
        window.setMinimumSize(new Dimension(620,430));
        window.setSize(1000,720);
        root.setBorder(new EmptyBorder(12,16,12,16));
        root.setBackground(paper); body.setBackground(paper);
        JPanel bar=new JPanel(new BorderLayout(8,6)); bar.setOpaque(false);
        JPanel nav=new JPanel(new FlowLayout(FlowLayout.LEFT,2,0)); nav.setOpaque(false);
        nav.add(back); nav.add(forward); nav.add(button("Ladda om",this::show));
        nav.add(list); nav.add(button("Ny flik",this::newTab));
        nav.add(button("Stäng flik",this::close));
        bar.add(nav,BorderLayout.NORTH);
        input.getAccessibleContext().setAccessibleName("Webbadress");
        input.setFont(new Font("SansSerif",Font.PLAIN,17));
        input.setBorder(BorderFactory.createCompoundBorder(BorderFactory.createLineBorder(new Color(0x9aaca7)),new EmptyBorder(9,12,9,12)));
        input.setToolTipText("Webbadress (Ctrl+L)");
        input.addActionListener(e->open(input.getText()));
        bar.add(input);
        JButton go=button("Öppna",()->open(input.getText()));
        go.setBackground(green); go.setForeground(Color.WHITE);
        bar.add(go,BorderLayout.EAST);
        root.add(bar,BorderLayout.NORTH); root.add(body);
        bind("control L",()->{input.requestFocusInWindow();input.selectAll();});
        bind("control T",this::newTab); bind("control W",this::close);
        bind("alt LEFT",()->move(-1)); bind("alt RIGHT",()->move(1));
        window.setContentPane(root); window.setLocationRelativeTo(null);
        window.setVisible(true); newTab();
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
    void open(String address){
        try {tab.visit(Reader.address(address));show();}
        catch(IllegalArgumentException ex){input.requestFocusInWindow();input.selectAll();JOptionPane.showMessageDialog(window,"Skriv en webbadress, till exempel example.org. Bara HTTPS stöds.");}
    }
    void display(JComponent view){body.removeAll();body.add(view);body.revalidate();body.repaint();}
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
        input.setText(url); back.setEnabled(tab.position>=0);forward.setEnabled(tab.position+1<tab.history.size());
        list.setText("Flikar ("+tabs.size()+")");
        window.setTitle("Queen’s Hive · Läsläge");
        if(url.isEmpty()){
            message("Öppna en webbsida","Skriv en webbadress i fältet ovan, till exempel example.org.");
            input.requestFocusInWindow();return;
        }
        message("Öppnar sidan…",URI.create(url).getHost());
        job=new SwingWorker<>(){
            protected Reader.Page doInBackground() throws Exception {return Reader.load(url);}
            protected void done(){
                if(ticket!=serial)return;
                try{
                    Reader.Page page=get();
                    tab.history.set(tab.position,page.url);input.setText(page.url);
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
        text.setMargin(new Insets(30,48,30,48));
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
