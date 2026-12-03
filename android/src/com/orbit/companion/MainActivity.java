package com.orbit.companion;

import android.app.*;
import android.os.*;
import android.content.*;
import android.content.res.Configuration;
import android.database.Cursor;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.provider.OpenableColumns;
import android.view.*;
import android.widget.*;
import org.json.*;
import java.io.*;
import java.net.URLEncoder;
import java.util.concurrent.*;

public class MainActivity extends Activity {
    static final int BG=0xff101615, CARD=0xff1b2521, GREEN=0xffcbed92, TEXT=0xfff0f4e9, MUTED=0xff9daa9e;
    final Handler ui=new Handler(Looper.getMainLooper());
    final ExecutorService io=Executors.newSingleThreadExecutor(), video=Executors.newSingleThreadExecutor();
    Api api; LinearLayout root,content; TextView notice; JSONObject status;
    String tab="Home", downloadName=""; volatile boolean resumed=false; int generation=0;
    boolean dragging=false, inputPending=false;
    Screen screen;
    boolean fullscreen=false;
    FrameLayout fullscreenRoot;
    TextView toolsBubble;
    RadialMenu radialMenu;
    Button dragToggle;
    ViewGroup screenParent;
    ViewGroup.LayoutParams screenLayout;
    int screenIndex, previousOrientation;
    @Override public void onCreate(Bundle b){
        super.onCreate(b); getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        api=new Api(this); shell(); pairing(); refresh();
    }
    @Override public void onResume(){super.onResume();resumed=true;if(tab.equals("Desktop")&&screen!=null)frames(++generation);}
    @Override public void onPause(){resumed=false;generation++;super.onPause();}
    @Override public void onDestroy(){generation++;io.shutdownNow();video.shutdownNow();super.onDestroy();}
    @Override public void onConfigurationChanged(Configuration c){super.onConfigurationChanged(c);if(fullscreen){dismissRadialMenu();immersive(true);if(toolsBubble!=null)toolsBubble.post(this::keepBubbleVisible);return;}if(status!=null)navigate(tab);}
    @Override public void onBackPressed(){if(radialMenu!=null)radialMenu.close();else if(fullscreen)exitFullscreen();else super.onBackPressed();}
    @Override public void onWindowFocusChanged(boolean focused){super.onWindowFocusChanged(focused);if(focused&&fullscreen)immersive(true);}
    int dp(float n){return (int)(n*getResources().getDisplayMetrics().density+.5f);}
    GradientDrawable bg(int color,int radius){GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(radius));return d;}
    LinearLayout col(){LinearLayout l=new LinearLayout(this);l.setOrientation(1);return l;}
    TextView text(String s,int size,int color){TextView t=new TextView(this);t.setText(s);t.setTextSize(size);t.setTextColor(color);t.setPadding(0,dp(5),0,dp(5));return t;}
    void label(LinearLayout l,String s){TextView t=text(s.toUpperCase(),10,MUTED);t.setLetterSpacing(.18f);l.addView(t);}
    void heading(LinearLayout l,String s){TextView t=text(s,32,TEXT);t.setTypeface(null,1);l.addView(t);}
    void paragraph(LinearLayout l,String s){TextView t=text(s,14,MUTED);t.setLineSpacing(dp(3),1);l.addView(t);}
    LinearLayout card(){LinearLayout l=col();l.setPadding(dp(20),dp(16),dp(20),dp(16));l.setBackground(bg(CARD,22));LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,-2);p.setMargins(0,dp(14),0,dp(4));content.addView(l,p);return l;}
    Button button(LinearLayout l,String name,boolean primary,Runnable action){
        Button b=new Button(this);b.setText(name);b.setAllCaps(false);b.setTextSize(14);b.setTextColor(primary?BG:TEXT);b.setBackground(bg(primary?GREEN:0xff2b3730,14));
        LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,dp(52));p.setMargins(0,dp(10),0,dp(2));l.addView(b,p);b.setOnClickListener(v->action.run());return b;
    }
    EditText edit(LinearLayout l,String hint,String value){EditText e=new EditText(this);e.setSingleLine(true);e.setTextColor(TEXT);e.setHintTextColor(MUTED);e.setTextSize(14);e.setHint(hint);e.setText(value);e.setPadding(dp(14),dp(10),dp(14),dp(10));e.setBackground(bg(0xff101b16,12));LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,dp(52));p.setMargins(0,dp(12),0,dp(6));l.addView(e,p);return e;}
    void shell(){
        root=col();root.setBackgroundColor(BG);root.setFitsSystemWindows(true);setContentView(root);
        LinearLayout header=new LinearLayout(this);header.setGravity(Gravity.CENTER_VERTICAL);header.setPadding(dp(22),dp(12),dp(22),dp(8));
        TextView brand=text("◎ orbit",25,GREEN);brand.setTypeface(null,1);header.addView(brand,new LinearLayout.LayoutParams(0,-2,1));
        TextView badge=text("PERSONAL",10,MUTED);badge.setLetterSpacing(.16f);header.addView(badge);root.addView(header);
        notice=text("",12,GREEN);notice.setPadding(dp(22),0,dp(22),dp(8));root.addView(notice);
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);content=col();content.setPadding(dp(22),dp(8),dp(22),dp(25));scroll.addView(content);root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        LinearLayout nav=new LinearLayout(this);nav.setPadding(dp(10),dp(8),dp(10),dp(10));
        for(String name:new String[]{"Home","Desktop","Files","Settings"}){
            TextView item=text(name,12,name.equals(tab)?GREEN:MUTED);item.setGravity(Gravity.CENTER);item.setPadding(0,dp(12),0,dp(12));
            nav.addView(item,new LinearLayout.LayoutParams(0,-2,1));item.setOnClickListener(v->{if(status==null)pairing();else navigate(name);});
        }root.addView(nav);
    }
    void message(String s){if(!isFinishing())notice.setText(s);}
    interface Work{void run()throws Exception;}
    void work(Work task){io.execute(()->{try{task.run();}catch(Exception e){ui.post(()->message(friendly(e)));}});}
    String friendly(Exception e){String m=e.getMessage();return m==null?"Connection failed. Check Tailscale and your PC.":m;}
    JSONObject obj(Object... values){JSONObject o=new JSONObject();try{for(int i=0;i<values.length;i+=2)o.put((String)values[i],values[i+1]);}catch(Exception ignored){}return o;}
    void pairing(){
        generation++;status=null;content.removeAllViews();label(content,"YOUR WORLD, WITHIN REACH");heading(content,"A familiar place.\nFrom anywhere.");
        paragraph(content,"Connect your Linux PC through your private Tailscale network.");
        LinearLayout c=card();label(c,"CONNECT YOUR COMPUTER");EditText host=edit(c,"Private HTTPS address",api.origin);host.setInputType(17);
        button(c,"Connect to my PC  ↗",true,()->{
            String address=host.getText().toString();message("Connecting securely…");
            work(()->{api.configure(address);loadHome();});
        });
        paragraph(c,"No pairing code needed. Keep Tailscale connected on your phone. Orbit starts automatically when you log into your PC.");
        button(content,"Reconnect",false,this::refresh);
        button(content,"Open Tailscale",false,()->{Intent i=getPackageManager().getLaunchIntentForPackage("com.tailscale.ipn");if(i!=null)startActivity(i);else startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse("https://play.google.com/store/apps/details?id=com.tailscale.ipn")));});
    }
    void refresh(){message("Checking your connection…");work(this::loadHome);}
    void loadHome()throws Exception{JSONObject next=api.json("/api/status",null);ui.post(()->{status=next;navigate("Home");message("● Private connection established");});}
    void navigate(String next){generation++;tab=next;shell();if(next.equals("Home"))home();else if(next.equals("Desktop"))desktop();else if(next.equals("Files"))files();else settings();}
    void home(){
        label(content,"YOUR PERSONAL COMMAND CENTER");heading(content,"Your PC.\nWithin reach.");paragraph(content,"A little closer to home, wherever you are.");
        LinearLayout c=card();label(c,"CONNECTED COMPUTER");TextView name=text(status.optString("name","My PC"),25,TEXT);name.setTypeface(null,1);c.addView(name);paragraph(c,"Linux  ·  "+status.optString("session")+"  ·  Private HTTPS");
        button(c,"Open live desktop  ↗",true,()->navigate("Desktop"));
        LinearLayout apps=card();label(apps,"YOUR SHORTCUTS");JSONArray a=status.optJSONArray("apps");if(a!=null)for(int i=0;i<a.length();i++){JSONObject app=a.optJSONObject(i);Button b=button(apps,app.optString("name")+"  ↗",false,()->action("launch",app.optString("id")));b.setEnabled(app.optBoolean("available"));}
        LinearLayout power=card();label(power,"QUICK ACTIONS");button(power,"Lock computer",false,()->action("lock",null));
        button(power,"Restart",false,()->action("reboot",null)).setEnabled(status.optBoolean("power"));button(power,"Shut down",false,()->action("poweroff",null)).setEnabled(status.optBoolean("power"));
        if(!status.optBoolean("power"))paragraph(power,"Power controls are disabled in the PC configuration.");
        LinearLayout activity=card();label(activity,"RECENT ACTIVITY");JSONArray events=status.optJSONArray("events");if(events!=null)for(int i=0;i<Math.min(5,events.length());i++){JSONObject e=events.optJSONObject(i);paragraph(activity,e.optString("time")+"  ·  "+e.optString("message"));}
        button(content,"Refresh connection",false,this::refresh);
    }
    void action(String action,String app){
        String warning=action.equals("poweroff")?"Your PC will go offline. Orbit cannot turn it back on. Save your work first.":action.equals("reboot")?"Save your work before restarting. The connection will close.":"Run this action on your connected PC?";
        new AlertDialog.Builder(this).setTitle(action.equals("launch")?"Open app?":action+"?").setMessage(warning).setNegativeButton("Cancel",null).setPositiveButton("Confirm",(d,w)->work(()->{
            JSONObject p=api.json("/api/prepare",obj("action",action,"app",app));api.json("/api/execute",obj("confirmation",p.getString("confirmation")));ui.post(()->message("Action requested on your PC."));
        })).show();
    }
    void desktop(){
        label(content,"LIVE DESKTOP");heading(content,"Take the controls.");paragraph(content,"Tap to click · hold for right-click · pinch to zoom. Rotate your phone for a larger view.");
        screen=new Screen();screen.setBackground(bg(0xff080c0a,18));content.addView(screen,new LinearLayout.LayoutParams(-1,dp(getResources().getConfiguration().orientation==2?250:260)));
        button(content,"⛶  Full-screen control",false,this::enterFullscreen);
        button(content,"Keyboard & shortcuts",true,this::keyboard);
        LinearLayout controls=new LinearLayout(this);content.addView(controls);
        small(controls,"↑ Scroll",()->input(obj("kind","scroll","amount",-3)));small(controls,"↓ Scroll",()->input(obj("kind","scroll","amount",3)));
        dragToggle=button(content,"Drag mode: "+(dragging?"on":"off"),false,()->setDragMode(!dragging));
        LinearLayout keys=new LinearLayout(this);content.addView(keys);small(keys,"Switch window",()->key("switch"));small(keys,"Overview",()->key("overview"));
        paragraph(content,"Desktop sharing starts automatically after PC login. This build has no audio streaming.");
        frames(++generation);
    }
    void immersive(boolean enabled){
        if(Build.VERSION.SDK_INT>=30){
            WindowInsetsController controller=getWindow().getInsetsController();
            if(controller!=null){
                controller.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                if(enabled)controller.hide(WindowInsets.Type.systemBars());else controller.show(WindowInsets.Type.systemBars());
            }
        }else getWindow().getDecorView().setSystemUiVisibility(enabled?
            View.SYSTEM_UI_FLAG_FULLSCREEN|View.SYSTEM_UI_FLAG_HIDE_NAVIGATION|View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY:View.SYSTEM_UI_FLAG_VISIBLE);
    }
    void enterFullscreen(){
        if(fullscreen||screen==null)return;
        fullscreen=true;previousOrientation=getRequestedOrientation();
        screenParent=(ViewGroup)screen.getParent();screenIndex=screenParent.indexOfChild(screen);screenLayout=screen.getLayoutParams();
        screenParent.removeView(screen);screen.zoom=1;screen.setContentDescription("Full-screen PC control. Tap to click, hold for right-click, pinch to zoom. Floating Orbit button opens tools.");
        fullscreenRoot=new FrameLayout(this);fullscreenRoot.setBackgroundColor(Color.BLACK);
        fullscreenRoot.addView(screen,new FrameLayout.LayoutParams(-1,-1));
        toolsBubble=text("◎",27,BG);toolsBubble.setPadding(0,0,0,0);toolsBubble.setGravity(Gravity.CENTER);
        toolsBubble.setBackground(bg(GREEN,24));toolsBubble.setElevation(dp(8));toolsBubble.setAlpha(.9f);
        toolsBubble.setContentDescription("Orbit tools. Tap to open; drag to move.");toolsBubble.setFocusable(true);
        FrameLayout.LayoutParams bubbleLayout=new FrameLayout.LayoutParams(dp(48),dp(48),Gravity.END|Gravity.CENTER_VERTICAL);
        bubbleLayout.setMargins(dp(16),dp(16),dp(16),dp(16));fullscreenRoot.addView(toolsBubble,bubbleLayout);
        toolsBubble.setOnClickListener(v->showFullscreenTools());
        toolsBubble.setOnTouchListener(new View.OnTouchListener(){
            float downX,downY,startX,startY;boolean moved;
            final int slop=ViewConfiguration.get(MainActivity.this).getScaledTouchSlop();
            @Override public boolean onTouch(View v,MotionEvent e){
                switch(e.getActionMasked()){
                    case MotionEvent.ACTION_DOWN:downX=e.getRawX();downY=e.getRawY();startX=v.getX();startY=v.getY();moved=false;return true;
                    case MotionEvent.ACTION_MOVE:
                        float dx=e.getRawX()-downX,dy=e.getRawY()-downY;
                        if(Math.hypot(dx,dy)>slop)moved=true;
                        if(moved){v.setX(startX+dx);v.setY(startY+dy);keepBubbleVisible();}return true;
                    case MotionEvent.ACTION_UP:if(!moved)v.performClick();return true;
                    case MotionEvent.ACTION_CANCEL:return true;
                    default:return true;
                }
            }
        });
        setContentView(fullscreenRoot);getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        setRequestedOrientation(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);
        immersive(true);
    }
    void keepBubbleVisible(){
        if(toolsBubble==null||fullscreenRoot==null)return;
        int margin=dp(16);
        toolsBubble.setX(Math.max(margin,Math.min(toolsBubble.getX(),fullscreenRoot.getWidth()-toolsBubble.getWidth()-margin)));
        toolsBubble.setY(Math.max(margin,Math.min(toolsBubble.getY(),fullscreenRoot.getHeight()-toolsBubble.getHeight()-margin)));
    }
    void setDragMode(boolean enabled){
        dragging=enabled;
        if(dragToggle!=null)dragToggle.setText("Drag mode: "+(dragging?"on":"off"));
    }
    void showFullscreenTools(){
        if(!fullscreen||radialMenu!=null)return;
        radialMenu=new RadialMenu(this,toolsBubble.getX()+toolsBubble.getWidth()/2f,
            toolsBubble.getY()+toolsBubble.getHeight()/2f,dragging,action->{
            switch(action){
                case "keyboard":keyboard();break;
                case "drag":setDragMode(!dragging);break;
                case "right":input(obj("kind","right","x",screen.lastPointerX,"y",screen.lastPointerY));break;
                case "up":input(obj("kind","scroll","amount",-3));break;
                case "down":input(obj("kind","scroll","amount",3));break;
                case "reset":screen.zoom=1;screen.invalidate();break;
                case "exit":exitFullscreen();break;
                default:key(action);break;
            }
        },this::dismissRadialMenu);
        toolsBubble.setVisibility(View.INVISIBLE);
        fullscreenRoot.addView(radialMenu,new FrameLayout.LayoutParams(-1,-1));
    }
    void dismissRadialMenu(){
        if(radialMenu!=null){
            radialMenu.animate().cancel();
            if(radialMenu.getParent() instanceof ViewGroup)((ViewGroup)radialMenu.getParent()).removeView(radialMenu);
            radialMenu=null;
        }
        if(toolsBubble!=null)toolsBubble.setVisibility(View.VISIBLE);
    }
    void exitFullscreen(){
        if(!fullscreen)return;
        dismissRadialMenu();
        fullscreen=false;
        fullscreenRoot.removeView(screen);screen.zoom=1;screen.setContentDescription("Live PC screen. Tap to click; hold for right-click.");
        screenParent.addView(screen,screenIndex,screenLayout);setContentView(root);
        fullscreenRoot=null;toolsBubble=null;screenParent=null;
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);immersive(false);
        setRequestedOrientation(previousOrientation);
    }
    void small(LinearLayout l,String s,Runnable r){Button b=new Button(this);b.setText(s);b.setTextSize(12);b.setAllCaps(false);b.setTextColor(TEXT);b.setBackground(bg(CARD,12));LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(0,dp(48),1);p.setMargins(dp(3),dp(8),dp(3),0);l.addView(b,p);b.setOnClickListener(v->r.run());}
    void frames(int id){
        if(!resumed||id!=generation||!tab.equals("Desktop"))return;
        video.execute(()->{
            int delay=180;
            try{byte[] data=api.request("/api/screen",null,"application/json");Bitmap bmp=BitmapFactory.decodeByteArray(data,0,data.length);if(bmp==null)throw new IOException("Invalid screen frame.");ui.post(()->{if(id==generation&&screen!=null){screen.setFrame(bmp);message("● Live desktop · encrypted connection");}else bmp.recycle();});}
            catch(Exception e){delay=1800;ui.post(()->{if(id==generation)message(friendly(e));});}
            final int nextDelay=delay;ui.postDelayed(()->frames(id),nextDelay);
        });
    }
    void input(JSONObject event){
        // Serialize input to preserve key/button ordering; never queue unbounded motion.
        if(event.optString("kind").equals("move")&&inputPending)return;
        inputPending=true;
        work(()->{try{api.json("/api/input",event);}finally{ui.post(()->inputPending=false);}});
    }
    void key(String key){input(obj("kind","key","key",key));}
    void keyboard(){
        LinearLayout c=col();c.setPadding(dp(20),dp(10),dp(20),dp(10));EditText t=edit(c,"Type on your PC","");t.setSingleLine(false);t.setInputType(1|0x80000);
        button(c,"Send text",true,()->{String value=t.getText().toString();if(!value.isEmpty()){input(obj("kind","text","text",value));t.setText("");}});
        String[][] rows={{"Enter","enter","Backspace","backspace","Escape","escape"},{"Tab","tab","Copy","copy","Paste","paste"},{"Select all","select_all","Undo","undo","Switch","switch"},{"←","left","↑","up","↓","down","→","right"}};
        for(String[] row:rows){LinearLayout line=new LinearLayout(this);c.addView(line);for(int i=0;i<row.length;i+=2){String value=row[i+1];small(line,row[i],()->key(value));}}
        ScrollView keyboardScroll=new ScrollView(this);keyboardScroll.addView(c);
        new AlertDialog.Builder(this).setTitle("Keyboard").setView(keyboardScroll).setNegativeButton("Close",null).show();
    }
    void files(){
        label(content,"YOUR FILES, CLOSE BY");heading(content,"Send it home.");paragraph(content,"Transfer files through your private connection. Up to 25 MB per file; existing files are never overwritten.");
        button(content,"＋ Send a file to PC",true,()->{Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT);i.setType("*/*");i.addCategory(Intent.CATEGORY_OPENABLE);startActivityForResult(i,10);});
        LinearLayout list=card();label(list,"ORBIT SHARED FOLDER");paragraph(list,"Loading…");
        work(()->{JSONArray entries=api.json("/api/files",null).getJSONArray("files");ui.post(()->{
            if(!tab.equals("Files"))return;list.removeAllViews();label(list,"ORBIT SHARED FOLDER");
            if(entries.length()==0)paragraph(list,"No files yet. Send one from your phone, or use Open shared files folder on the PC to add files.");
            for(int i=0;i<entries.length();i++){JSONObject f=entries.optJSONObject(i);String name=f.optString("name");button(list,name+"  ↓",false,()->{downloadName=name;Intent intent=new Intent(Intent.ACTION_CREATE_DOCUMENT);intent.setType("application/octet-stream");intent.addCategory(Intent.CATEGORY_OPENABLE);intent.putExtra(Intent.EXTRA_TITLE,name);startActivityForResult(intent,11);});paragraph(list,String.format(java.util.Locale.US,"%.1f KB",f.optLong("size")/1024.0));}
        });});
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);if(result!=RESULT_OK||data==null||data.getData()==null)return;Uri uri=data.getData();
        if(request==10){message("Sending file…");work(()->{
            String name="phone-file";try(Cursor c=getContentResolver().query(uri,null,null,null,null)){if(c!=null&&c.moveToFirst()){int ix=c.getColumnIndex(OpenableColumns.DISPLAY_NAME);if(ix>=0)name=c.getString(ix);}}
            byte[] bytes=Api.read(getContentResolver().openInputStream(uri),25*1024*1024);api.request("/api/files/upload?name="+URLEncoder.encode(name,"UTF-8"),bytes,"application/octet-stream");ui.post(()->{navigate("Files");message("File sent to your PC.");});
        });}else if(request==11){final String name=downloadName;message("Saving file…");work(()->{
            byte[] bytes=api.request("/api/files/download?name="+URLEncoder.encode(name,"UTF-8"),null,"application/json");try(OutputStream out=getContentResolver().openOutputStream(uri)){if(out==null)throw new IOException("Could not open destination.");out.write(bytes);}ui.post(()->message("File saved on your phone."));
        });}
    }
    void settings(){
        label(content,"MADE FOR YOU");heading(content,"Your connection.\nYour rules.");LinearLayout c=card();label(c,"PRIVATE ADDRESS");paragraph(c,api.origin);paragraph(c,"HTTPS only • session encrypted with Android Keystore • no analytics • no background clipboard access");
        LinearLayout security=card();label(security,"ACCESS CONTROL");
        paragraph(security,"Access uses your private Tailscale network without pairing codes or expiring phone sessions. Only the phone selected on the PC can connect; other Tailscale devices are blocked.");
        button(security,"Change PC address",false,()->{tab="Home";shell();pairing();});
        paragraph(content,"Orbit 0.4.0 · Personal preview\nGNOME Wayland desktop control. Full audio, wake-on-LAN, unattended login, and multiple monitors are not included in this build.");
    }
    class Screen extends View {
        Bitmap bitmap;final Paint paint=new Paint(3);final RectF area=new RectF();float zoom=1,lastPointerX=.5f,lastPointerY=.5f;long down;boolean dragActive=false,pinched=false;final ScaleGestureDetector scale;
        Screen(){super(MainActivity.this);setContentDescription("Live PC screen. Tap to click; hold for right-click.");scale=new ScaleGestureDetector(MainActivity.this,new ScaleGestureDetector.SimpleOnScaleGestureListener(){@Override public boolean onScale(ScaleGestureDetector d){zoom=Math.max(1,Math.min(3,zoom*d.getScaleFactor()));pinched=true;invalidate();return true;}});}
        void setFrame(Bitmap b){Bitmap old=bitmap;bitmap=b;invalidate();if(old!=null)old.recycle();}
        @Override protected void onDraw(Canvas c){super.onDraw(c);if(bitmap==null){paint.setColor(MUTED);paint.setTextSize(dp(14));c.drawText("Waiting for desktop sharing…",dp(15),getHeight()/2f,paint);return;}float factor=Math.min(getWidth()/(float)bitmap.getWidth(),getHeight()/(float)bitmap.getHeight())*zoom;float w=bitmap.getWidth()*factor,h=bitmap.getHeight()*factor;area.set((getWidth()-w)/2,(getHeight()-h)/2,(getWidth()+w)/2,(getHeight()+h)/2);c.drawBitmap(bitmap,null,area,paint);}
        @Override public boolean onTouchEvent(android.view.MotionEvent e){
            getParent().requestDisallowInterceptTouchEvent(true);
            if(e.getActionMasked()==MotionEvent.ACTION_DOWN)pinched=false;
            if(e.getPointerCount()>1)pinched=true;
            scale.onTouchEvent(e);if(bitmap==null||area.width()<=0||area.height()<=0)return true;
            float x=Math.max(0,Math.min(1,(e.getX()-area.left)/area.width())),y=Math.max(0,Math.min(1,(e.getY()-area.top)/area.height()));
            if(pinched&&dragActive){input(obj("kind","drag_end","x",lastPointerX,"y",lastPointerY));dragActive=false;}
            if(!pinched){lastPointerX=x;lastPointerY=y;}
            int action=e.getActionMasked();if(action==MotionEvent.ACTION_DOWN){down=System.currentTimeMillis();pinched=false;if(dragging&&area.contains(e.getX(),e.getY())){dragActive=true;input(obj("kind","drag_start","x",x,"y",y));}}
            else if(action==MotionEvent.ACTION_MOVE&&dragActive&&!pinched)input(obj("kind","move","x",x,"y",y));
            else if(action==MotionEvent.ACTION_UP||action==MotionEvent.ACTION_CANCEL){if(dragActive){input(obj("kind","drag_end","x",x,"y",y));dragActive=false;}else if(action==MotionEvent.ACTION_UP&&!pinched&&area.contains(e.getX(),e.getY()))input(obj("kind",System.currentTimeMillis()-down>500?"right":"tap","x",x,"y",y));performClick();}return true;
        }
        @Override public boolean performClick(){super.performClick();return true;}
    }
}
