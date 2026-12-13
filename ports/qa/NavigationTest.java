package io.tensetti.hive;

import javax.imageio.ImageIO;
import javax.swing.*;
import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.File;

public class NavigationTest {
    static JButton find(Container parent,String name) {
        for(Component child:parent.getComponents()){
            if(child instanceof JButton b && b.getText().equals(name)) return b;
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
        BufferedImage image=new BufferedImage(app.root.getWidth(),app.root.getHeight(),BufferedImage.TYPE_INT_RGB);
        Graphics2D g=image.createGraphics();
        app.root.printAll(g);g.dispose();
        ImageIO.write(image,"png",new File(fileName+".png"));
    }
    public static void main(String[] args)throws Exception{
        SwingUtilities.invokeAndWait(()->{
            Hive app=new Hive();
            try{
                capture(app,"start");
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
            }catch(Exception e){throw new RuntimeException(e);}
            finally{app.window.dispose();}
        });
        System.exit(0);
    }
}
