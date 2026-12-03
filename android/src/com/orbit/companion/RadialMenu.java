package com.orbit.companion;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.*;
import android.graphics.drawable.*;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.AbsoluteSizeSpan;
import android.view.*;
import android.view.animation.OvershootInterpolator;
import android.widget.*;
import java.util.ArrayList;

/** In-place touch menu. All outside touches are consumed, never sent to the PC. */
final class RadialMenu extends FrameLayout {
    interface Listener { void choose(String action); }
    private final Listener listener;
    private final Runnable dismissed;
    private final boolean dragEnabled;
    private final float anchorX,anchorY;
    private final ArrayList<View> nodes=new ArrayList<>();
    private View ring;
    private float cx,cy,radius;
    private boolean more=false,closing=false;
    private final int lime=0xffcbed92;
    private final Runnable rebuild=()->{if(!closing&&getWidth()>0&&getHeight()>0)build();};

    RadialMenu(Context context,float x,float y,boolean drag,Listener listener,Runnable dismissed){
        super(context);this.anchorX=x;this.anchorY=y;this.dragEnabled=drag;this.listener=listener;this.dismissed=dismissed;
        setBackgroundColor(0x70101615);setClickable(true);setElevation(dp(16));
        setOnClickListener(v->close());
    }
    private int dp(float x){return Math.round(x*getResources().getDisplayMetrics().density);}
    @Override protected void onSizeChanged(int w,int h,int oldW,int oldH){
        super.onSizeChanged(w,h,oldW,oldH);
        // Adding children inside layout skips their measurement on some Android versions.
        // Queue construction for the next traversal, after this parent's layout finishes.
        removeCallbacks(rebuild);if(w>0&&h>0)post(rebuild);
    }
    @Override protected void onDetachedFromWindow(){removeCallbacks(rebuild);super.onDetachedFromWindow();}
    private Drawable circle(boolean selected){
        GradientDrawable shape=new GradientDrawable();shape.setShape(GradientDrawable.OVAL);
        shape.setColor(selected?lime:0xf0223029);shape.setStroke(dp(1),selected?0xffe6fac4:0xff53654e);
        GradientDrawable mask=new GradientDrawable();mask.setShape(GradientDrawable.OVAL);mask.setColor(Color.WHITE);
        return new RippleDrawable(ColorStateList.valueOf(0x40ffffff),shape,mask);
    }
    private void build(){
        for(View node:nodes)node.animate().cancel();nodes.clear();removeAllViews();
        float side=Math.min(getWidth(),getHeight());int size=Math.min(dp(64),Math.round((side-dp(32))/3.5f));
        radius=Math.min(dp(108),(side-size)/2-dp(14));
        float extent=radius+size/2f+dp(12);
        cx=Math.max(extent,Math.min(anchorX,getWidth()-extent));cy=Math.max(extent,Math.min(anchorY,getHeight()-extent));
        ring=new View(getContext()){
            final Paint p=new Paint(3);
            @Override protected void onDraw(Canvas c){
                p.setStyle(Paint.Style.FILL);p.setColor(0xd014201a);c.drawCircle(cx,cy,radius+dp(20),p);
                p.setStyle(Paint.Style.STROKE);p.setStrokeWidth(dp(1));p.setColor(0x505d7650);c.drawCircle(cx,cy,radius,p);
                p.setColor(0x60cbed92);c.drawCircle(cx,cy,dp(34),p);
            }
        };
        addView(ring,new LayoutParams(-1,-1));
        String[][] items=more?new String[][]{
            {"⌂","Overview","overview"},{"↵","Enter","enter"},{"Esc","Escape","escape"},{"⊙","Fit view","reset"},
            {"⤢","Exit","exit"},{"▣","Paste","paste"},{"▢","Copy","copy"},{"‹","Back","back"}
        }:new String[][]{
            {"⌨","Keyboard","keyboard"},{"✥",dragEnabled?"Drag on":"Drag","drag"},{"◉","Right click","right"},{"↑","Scroll up","up"},
            {"⤢","Exit","exit"},{"↓","Scroll down","down"},{"⇄","Windows","switch"},{"•••","More","more"}
        };
        for(int i=0;i<items.length;i++){
            final String action=items[i][2];double angle=Math.toRadians(-90+i*45);
            float x=cx+(float)Math.cos(angle)*radius-size/2f,y=cy+(float)Math.sin(angle)*radius-size/2f;
            TextView tool=new TextView(getContext());tool.setGravity(Gravity.CENTER);tool.setTextColor(action.equals("drag")&&dragEnabled?0xff101615:0xfff0f4e9);
            String title=items[i][0]+"\n"+items[i][1];SpannableString label=new SpannableString(title);
            label.setSpan(new AbsoluteSizeSpan(22,true),0,items[i][0].length(),Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            label.setSpan(new AbsoluteSizeSpan(10,true),items[i][0].length()+1,title.length(),Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            tool.setText(label);tool.setBackground(circle(action.equals("drag")&&dragEnabled));tool.setElevation(dp(5));
            tool.setContentDescription(items[i][1]);tool.setFocusable(true);tool.setClickable(true);
            addView(tool,new LayoutParams(size,size));tool.setX(x);tool.setY(y);nodes.add(tool);
            tool.setTranslationX(cx-size/2f);tool.setTranslationY(cy-size/2f);tool.setScaleX(.35f);tool.setScaleY(.35f);tool.setAlpha(0);
            tool.animate().translationX(x).translationY(y).scaleX(1).scaleY(1).alpha(1)
                .setDuration(230).setStartDelay(i*14).setInterpolator(new OvershootInterpolator(1.1f)).start();
            tool.setOnClickListener(v->{
                if(closing)return;v.performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK);
                if(action.equals("more")||action.equals("back")){more=!more;build();return;}
                close(()->listener.choose(action));
            });
        }
        TextView center=new TextView(getContext());center.setText(more?"‹":"×");center.setTextSize(29);center.setTextColor(0xff101615);
        center.setGravity(Gravity.CENTER);center.setBackground(circle(true));center.setContentDescription(more?"Previous tools":"Close tools");center.setFocusable(true);
        addView(center,new LayoutParams(dp(48),dp(48)));center.setX(cx-dp(24));center.setY(cy-dp(24));
        center.setOnClickListener(v->{if(more){more=false;build();}else close();});
    }
    void close(){
        close(null);
    }
    private void close(Runnable action){
        if(closing)return;closing=true;
        for(View node:nodes)node.animate().cancel();
        for(View node:nodes)node.animate().translationX(cx-node.getWidth()/2f).translationY(cy-node.getHeight()/2f)
            .scaleX(.4f).scaleY(.4f).alpha(0).setStartDelay(0).setDuration(130).start();
        animate().alpha(0).setDuration(160).withEndAction(()->{dismissed.run();if(action!=null)action.run();}).start();
    }
}
