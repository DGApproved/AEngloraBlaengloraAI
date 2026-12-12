package modular.game;

/*
 * SolarSystemApproximator
 *
 * Purpose:
 *   Supplies lightweight, game-oriented Sun/Moon/planet positions and apparent
 *   sizes for SkyRenderer.
 *
 * Accuracy:
 *   This is intentionally NOT ephemeris, navigation, astronomy, or perfect
 *   physics software.  Familiar real-world orbital periods/relative scales are
 *   used only as convenient reference data so the fantasy sky looks "sorta
 *   right". Values may be simplified, interpolated and cached for gameplay.
 *
 * Goal:
 *   Make the fantasy familiar and fun. A future plugin may replace this model
 *   with a specialized scientific translation layer without changing the base
 *   renderer.
 */
import java.util.*;

public final class SolarSystemApproximator {
    public static final String ACCURACY_MODE="GAME_APPROXIMATION";

    public static final class Body {
        public final int fn; public final String name;
        public final double azimuth,elevation,apparentScale;
        public final boolean lightSource;
        Body(int fn,String name,double a,double e,double s,boolean light){this.fn=fn;this.name=name;this.azimuth=a;this.elevation=e;this.apparentScale=s;this.lightSource=light;}
    }

    // approximate orbital periods in Earth days; gameplay reference only
    private static final double[] PERIOD={0,0,88,225,365.25,27.3,687,1680,4333,10759,30687,60190,90560};
    private static final double[] SIZE={0,109.0,.383,.949,1.0,.273,.532,0.1,11.21,9.45,4.01,3.88,0.18};

    public List<Body> sample(WorldState w){
        List<Body> r=new ArrayList<>();
        double days=w.worldGameTimeEpochMs/86400000.0;
        // Sun position is tied to game time and observer longitude. North-pole
        // starting position deliberately produces unusual but consistent motion.
        double dayFrac=(days-Math.floor(days));
        double sunAz=(dayFrac*360.0+w.playerAngleDeg)%360.0;
        double year=(days/365.25)*360.0;
        double sunEl=23.4*Math.sin(Math.toRadians(year));
        if(w.activePlanet!=WorldState.FN_SUN) r.add(new Body(WorldState.FN_SUN,"Sun",sunAz,sunEl,1.0,true));

        for(int fn=2;fn<=12;fn++){
            if(fn==w.activePlanet||fn==WorldState.FN_ASTEROID_BELT)continue;
            double p=PERIOD[fn]<=0?365.25:PERIOD[fn];
            double phase=((days/p)*360.0+fn*29.0)%360.0;
            double az=(sunAz+phase)%360.0;
            double el=18.0*Math.sin(Math.toRadians(phase*(0.55+fn*.03)));
            double app=Math.max(.05,Math.min(1.4,SIZE[fn]*.12));
            r.add(new Body(fn,WorldState.celestialName(fn),az,el,app,false));
        }
        return r;
    }
}
