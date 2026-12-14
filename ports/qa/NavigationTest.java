package io.tensetti.hive;

import javax.imageio.ImageIO;
import javax.swing.*;
import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.File;

public class NavigationTest {
    static JButton find(Container parent,String name) {
        for(Component child:parent.getComponents()){
            if(child instanceof JButton b && name.equals(b.getText())) return b;
            if(child instanceof Container c){
                JButton result=find(c,name);
                if(result!=null)return result;
            }
        }
        return null;
    }
    static void click(Hive app,String label){
        JButton b=find(app.root,label);
        if(b==null || !b.isShowing() || !b.isEnabled())throw new AssertionError(label);
        b.doClick(0);
    }
    static void capture(Hive app,String fileName) throws Exception {
        app.window.validate();
        for(String name:new String[]{"Bakåt","Framåt","Ladda om","Flikar (1)","Ny flik","Stäng flik","Öppna"}){
            JButton button=find(app.root,name);
            if(button==null
                || !new Rectangle(button.getParent().getSize()).contains(button.getBounds())
                || button.getVisibleRect().height<button.getHeight()) throw new AssertionError("Clipped: "+name);
        }
        JButton go=find(app.root,"Öppna");
        if(!"Sök eller skriv en webbadress".equals(app.input.getAccessibleContext().getAccessibleName())
            || !app.input.isShowing() || app.input.getVisibleRect().width<290 || app.input.getVisibleRect().height<30
            || !app.engines.isShowing() || app.engines.getVisibleRect().width<app.engines.getPreferredSize().width
            || !go.isShowing() || app.input.getParent()!=go.getParent() || app.input.getBounds().intersects(go.getBounds()))
            throw new AssertionError("Search controls inaccessible at "+app.root.getSize());
        snapshot(app,fileName);
    }
    static void snapshot(Hive app,String fileName) throws Exception {
        BufferedImage image=new BufferedImage(app.root.getWidth(),app.root.getHeight(),BufferedImage.TYPE_INT_RGB);
        Graphics2D g=image.createGraphics();
        app.root.printAll(g);g.dispose();
        ImageIO.write(image,"png",new File(fileName+".png"));
    }
    static JPanel searchBox(JScrollPane scroll) {
        if(scroll.getColumnHeader()!=null)throw new AssertionError("Search pinned above article");
        JPanel article=(JPanel)scroll.getViewport().getView();
        JPanel row=(JPanel)((BorderLayout)article.getLayout()).getLayoutComponent(BorderLayout.NORTH);
        return (JPanel)((BorderLayout)row.getLayout()).getLayoutComponent(BorderLayout.CENTER);
    }
    static void panels(Hive app) throws Exception {
        String root="https://kommun.invalid/";
        app.tab.visit(root);
        Reader.Page page=Reader.parse("<form action='/sok'><input type=search name=q></form>"+
            "<div popover><a href='/en'>English</a></div><h1>Bibliotek</h1>",root);
        var oldJob=app.job;
        app.render(page);app.window.validate();
        JScrollPane scroll=(JScrollPane)((BorderLayout)app.body.getLayout()).getLayoutComponent(BorderLayout.CENTER);
        JPanel row=searchBox(scroll);
        JTextField field=(JTextField)((BorderLayout)row.getLayout()).getLayoutComponent(BorderLayout.CENTER);
        field.setText("bygglov");
        JPanel article=(JPanel)scroll.getViewport().getView();
        JTextPane text=(JTextPane)((BorderLayout)article.getLayout()).getLayoutComponent(BorderLayout.CENTER);
        if(!text.getText().contains("Bibliotek") || text.getText().contains("English"))
            throw new AssertionError("Closed panel covers article");
        JButton reveal=find(app.root,"Visa sidans paneler");
        if(reveal==null || !reveal.isShowing())throw new AssertionError("Missing disclosure");
        snapshot(app,"panels-closed");
        click(app,"Visa sidans paneler");app.window.validate();
        int at=text.getText().indexOf("English");
        if(at<0 || !"https://kommun.invalid/en".equals(text.getStyledDocument().getCharacterElement(at)
                .getAttributes().getAttribute("url")))throw new AssertionError("Missing panel link");
        snapshot(app,"panels-open");
        click(app,"Dölj sidans paneler");app.window.validate();
        if(text.getText().contains("English") || !text.getText().contains("Bibliotek") ||
           !"bygglov".equals(field.getText()) || app.job!=oldJob || !app.tab.current().equals(root))
            throw new AssertionError("Panel toggle changed the search or navigated");
        app.render(Reader.parse("<p>Ny sida</p>",root));app.window.validate();
        reveal.doClick(0);
        if(find(app.root,"Visa sidans paneler")!=null || app.job!=oldJob)
            throw new AssertionError("Stale panel appeared on another page");
    }
    static void searchSite(Hive app) throws Exception {
        String root="https://kommun.invalid/";
        app.tab.visit(root);
        Reader.Page page=Reader.parse("<form action='/sok'><input type=search name=q value=secret><button>Sök</button></form>"+
            "<h1>Bibliotek</h1><p>Här hittar du information om kommunens bibliotek.</p><a href='/tider'>Öppettider</a>",root);
        var oldJob=app.job;
        app.render(page);app.window.validate();
        JScrollPane scroll=(JScrollPane)((BorderLayout)app.body.getLayout()).getLayoutComponent(BorderLayout.CENTER);
        JPanel row=searchBox(scroll);
        JTextField field=(JTextField)((BorderLayout)row.getLayout()).getLayoutComponent(BorderLayout.CENTER);
        JButton submit=find(row,"Sök");
        if(!"Sök på kommun.invalid".equals(field.getAccessibleContext().getAccessibleName()) ||
            !field.getText().isEmpty() || field.getVisibleRect().width<175 || field.getVisibleRect().height<24 ||
            !submit.isShowing() || submit.getVisibleRect().width<submit.getPreferredSize().width ||
            app.input.isShowing()) throw new AssertionError("Inaccessible site search");
        field.setText("öppna bibliotek");
        if(app.job!=oldJob || !app.tab.current().equals(root))throw new AssertionError("Premature site search");
        snapshot(app,"site-search");
        click(app,"Sök");
        if(!app.tab.current().equals("https://kommun.invalid/sok?q=%C3%B6ppna+bibliotek") ||
            find(app.body,"Byt sökmotor")!=null || app.input.isShowing())throw new AssertionError("Wrong site destination");
        click(app,"Bakåt");
        if(!app.tab.current().equals(root))throw new AssertionError("Back from site search");
        oldJob=app.job;
        field.postActionEvent();
        if(app.job!=oldJob || !app.tab.current().equals(root))throw new AssertionError("Stale field");
        Reader.Page longPage=Reader.parse("<form action='/sok'><input type=search name=q></form>"+
                "<p>Fortsätt läsa i den här långa artikeln med många rader.</p>".repeat(60),root);
        app.render(longPage);app.window.validate();
        scroll=(JScrollPane)((BorderLayout)app.body.getLayout()).getLayoutComponent(BorderLayout.CENTER);
        row=searchBox(scroll);
        field=(JTextField)((BorderLayout)row.getLayout()).getLayoutComponent(BorderLayout.CENTER);
        JViewport view=scroll.getViewport();
        if(view.getViewSize().width!=view.getExtentSize().width || view.getViewSize().height<=view.getHeight())
            throw new AssertionError("Article does not use viewport width or cannot scroll");
        view.setViewPosition(new Point(0,170));
        if(!field.getVisibleRect().isEmpty())throw new AssertionError("Search consumes space on scroll");
        view.setViewPosition(new Point(0,0));
        if(field.getVisibleRect().isEmpty())throw new AssertionError("Search missing at top");
        field.setText("bygglov");field.postActionEvent();
        if(!app.tab.current().equals("https://kommun.invalid/sok?q=bygglov"))throw new AssertionError("Return in site search");
    }
    public static void main(String[] args)throws Exception{
        SwingUtilities.invokeAndWait(()->{
            var isolated=java.util.prefs.Preferences.userNodeForPackage(Hive.class).node("test-"+java.util.UUID.randomUUID());
            Hive app=new Hive(isolated);
            try{
                capture(app,"start");
                if(app.engines.getSelectedItem()!=Reader.SearchEngine.Mojeek)throw new AssertionError("Default search");
                app.input.setText("röda hus");
                app.engines.setSelectedItem(Reader.SearchEngine.Qwant);
                if(!app.settings.get("searchEngine","").equals("Qwant") || !app.tab.current().isEmpty())throw new AssertionError("Preference leaked a search");
                click(app,"Sök");
                if(!app.tab.current().equals("https://www.qwant.com/?q=r%C3%B6da%20hus") || app.engines.isShowing())throw new AssertionError("Search");
                click(app,"Byt sökmotor");
                if(!app.input.getText().equals("röda hus"))throw new AssertionError("Previous query");
                app.engines.hidePopup();
                click(app,"Bakåt");
                app.engines.setSelectedItem(Reader.SearchEngine.Mojeek);
                app.input.setText("example.org");
                click(app,"Öppna");
                if(!app.tab.current().equals("https://example.org"))throw new AssertionError("URL");
                if(app.input.isShowing())throw new AssertionError("Address remains visible");
                click(app,"Webbadress");
                if(!app.input.isShowing())throw new AssertionError("Missing address field");
                click(app,"Ny flik");
                if(app.tabs.size()!=2 || !app.input.getText().isEmpty())throw new AssertionError("New tab");
                click(app,"Stäng flik");
                if(!app.input.getText().equals("https://example.org"))throw new AssertionError("History");
                click(app,"Bakåt");click(app,"Framåt");click(app,"Bakåt");
                app.window.setSize(620,430);
                capture(app,"small");
                app.input.setText("25% av 360 kronor");
                app.input.postActionEvent();
                if(!app.tab.current().equals("https://www.mojeek.com/search?q=25%25%20av%20360%20kronor")
                    || app.input.isShowing() || app.engines.isShowing())throw new AssertionError("Search with Enter");
                String results=app.tab.current();
                try { Reader.checkStatus(429); throw new AssertionError("Expected HTTP 429"); }
                catch(Reader.AccessRefused refusal){app.tab.refuse(refusal);}
                var lastRequest=app.job;
                app.show();
                app.window.validate();
                if(app.job!=lastRequest || app.tab.refusal()==null)throw new AssertionError("Automatic retry");
                click(app,"Byt sökmotor");
                app.engines.setSelectedItem(Reader.SearchEngine.DuckDuckGo);
                app.engines.hidePopup();
                if(!app.input.getText().equals("25% av 360 kronor") || !app.tab.current().equals(results)
                    || app.job!=lastRequest || app.tab.refusal()==null) throw new AssertionError("Unconfirmed search");
                click(app,"Ladda om");
                if(app.job==lastRequest || app.tab.refusal()!=null || !app.tab.current().equals(results))
                    throw new AssertionError("Explicit reload must use the original address");
                app.tab.visit("https://search.invalid/link");
                Reader.Page intermediate=Reader.parse("<noscript><meta http-equiv=refresh content='0;URL=https://example.org/books'></noscript>",
                        app.tab.current(),java.util.List.of("default-src 'none'"));
                app.render(intermediate);
                app.window.validate();
                if(!app.tab.current().equals("https://search.invalid/link"))throw new AssertionError("Unconfirmed navigation");
                click(app,"Fortsätt till example.org");
                if(!app.tab.current().equals("https://example.org/books"))throw new AssertionError("Destination");
                click(app,"Bakåt");
                if(!app.tab.current().equals(results) || !app.tab.query().equals("25% av 360 kronor"))
                    throw new AssertionError("Back should restore the original search");
                Reader.Page challenge=Reader.checkedPage(Reader.parse(
                    "<title>CAPTCHA</title><p>Verify you are human</p>","https://verify.test/?token=private"),200,true);
                app.render(challenge);
                app.window.validate();
                JScrollPane scroll=(JScrollPane)((BorderLayout)app.body.getLayout()).getLayoutComponent(BorderLayout.CENTER);
                String visible=((JTextPane)scroll.getViewport().getView()).getText();
                if(!visible.contains("verifiering") || !visible.contains("Verify you are human"))
                    throw new AssertionError("Missing verification guidance");
                lastRequest=app.job;
                click(app,"Webbadress");
                if(!app.input.getText().equals(challenge.url) || !app.tab.current().equals(results)
                    || app.tab.history.contains(challenge.url) || app.job!=lastRequest)
                    throw new AssertionError("Wrong displayed address or saved verification URL");
                click(app,"Byt sökmotor");
                app.engines.hidePopup();
                if(!app.input.getText().equals("25% av 360 kronor") || app.job!=lastRequest)
                    throw new AssertionError("Verification address replaced the query");
                click(app,"Bakåt");
                if(!app.input.isShowing())throw new AssertionError("Home after search");
                click(app,"Framåt");
                if(app.job!=lastRequest || app.tab.refusal()==null || !app.tab.current().equals(results))
                    throw new AssertionError("Forward repeated a verification request");
                click(app,"Webbadress");
                if(!app.input.getText().equals(results) || app.job!=lastRequest)
                    throw new AssertionError("Verification address outlived the rendered document");
                app.tab.visit("https://help.test/");
                app.tab.refuse(new Reader.AccessRefused("Offline"));
                app.show();
                click(app,"Bakåt");
                if(app.job!=lastRequest || app.tab.refusal()==null || !app.tab.current().equals(results))
                    throw new AssertionError("Back repeated a verification request");
                panels(app);
                searchSite(app);
            }catch(Exception e){throw new RuntimeException(e);}
            finally{
                app.window.dispose();
                try{isolated.removeNode();}catch(java.util.prefs.BackingStoreException error){throw new RuntimeException(error);}
            }
        });
        System.exit(0);
    }
}
