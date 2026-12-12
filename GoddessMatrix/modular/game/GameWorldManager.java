package modular.game;

/*
 * GameWorldManager
 *
 * Owns the persistent geometry contract for each Fn world.
 *
 * Every world keeps its original sphere definition with the world data because
 * object anchors, terrain offsets, resolution, cache coordinates and player
 * position are measured relative to that sphere.  The original/base layer is
 * never edited.  User terrain is represented as offsets from that base.
 *
 * Fn4/Earth is the default world.  New worlds begin at the north pole.
 * Local playable sphere size is intentionally independent from celestial
 * display size used by SkyRenderer.
 */

import java.io.*;
import java.util.*;

public final class GameWorldManager {
    private final File worldsDir;
    private int activeSlot=WorldState.FN_EARTH;
    private Properties active=new Properties();

    public GameWorldManager(File gameDir){
        worldsDir=new File(gameDir,"worlds"); worldsDir.mkdirs();
    }

    private File dir(int fn){File d=new File(worldsDir,"fn"+fn+"-"+safe(WorldState.celestialName(fn)));d.mkdirs();return d;}
    private static String safe(String s){return s==null?"world":s.toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]+","-").replaceAll("^-|-$","");}
    private File props(int fn){return new File(dir(fn),"world.properties");}

    public void activate(WorldState w,int fn){
        activeSlot=(fn>=1&&fn<=12)?fn:WorldState.FN_EARTH;
        active=new Properties();
        File f=props(activeSlot);
        if(f.isFile())try(InputStream in=new FileInputStream(f)){active.load(in);}catch(IOException ignored){}
        boolean fresh=active.isEmpty();
        seed(activeSlot);
        w.worldBaseRadius=f(active,"base.radius",WorldState.BASE_DIAMETER_FT/2f);
        w.activeSphereRadius=w.worldBaseRadius;
        w.worldLongitudeResolution=i(active,"resolution.longitude",365);
        w.worldLatitudeResolution=i(active,"resolution.latitude",366);
        w.worldRadialResolution=i(active,"resolution.radial",1);
        w.worldGeometryRevision=l(active,"geometry.revision",1L);
        w.worldGeometryId=active.getProperty("geometry.id","fn"+activeSlot+"-base-v1");
        w.worldTimeMultiplier=d(active,"time.multiplier",1.0);
        w.worldGameTimeEpochMs=l(active,"time.game.epoch.ms",System.currentTimeMillis());
        w.worldRealTimeAnchorMs=System.currentTimeMillis();

        if(fresh){
            w.playerLatDeg=90f; w.playerAngleDeg=0f; w.playerAltitudeFeet=0f;
            w.bodyFacingYaw=0f; w.cameraYaw=180f; w.cameraPitch=25f;
        }else{
            w.playerLatDeg=f(active,"player.latitude",90f);
            w.playerAngleDeg=f(active,"player.longitude",0f);
            w.playerAltitudeFeet=f(active,"player.altitude",0f);
            w.bodyFacingYaw=f(active,"player.heading",0f);
            w.cameraYaw=f(active,"player.camera.yaw",180f);
            w.cameraPitch=f(active,"player.camera.pitch",25f);
        }
        saveActive(w);
    }

    private void seed(int fn){
        active.putIfAbsent("world.fn",String.valueOf(fn));
        active.putIfAbsent("world.name",WorldState.celestialName(fn));
        active.putIfAbsent("base.radius",String.valueOf(WorldState.BASE_DIAMETER_FT/2f));
        active.putIfAbsent("resolution.longitude","365");
        active.putIfAbsent("resolution.latitude","366");
        active.putIfAbsent("resolution.radial","1");
        active.putIfAbsent("geometry.revision","1");
        active.putIfAbsent("geometry.id","fn"+fn+"-base-v1");
        active.putIfAbsent("time.multiplier","1.0");
        active.putIfAbsent("time.game.epoch.ms",String.valueOf(System.currentTimeMillis()));
        active.putIfAbsent("surface.layer.default","protected-invisible");
        active.putIfAbsent("surface.layer.editable","offsets-from-default");
        active.putIfAbsent("objects.scale.reference","player");
    }

    public void captureLiveState(WorldState w){
        long now=System.currentTimeMillis();
        long elapsed=Math.max(0L,now-w.worldRealTimeAnchorMs);
        if(elapsed>0){
            w.worldGameTimeEpochMs += (long)(elapsed*w.worldTimeMultiplier);
            w.worldRealTimeAnchorMs=now;
        }
    }

    public void saveActive(WorldState w){
        captureLiveState(w);
        active.setProperty("base.radius",String.valueOf(w.worldBaseRadius));
        active.setProperty("resolution.longitude",String.valueOf(w.worldLongitudeResolution));
        active.setProperty("resolution.latitude",String.valueOf(w.worldLatitudeResolution));
        active.setProperty("resolution.radial",String.valueOf(w.worldRadialResolution));
        active.setProperty("geometry.revision",String.valueOf(w.worldGeometryRevision));
        active.setProperty("geometry.id",w.worldGeometryId);
        active.setProperty("time.multiplier",String.valueOf(w.worldTimeMultiplier));
        active.setProperty("time.game.epoch.ms",String.valueOf(w.worldGameTimeEpochMs));
        active.setProperty("player.latitude",String.valueOf(w.playerLatDeg));
        active.setProperty("player.longitude",String.valueOf(w.playerAngleDeg));
        active.setProperty("player.altitude",String.valueOf(w.playerAltitudeFeet));
        active.setProperty("player.heading",String.valueOf(w.bodyFacingYaw));
        active.setProperty("player.camera.yaw",String.valueOf(w.cameraYaw));
        active.setProperty("player.camera.pitch",String.valueOf(w.cameraPitch));
        try(OutputStream out=new FileOutputStream(props(activeSlot))){
            active.store(out,"GoddessMatrix Fn world. Base sphere is protected reference geometry; editable terrain is stored as offsets.");
        }catch(IOException ignored){}
        saveEditableOffsets(w);
    }

    private void saveEditableOffsets(WorldState w){
        File f=new File(dir(activeSlot),"surface-offsets.tsv");
        try(PrintWriter pw=new PrintWriter(new FileWriter(f))){
            pw.println("# lonIndex\\tlatIndex\\tradialOffsetFromProtectedBase");
            for(Map.Entry<String,Float> e:w.editableSurfaceOffsets.entrySet()) pw.println(e.getKey()+"\t"+e.getValue());
        }catch(IOException ignored){}
    }

    public File worldDir(){return dir(activeSlot);}
    public int activeSlot(){return activeSlot;}
    private static float f(Properties p,String k,float v){try{return Float.parseFloat(p.getProperty(k,String.valueOf(v)));}catch(Exception e){return v;}}
    private static int i(Properties p,String k,int v){try{return Integer.parseInt(p.getProperty(k,String.valueOf(v)));}catch(Exception e){return v;}}
    private static long l(Properties p,String k,long v){try{return Long.parseLong(p.getProperty(k,String.valueOf(v)));}catch(Exception e){return v;}}
    private static double d(Properties p,String k,double v){try{return Double.parseDouble(p.getProperty(k,String.valueOf(v)));}catch(Exception e){return v;}}
}
