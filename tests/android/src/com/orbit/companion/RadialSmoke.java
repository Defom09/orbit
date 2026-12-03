package com.orbit.companion;

import android.app.*;
import android.content.Intent;
import android.graphics.*;
import android.os.*;
import android.view.*;
import android.widget.TextView;
import org.json.JSONObject;
import java.io.FileOutputStream;
import java.util.concurrent.atomic.AtomicReference;

/** Separate, locally signed instrumentation APK; never included in the shipped app. */
public class RadialSmoke extends Instrumentation {
    MainActivity activity;
    @Override public void onCreate(Bundle args){super.onCreate(args);start();}
    void main(Runnable action){runOnMainSync(action);waitForIdleSync();}
    void tap(View view){
        int[] location=new int[2];runOnMainSync(()->view.getLocationOnScreen(location));
        float x=location[0]+view.getWidth()/2f,y=location[1]+view.getHeight()/2f;
        long now=SystemClock.uptimeMillis();
        getUiAutomation().injectInputEvent(MotionEvent.obtain(now,now,MotionEvent.ACTION_DOWN,x,y,0),true);
        getUiAutomation().injectInputEvent(MotionEvent.obtain(now,now+60,MotionEvent.ACTION_UP,x,y,0),true);
        SystemClock.sleep(600);waitForIdleSync();
    }
    View find(View root,String description){
        if(description.contentEquals(root.getContentDescription()==null?"":root.getContentDescription()))return root;
        if(root instanceof ViewGroup)for(int i=0;i<((ViewGroup)root).getChildCount();i++){View v=find(((ViewGroup)root).getChildAt(i),description);if(v!=null)return v;}
        return null;
    }
    void requireTool(String description){
        AtomicReference<View> found=new AtomicReference<>();main(()->found.set(find(activity.radialMenu,description)));
        View v=found.get();
        if(v==null||v.getWidth()<30||v.getHeight()<30||!v.isShown()||v.getAlpha()<.9f)
            throw new AssertionError(description+" not rendered: "+(v==null?"missing":v.getWidth()+"x"+v.getHeight()+" alpha="+v.getAlpha()));
    }
    @Override public void onStart(){
        Bundle result=new Bundle();
        try{
            activity=(MainActivity)startActivitySync(new Intent(getTargetContext(),MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            main(()->{
                activity.api.clear();activity.resumed=false;activity.generation++;
                activity.status=new JSONObject();activity.navigate("Desktop");
                Bitmap demo=Bitmap.createBitmap(1600,900,Bitmap.Config.ARGB_8888);Canvas c=new Canvas(demo);c.drawColor(0xff29433b);
                Paint p=new Paint(3);p.setColor(0xffd0e7b6);p.setTextSize(64);c.drawText("Orbit desktop · UI verification",100,440,p);
                activity.screen.setFrame(demo);activity.enterFullscreen();
                // Only this isolated emulator test can take screenshots; production keeps FLAG_SECURE.
                activity.getWindow().clearFlags(WindowManager.LayoutParams.FLAG_SECURE);
            });
            SystemClock.sleep(2500);waitForIdleSync();
            android.view.accessibility.AccessibilityNodeInfo welcome=getUiAutomation().getRootInActiveWindow();
            if(welcome!=null)for(android.view.accessibility.AccessibilityNodeInfo node:welcome.findAccessibilityNodeInfosByText("Got it"))
                node.performAction(android.view.accessibility.AccessibilityNodeInfo.ACTION_CLICK);
            SystemClock.sleep(500);tap(activity.toolsBubble);
            try(FileOutputStream out=new FileOutputStream(getTargetContext().getExternalFilesDir(null)+"/radial-check.png")){
                getUiAutomation().takeScreenshot().compress(Bitmap.CompressFormat.PNG,100,out);
            }
            if(activity.radialMenu==null)throw new AssertionError("Bubble tap did not open menu");
            requireTool("Keyboard");requireTool("More");requireTool("Exit");
            tap(find(activity.radialMenu,"More"));requireTool("Overview");requireTool("Copy");
            tap(find(activity.radialMenu,"Back"));requireTool("Keyboard");
            tap(find(activity.radialMenu,"Close tools"));
            if(activity.radialMenu!=null||activity.toolsBubble.getVisibility()!=View.VISIBLE)throw new AssertionError("Menu did not close");
            tap(activity.toolsBubble);tap(find(activity.radialMenu,"Drag"));
            if(!activity.dragging||activity.radialMenu!=null)throw new AssertionError("Drag tool did not select and close");
            tap(activity.toolsBubble);requireTool("Drag on");tap(find(activity.radialMenu,"Exit"));
            if(activity.fullscreen)throw new AssertionError("Exit did not leave full screen");
            result.putString("stream","PASS: bubble tap, visible radial tools, second ring, close/reopen, drag selection, full-screen exit\n");finish(Activity.RESULT_OK,result);
        }catch(Throwable e){result.putString("stream","FAIL: "+e+"\n");finish(Activity.RESULT_CANCELED,result);}
    }
}
