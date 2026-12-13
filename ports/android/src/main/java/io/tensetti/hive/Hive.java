package io.tensetti.hive;

import android.app.*;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.text.InputType;
import android.view.*;
import android.view.inputmethod.*;
import android.widget.*;
import java.util.ArrayList;
import java.util.concurrent.*;

public final class Hive extends Activity {
    private static final int PAPER=0xfffafaf9,INK=0xff24211e,GREEN=0xff075952;
    final ArrayList<Reader.Tab> tabs=new ArrayList<>();
    final ExecutorService pool=Executors.newFixedThreadPool(3);
    Reader.Tab tab;
    Future<?> job;
    long serial;
    LinearLayout body,bar;
    ScrollView scroll;
    EditText input;
    Button back,forward,list;

    int dp(int n){return Math.round(n*getResources().getDisplayMetrics().density);}
    LinearLayout stack(boolean row){
        LinearLayout l=new LinearLayout(this);
        l.setOrientation(row?LinearLayout.HORIZONTAL:LinearLayout.VERTICAL);
        l.setGravity(Gravity.CENTER_VERTICAL);return l;
    }
    Button button(String name,boolean primary,Runnable action){
        Button b=new Button(this);
        b.setText(name);b.setAllCaps(false);b.setTextSize(15);
        b.setMinWidth(0);b.setMinimumWidth(0);b.setMinHeight(dp(48));b.setMinimumHeight(dp(48));
        b.setPadding(dp(8),dp(10),dp(8),dp(10));
        b.setTextColor(primary?Color.WHITE:GREEN);
        GradientDrawable bg=new GradientDrawable();bg.setCornerRadius(dp(24));bg.setColor(primary?GREEN:0xffe1eeea);
        b.setBackground(new android.graphics.drawable.RippleDrawable(android.content.res.ColorStateList.valueOf(0x33777777),bg,null));
        b.setOnClickListener(v->action.run());return b;
    }
    void text(String label,int size){
        TextView t=new TextView(this);t.setText(label);t.setTextColor(INK);t.setTextSize(size);
        t.setTextIsSelectable(true);t.setPadding(0,dp(9),0,dp(9));
        if(size>20){t.setTypeface(Typeface.SERIF,Typeface.BOLD);t.setAccessibilityHeading(true);}
        body.addView(t);
    }
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        LinearLayout root=stack(false);root.setBackgroundColor(PAPER);
        root.setOnApplyWindowInsetsListener((v,i)->{
            v.setPadding(dp(12)+i.getSystemWindowInsetLeft(),dp(12)+i.getSystemWindowInsetTop(),
                dp(12)+i.getSystemWindowInsetRight(),dp(12)+i.getSystemWindowInsetBottom());return i;
        });
        bar=stack(true);bar.setBackgroundColor(PAPER); input=new EditText(this);
        input.setHint("Webbadress");input.setTextSize(17);input.setSingleLine(true);input.setSelectAllOnFocus(true);
        input.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_URI);
        input.setImeOptions(EditorInfo.IME_ACTION_GO);input.setMinHeight(dp(48));
        input.setOnEditorActionListener((v,i,e)->{open(input.getText().toString());return true;});
        bar.addView(input,new LinearLayout.LayoutParams(0,-2,1));
        bar.addView(button("Öppna",true,()->open(input.getText().toString())));
        scroll=new ScrollView(this);body=stack(false);body.setPadding(0,dp(8),0,dp(10));scroll.addView(body);
        FrameLayout stage=new FrameLayout(this);
        stage.addView(scroll);
        stage.addView(bar,new FrameLayout.LayoutParams(-1,-2,Gravity.CENTER));
        root.addView(stage,new LinearLayout.LayoutParams(-1,0,1));
        LinearLayout nav=stack(true);
        back=button("Bakåt",false,()->move(-1));forward=button("Framåt",false,()->move(1));
        list=button("Flikar",false,this::list);
        for(Button b:new Button[]{back,forward,button("Adress",false,()->{
            input.setText(tab.current());bar.setVisibility(View.VISIBLE);input.requestFocus();input.selectAll();
            getSystemService(InputMethodManager.class).showSoftInput(input,InputMethodManager.SHOW_IMPLICIT);
        }),list}){
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,-2,1);
            lp.setMargins(dp(2),0,dp(2),0);nav.addView(b,lp);
        }
        root.addView(nav);setContentView(root);newTab();
    }
    void newTab(){tab=new Reader.Tab();tabs.add(tab);show();}
    void list(){
        String[] labels=new String[tabs.size()];
        for(int i=0;i<tabs.size();i++)labels[i]=tabs.get(i).current().isEmpty()?"Ny flik":tabs.get(i).current();
        new AlertDialog.Builder(this).setTitle("Öppna flikar").setSingleChoiceItems(labels,tabs.indexOf(tab),(d,i)->{
            d.dismiss();tab=tabs.get(i);show();
        }).setNegativeButton("Stäng aktuell flik",(d,i)->{
            int n=tabs.indexOf(tab);tabs.remove(n);
            if(tabs.isEmpty())newTab();else{tab=tabs.get(Math.min(n,tabs.size()-1));show();}
        }).setPositiveButton("Ny flik",(d,i)->newTab()).show();
    }
    void move(int delta){int n=tab.position+delta;if(n>=-1&&n<tab.history.size()){tab.position=n;show();}}
    void open(String s){
        try{tab.visit(Reader.address(s));show();}
        catch(IllegalArgumentException ex){input.setError("Skriv en webbadress, till exempel example.org. Bara HTTPS stöds.");}
    }
    void show(){
        long ticket=++serial;
        if(job!=null)job.cancel(true);
        String url=tab.current();input.setText(url);input.clearFocus();
        getSystemService(InputMethodManager.class).hideSoftInputFromWindow(input.getWindowToken(),0);
        back.setEnabled(tab.position>=0);forward.setEnabled(tab.position+1<tab.history.size());
        for(Button b:new Button[]{back,forward})b.setAlpha(b.isEnabled()?1f:0.45f);
        list.setText("Flikar ("+tabs.size()+")");
        body.removeAllViews();scroll.scrollTo(0,0);
        bar.setVisibility(url.isEmpty()?View.VISIBLE:View.GONE);
        if(url.isEmpty()){
            text("Queen’s Hive",24);
            text("Skriv en webbadress i mitten, till exempel example.org.",18);
            text("Läsläget visar text och länkar. Bilder, formulär och JavaScript stöds ännu inte.",15);return;
        }
        text("Öppnar sidan…",20);
        job=pool.submit(()->{
            try{
                Reader.Page p=Reader.load(url);
                runOnUiThread(()->{
                    if(ticket!=serial)return;
                    tab.history.set(tab.position,p.url);if(!input.hasFocus())input.setText(p.url);body.removeAllViews();
                    if(p.rows.isEmpty())text("Ingen läsbar text. Sidan kan kräva JavaScript.",18);
                    for(Reader.Row row:p.rows){
                        if(row.link.isEmpty())text(row.text,row.heading?25:17);
                        else{
                            Button b=button(row.text,false,()->open(row.link));
                            b.setGravity(Gravity.START|Gravity.CENTER_VERTICAL);b.setTooltipText(row.link);
                            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.bottomMargin=dp(6);
                            body.addView(b,lp);
                        }
                    }
                    body.addView(button("Ladda om sidan",false,this::show));
                });
            }catch(Exception e){runOnUiThread(()->{
                if(ticket!=serial)return;
                body.removeAllViews();text("Sidan kunde inte öppnas",26);
                text("Kontrollera adressen. Läsläget stöder HTTPS och textsidor upp till 2 MB.",17);
                body.addView(button("Försök igen",true,this::show));
            });}
        });
    }
    @Override public void onBackPressed(){if(bar.isShown()&&!tab.current().isEmpty())bar.setVisibility(View.GONE);else if(tab.position>=0)move(-1);else super.onBackPressed();}
    @Override protected void onDestroy(){serial++;pool.shutdownNow();super.onDestroy();}
}
