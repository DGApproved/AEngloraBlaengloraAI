package modular.game;

/*
 * SkyRenderer
 *
 * Renders the visible sky by combining:
 *   SolarSystemApproximator — familiar approximate Sun/Moon/planet cues.
 *   FantasyStarmap          — evolving game/project-derived fantasy stars.
 *
 * This is a gameplay presentation, not a scientific simulator. Rendering may
 * cache, interpolate and progressively refine prior work.  A later plugin may
 * replace either data provider without changing this renderer.
 */
import java.awt.*;
import java.io.*;
import java.util.*;

public final class SkyRenderer {
    private final SolarSystemApproximator solar=new SolarSystemApproximator();
    private final FantasyStarmap fantasy;
    private java.util.List<SolarSystemApproximator.Body> bodies=Collections.emptyList();
    private java.util.List<FantasyStarmap.Star> stars=Collections.emptyList();
    private long lastSolarMs=0,lastStarMs=0;

    public SkyRenderer(File gameDir){fantasy=new FantasyStarmap(gameDir);}
    public void update(WorldState w){
        long now=System.currentTimeMillis();
        if(now-lastSolarMs>500){bodies=solar.sample(w);lastSolarMs=now;}
        if(now-lastStarMs>3000){stars=fantasy.stars();lastStarMs=now;}
    }
    public void render(Graphics2D g,WorldState w,int W,int H){
        // Sun world is locally gray by design. It still acts as the external
        // system light source when viewed from other worlds.
        if(w.activePlanet==WorldState.FN_SUN){
            g.setColor(new Color(150,150,158,28));g.fillOval(W/2-70,H/2-70,140,140);
        }
        for(FantasyStarmap.Star s:stars){
            Point p=skyPoint(s.azimuth,s.elevation,w,W,H);if(p==null)continue;
            int a=(int)(70+160*s.brightness);g.setColor(new Color(215,225,255,Math.min(230,a)));
            int r=s.brightness>.7?2:1;g.fillOval(p.x-r,p.y-r,r*2,r*2);
        }
        for(SolarSystemApproximator.Body b:bodies){
            Point p=skyPoint(b.azimuth,b.elevation,w,W,H);if(p==null)continue;
            int r=b.lightSource?8:Math.max(2,(int)(2+b.apparentScale*4));
            g.setColor(b.lightSource?new Color(255,238,170,230):new Color(175,190,220,190));
            g.fillOval(p.x-r,p.y-r,r*2,r*2);
        }
    }
    private Point skyPoint(double az,double el,WorldState w,int W,int H){
        double dy=wrap180(az-w.cameraYaw);double dp=el-w.cameraPitch;
        if(Math.abs(dy)>100||Math.abs(dp)>80)return null;
        int x=(int)(W*.5+dy/100.0*W*.5);int y=(int)(H*.5-dp/80.0*H*.5);
        return new Point(x,y);
    }
    private static double wrap180(double x){while(x>180)x-=360;while(x<-180)x+=360;return x;}
}
