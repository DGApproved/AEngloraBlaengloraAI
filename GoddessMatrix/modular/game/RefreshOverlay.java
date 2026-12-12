package modular.game;

/*
 * RefreshOverlay.java
 *
 * ESC overlay for the active GoddessMatrix game.
 *
 * AutoKernel(31) additions:
 *   - Settings and Multiplayer Connect buttons appear in active-game ESC mode.
 *   - Buttons use a bowed-side square geometry: each side curves outward.
 *   - Hover/click fill changes are visible but the buttons do not perform
 *     background work until the user explicitly clicks them.
 *
 * Historical timing-governor behavior remains available through the rate
 * control at the top of the overlay.
 */

import java.awt.*;
import java.awt.geom.GeneralPath;
import java.awt.geom.RoundRectangle2D;

public class RefreshOverlay
{
    private static final int OVERLAY_W = 300;
    private static final int OVERLAY_H = 184;
    private static final int OVERLAY_PAD = 12;
    private static final int CORNER_R = 12;

    private static final int RATE_BTN_X = 10;
    private static final int RATE_BTN_Y = 30;
    private static final int RATE_BTN_W = 280;
    private static final int RATE_BTN_H = 28;

    private static final int ACTION_SIZE = 46;
    private static final int SETTINGS_Y = 70;
    private static final int MULTI_Y = 126;

    private static final Color BG_COLOR = new Color(8,10,18,220);
    private static final Color BORDER_COLOR = new Color(157,80,187,150);
    private static final Color TEXT_PRIMARY = new Color(250,205,104);
    private static final Color TEXT_DIM = new Color(148,163,184);
    private static final Color RATE_HOVER = new Color(157,80,187,75);
    private static final Color RATE_NORMAL = new Color(30,20,50,135);
    private static final Color ACTION_NORMAL = new Color(30,32,48,190);
    private static final Color ACTION_HOVER = new Color(108,66,145,220);
    private static final Color ACTION_CLICK = new Color(149,94,185,235);

    private boolean rateHovered=false;
    private boolean settingsHovered=false;
    private boolean multiplayerHovered=false;
    private boolean settingsPressed=false;
    private boolean multiplayerPressed=false;
    private boolean multiplayerPending=false;

    private Runnable rateClickCallback=null;
    private Runnable settingsCallback=null;
    private Runnable multiplayerCallback=null;

    public void setStandaloneExitCallback(Runnable cb){rateClickCallback=cb;}
    public void setRateClickCallback(Runnable cb){rateClickCallback=cb;}
    public void setSettingsCallback(Runnable cb){settingsCallback=cb;}
    public void setMultiplayerCallback(Runnable cb){multiplayerCallback=cb;}
    public void setMultiplayerPending(boolean pending){multiplayerPending=pending;}

    public void render(Graphics2D g,int panelWidth,int panelHeight,
                       TimingBridge timing,PlanetScaler planet,boolean isStandalone)
    {
        g.setRenderingHint(RenderingHints.KEY_ANTIALIASING,RenderingHints.VALUE_ANTIALIAS_ON);
        g.setRenderingHint(RenderingHints.KEY_TEXT_ANTIALIASING,RenderingHints.VALUE_TEXT_ANTIALIAS_ON);

        int ox=(panelWidth-OVERLAY_W)/2;
        int oy=OVERLAY_PAD;

        RoundRectangle2D bg=new RoundRectangle2D.Float(ox,oy,OVERLAY_W,OVERLAY_H,CORNER_R,CORNER_R);
        g.setColor(BG_COLOR);g.fill(bg);
        g.setColor(BORDER_COLOR);g.setStroke(new BasicStroke(1.2f));g.draw(bg);

        g.setFont(new Font("Monospaced",Font.BOLD,9));
        g.setColor(TEXT_DIM);
        String asmLabel=timing.isASMPresent()?"ASM":"JAVA";
        drawCenter(g,"TIMING GOVERNOR: "+asmLabel,ox+OVERLAY_W/2,oy+14);

        int rx=ox+RATE_BTN_X,ry=oy+RATE_BTN_Y;
        RoundRectangle2D rateBg=new RoundRectangle2D.Float(rx,ry,RATE_BTN_W,RATE_BTN_H,6,6);
        g.setColor(rateHovered?RATE_HOVER:RATE_NORMAL);g.fill(rateBg);
        g.setColor(rateHovered?BORDER_COLOR:new Color(80,60,100,100));
        g.draw(rateBg);

        String modeLabel;
        switch(timing.getCurrentMode()){
            case TimingBridge.MODE_OVERLAY:modeLabel="ESC MODE";break;
            case TimingBridge.MODE_PANELS:modeLabel="PANEL MODE";break;
            default:modeLabel="GAMEPLAY";break;
        }
        g.setFont(new Font("Monospaced",Font.BOLD,13));
        g.setColor(TEXT_PRIMARY);
        drawCenter(g,timing.getDisplayRate()+"  ["+modeLabel+"]",rx+RATE_BTN_W/2,ry+18);

        int sx=ox+(OVERLAY_W-ACTION_SIZE)/2;
        drawBowedButton(g,sx,oy+SETTINGS_Y,ACTION_SIZE,"⚙","Settings",
                settingsHovered,settingsPressed);
        drawBowedButton(g,sx,oy+MULTI_Y,ACTION_SIZE,"↔","Multiplayer",
                multiplayerHovered,multiplayerPressed);
        if(multiplayerPending){
            g.setColor(new Color(239,68,68,235));
            g.fillOval(sx+ACTION_SIZE-5,oy+MULTI_Y-5,11,11);
            g.setColor(Color.WHITE);
            g.setFont(new Font("SansSerif",Font.BOLD,7));
            g.drawString("!",sx+ACTION_SIZE-2,oy+MULTI_Y+4);
        }

        g.setFont(new Font("Monospaced",Font.PLAIN,7));
        g.setColor(TEXT_DIM);
        String hint=isStandalone?"RATE: EXIT | BUTTONS: OPEN LOCAL PANELS"
                                :"RATE: RESTORE | BUTTONS: OPEN LOCAL PANELS";
        drawCenter(g,hint,ox+OVERLAY_W/2,oy+OVERLAY_H-9);

        g.setFont(new Font("Monospaced",Font.PLAIN,7));
        g.setColor(new Color(148,163,184,110));
        drawCenter(g,planet.getDisplayString(),ox+OVERLAY_W/2,oy+OVERLAY_H-1);
    }

    private void drawBowedButton(Graphics2D g,int x,int y,int size,String icon,String label,
                                 boolean hover,boolean pressed)
    {
        Shape s=bowedSquare(x,y,size);
        g.setColor(pressed?ACTION_CLICK:(hover?ACTION_HOVER:ACTION_NORMAL));g.fill(s);
        g.setColor(hover?new Color(220,190,255,220):BORDER_COLOR);
        g.setStroke(new BasicStroke(1.0f));g.draw(s);

        g.setFont(new Font("SansSerif",Font.BOLD,18));g.setColor(Color.WHITE);
        FontMetrics fm=g.getFontMetrics();
        g.drawString(icon,x+(size-fm.stringWidth(icon))/2,y+29);

        g.setFont(new Font("Monospaced",Font.PLAIN,7));g.setColor(TEXT_DIM);
        drawCenter(g,label,x+size/2,y+size+8);
    }

    private Shape bowedSquare(int x,int y,int s)
    {
        float bow=Math.max(3f,s*0.10f);
        GeneralPath p=new GeneralPath();
        p.moveTo(x,y);
        p.quadTo(x+s/2f,y-bow,x+s,y);
        p.quadTo(x+s+bow,y+s/2f,x+s,y+s);
        p.quadTo(x+s/2f,y+s+bow,x,y+s);
        p.quadTo(x-bow,y+s/2f,x,y);
        p.closePath();
        return p;
    }

    public void onMouseMove(int mx,int my,int panelWidth)
    {
        int ox=(panelWidth-OVERLAY_W)/2,oy=OVERLAY_PAD;
        rateHovered=inside(mx,my,ox+RATE_BTN_X,oy+RATE_BTN_Y,RATE_BTN_W,RATE_BTN_H);
        int sx=ox+(OVERLAY_W-ACTION_SIZE)/2;
        settingsHovered=inside(mx,my,sx-6,oy+SETTINGS_Y-6,ACTION_SIZE+12,ACTION_SIZE+12);
        multiplayerHovered=inside(mx,my,sx-6,oy+MULTI_Y-6,ACTION_SIZE+12,ACTION_SIZE+12);
    }

    public boolean onMouseClick(int mx,int my,int panelWidth,boolean isStandalone)
    {
        int ox=(panelWidth-OVERLAY_W)/2,oy=OVERLAY_PAD;
        if(inside(mx,my,ox+RATE_BTN_X,oy+RATE_BTN_Y,RATE_BTN_W,RATE_BTN_H)){
            if(rateClickCallback!=null)rateClickCallback.run();
            return true;
        }
        int sx=ox+(OVERLAY_W-ACTION_SIZE)/2;
        if(inside(mx,my,sx-6,oy+SETTINGS_Y-6,ACTION_SIZE+12,ACTION_SIZE+12)){
            settingsPressed=true;
            try{if(settingsCallback!=null)settingsCallback.run();}
            finally{settingsPressed=false;}
            return true;
        }
        if(inside(mx,my,sx-6,oy+MULTI_Y-6,ACTION_SIZE+12,ACTION_SIZE+12)){
            multiplayerPressed=true;
            try{if(multiplayerCallback!=null)multiplayerCallback.run();}
            finally{multiplayerPressed=false;}
            return true;
        }
        return false;
    }

    private boolean inside(int mx,int my,int x,int y,int w,int h)
    {return mx>=x&&mx<=x+w&&my>=y&&my<=y+h;}

    public boolean isRateHovered(){return rateHovered;}

    private void drawCenter(Graphics2D g,String s,int cx,int y)
    {
        if(s==null)return;FontMetrics fm=g.getFontMetrics();
        g.drawString(s,cx-fm.stringWidth(s)/2,y);
    }
}
