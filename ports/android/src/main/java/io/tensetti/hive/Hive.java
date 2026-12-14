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
    String documentURL;
    Future<?> job;
    long serial;
    LinearLayout body,bar;
    ScrollView scroll;
    EditText input;
    Button back,forward,list,choose,go;
    Reader.SearchEngine engine;

    int dp(int n){return Math.round(n*getResources().getDisplayMetrics().density);}
    LinearLayout stack(boolean row){
        LinearLayout l=new LinearLayout(this);
        l.setOrientation(row?LinearLayout.HORIZONTAL:LinearLayout.VERTICAL);
        l.setGravity(Gravity.CENTER_VERTICAL);return l;
    }
    Button button(String name,boolean primary,Runnable action){
        Button b=button(name,primary);
        b.setOnClickListener(v->action.run());
        return b;
    }
    Button button(String name,boolean primary){
        Button b=new Button(this);
        b.setText(name);b.setAllCaps(false);b.setTextSize(15);
        b.setMinWidth(0);b.setMinimumWidth(0);b.setMinHeight(dp(48));b.setMinimumHeight(dp(48));
        b.setPadding(dp(8),dp(10),dp(8),dp(10));
        b.setTextColor(primary?Color.WHITE:GREEN);
        GradientDrawable bg=new GradientDrawable();bg.setCornerRadius(dp(24));bg.setColor(primary?GREEN:0xffe1eeea);
        b.setBackground(new android.graphics.drawable.RippleDrawable(android.content.res.ColorStateList.valueOf(0x33777777),bg,null));
        return b;
    }
    void text(String label,int size){text(body,label,size);}
    void text(LinearLayout parent,String label,int size){
        TextView t=new TextView(this);t.setText(label);t.setTextColor(INK);t.setTextSize(size);
        t.setTextIsSelectable(true);t.setPadding(0,dp(9),0,dp(9));
        if(size>20){t.setTypeface(Typeface.SERIF,Typeface.BOLD);t.setAccessibilityHeading(true);}
        parent.addView(t);
    }
    void addRows(LinearLayout parent,java.util.List<Reader.Row> rows,long ticket){
        for(Reader.Row row:rows){
            if(row.link.isEmpty())text(parent,row.text,row.heading?25:17);
            else{
                Button b=button(row.text,row.continuation,()->{if(ticket==serial)open(row);});
                b.setGravity(Gravity.START|Gravity.CENTER_VERTICAL);b.setTooltipText(row.link);
                LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.bottomMargin=dp(6);
                parent.addView(b,lp);
            }
        }
    }
    void panelControls(Reader.Page page,long ticket){
        LinearLayout content=stack(false);
        content.setVisibility(View.GONE);
        Button reveal=button("Visa sidans paneler",false);
        reveal.setOnClickListener(v->{
            if(ticket!=serial || !v.isShown())return;
            boolean show=content.getVisibility()!=View.VISIBLE;
            if(show && content.getChildCount()==0)addRows(content,page.panels,ticket);
            content.setVisibility(show?View.VISIBLE:View.GONE);
            reveal.setText(show?"Dölj sidans paneler":"Visa sidans paneler");
        });
        body.addView(reveal);
        body.addView(content);
    }
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        LinearLayout root=stack(false);root.setBackgroundColor(PAPER);
        root.setOnApplyWindowInsetsListener((v,i)->{
            v.setPadding(dp(12)+i.getSystemWindowInsetLeft(),dp(12)+i.getSystemWindowInsetTop(),
                dp(12)+i.getSystemWindowInsetRight(),dp(12)+i.getSystemWindowInsetBottom());return i;
        });
        engine=Reader.SearchEngine.fromSetting(getPreferences(MODE_PRIVATE).getString("searchEngine",""));
        bar=stack(false);bar.setBackgroundColor(PAPER);
        LinearLayout row=stack(true);input=new EditText(this);
        input.setHint("Sök eller skriv adress");input.setTextSize(16);input.setSingleLine(true);input.setSelectAllOnFocus(true);
        input.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        input.setImeOptions(EditorInfo.IME_ACTION_GO|EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING);input.setMinHeight(dp(48));
        input.setOnEditorActionListener((v,i,e)->{
            if(e==null || e.getAction()==KeyEvent.ACTION_DOWN && e.getRepeatCount()==0) submit();
            return true;
        });
        row.addView(input,new LinearLayout.LayoutParams(0,-2,1));
        go=button("Öppna",true,this::submit);row.addView(go);bar.addView(row);
        input.addTextChangedListener(new android.text.TextWatcher(){
            public void beforeTextChanged(CharSequence s,int start,int count,int after){}
            public void onTextChanged(CharSequence s,int start,int before,int count){
                go.setText(Reader.isQuery(s.toString())?"Sök":"Öppna");
            }
            public void afterTextChanged(android.text.Editable s){}
        });
        choose=button("Sökmotor · "+engine,false,this::chooseEngine);
        LinearLayout.LayoutParams lpChoice=new LinearLayout.LayoutParams(-2,-2);
        lpChoice.topMargin=dp(8);lpChoice.gravity=Gravity.CENTER_HORIZONTAL;
        bar.addView(choose,lpChoice);
        scroll=new ScrollView(this);body=stack(false);body.setPadding(0,dp(8),0,dp(10));scroll.addView(body);
        FrameLayout stage=new FrameLayout(this);
        stage.addView(scroll);
        stage.addView(bar,new FrameLayout.LayoutParams(-1,-2,Gravity.CENTER));
        root.addView(stage,new LinearLayout.LayoutParams(-1,0,1));
        LinearLayout nav=stack(true);
        back=button("Bakåt",false,()->move(-1));forward=button("Framåt",false,()->move(1));
        list=button("Flikar",false,this::list);
        for(Button b:new Button[]{back,forward,button("Adress",false,()->{
            input.setText(documentURL);bar.setVisibility(View.VISIBLE);input.requestFocus();input.selectAll();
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
    void chooseEngine(){
        Reader.SearchEngine[] options=Reader.SearchEngine.values();
        String[] names=new String[options.length];
        for(int i=0;i<options.length;i++)names[i]=options[i].name();
        new AlertDialog.Builder(this).setTitle("Välj sökmotor").setSingleChoiceItems(names,engine.ordinal(),(dialog,index)->{
            engine=options[index];
            getPreferences(MODE_PRIVATE).edit().putString("searchEngine",engine.name()).apply();
            choose.setText("Sökmotor · "+engine);dialog.dismiss();
        }).setNegativeButton("Avbryt",null).show();
    }
    void submit(){
        try{tab.submit(input.getText().toString(),engine);show();}
        catch(IllegalArgumentException ex){input.setError("Skriv ett sökord eller en giltig HTTPS-adress, till exempel example.org.");}
    }
    void open(Reader.Row row){
        try{tab.follow(Reader.address(row.link),row.continuation);show();}
        catch(IllegalArgumentException ex){input.setError("Skriv en webbadress, till exempel example.org. Bara HTTPS stöds.");}
    }
    void prepareBody(){
        body.removeAllViews();
        if(!tab.query().isEmpty())body.addView(button("Byt sökmotor",false,()->{
            input.setText(tab.query());bar.setVisibility(View.VISIBLE);chooseEngine();
        }));
    }
    void showFailure(){
        prepareBody();text("Sidan kunde inte öppnas",26);
        text(tab.refusal()!=null ? tab.refusal() :
            "Kontrollera adressen. Läsläget stöder HTTPS och textsidor upp till 2 MB.",17);
        body.addView(button("Försök igen",true,()->{tab.retry();show();}));
    }
    void siteSearch(Reader.SiteSearch form,long ticket){
        LinearLayout row=stack(true);
        TextView label=new TextView(this);
        label.setText(form.label);label.setTextColor(INK);label.setTextSize(15);
        body.addView(label);
        EditText field=new EditText(this);
        field.setId(View.generateViewId());label.setLabelFor(field.getId());
        field.setMinHeight(dp(48));field.setSingleLine(true);field.setHint("Skriv sökord");
        field.setSaveEnabled(false);field.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        field.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        field.setImeOptions(EditorInfo.IME_ACTION_SEARCH|EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING);
        Runnable submitSearch=()->{
            if(ticket!=serial || !field.isShown())return;
            try {tab.searchSite(form,field.getText().toString());show();}
            catch(IllegalArgumentException invalid){field.setError("Skriv ett sökord eller en kortare sökfras.");}
        };
        field.setOnEditorActionListener((v,i,e)->{
            if(e==null && i==EditorInfo.IME_ACTION_SEARCH || e!=null && e.getKeyCode()==KeyEvent.KEYCODE_ENTER &&
                e.getAction()==KeyEvent.ACTION_DOWN && e.getRepeatCount()==0) submitSearch.run();
            return true;
        });
        row.addView(field,new LinearLayout.LayoutParams(0,-2,1));
        row.addView(button("Sök",true,submitSearch));body.addView(row);
    }
    void show(){
        long ticket=++serial;
        if(job!=null)job.cancel(true);
        String url=tab.current();
        documentURL=url;
        input.setText(url);input.clearFocus();
        getSystemService(InputMethodManager.class).hideSoftInputFromWindow(input.getWindowToken(),0);
        back.setEnabled(tab.position>=0);forward.setEnabled(tab.position+1<tab.history.size());
        for(Button b:new Button[]{back,forward})b.setAlpha(b.isEnabled()?1f:0.45f);
        list.setText("Flikar ("+tabs.size()+")");
        prepareBody();scroll.scrollTo(0,0);
        bar.setVisibility(url.isEmpty()?View.VISIBLE:View.GONE);
        if(url.isEmpty()){
            text("Queen’s Hive",24);
            text("Läsläge för text och länkar",15);return;
        }
        if(tab.refusal()!=null){showFailure();return;}
        text("Öppnar sidan…",20);
        Reader.Request request=tab.request();
        job=pool.submit(()->{
            try{
                Reader.Page p=Reader.load(url,request);
                runOnUiThread(()->{
                    if(ticket!=serial)return;
                    documentURL=tab.loaded(p);
                    if(!bar.isShown())input.setText(documentURL);
                    prepareBody();
                    if(p.verification)text(tab.refusal(),18);
                    else if(p.siteSearch!=null)siteSearch(p.siteSearch,ticket);
                    else if(p.rows.isEmpty() && p.panels.isEmpty())text("Ingen läsbar text. Sidan kan kräva JavaScript.",18);
                    if(!p.verification && !p.panels.isEmpty())panelControls(p,ticket);
                    addRows(body,p.rows,ticket);
                    body.addView(button(p.verification?"Försök igen":"Ladda om sidan",false,()->{
                        if(ticket==serial){tab.retry();show();}
                    }));
                });
            }catch(Exception e){runOnUiThread(()->{
                if(ticket!=serial)return;
                if(e instanceof Reader.AccessRefused refusal)tab.refuse(refusal);
                showFailure();
            });}
        });
    }
    @Override public void onBackPressed(){if(bar.isShown()&&!tab.current().isEmpty())bar.setVisibility(View.GONE);else if(tab.position>=0)move(-1);else super.onBackPressed();}
    @Override protected void onDestroy(){serial++;pool.shutdownNow();super.onDestroy();}
}
