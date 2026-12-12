package modular.game;

/*
 * FantasyStarmap
 *
 * Purpose:
 *   Builds the evolving fantasy star field from GoddessMatrix game/project
 *   files. File identity becomes star identity; file size contributes a
 *   distance/brightness relationship; directory relationships create clusters.
 *
 * Important:
 *   This is NOT a real astronomical catalogue. These are deliberately
 *   game-derived stars. The purpose is to make the sky personal, persistent,
 *   familiar-looking and fun while giving rendering/ray work stable anchors.
 *
 * Cached results are reusable but not immutable: source-file changes rebuild
 * affected stars, and render refinement may add detail to an existing view.
 */
import java.io.*;
import java.util.*;

public final class FantasyStarmap {
    public static final String DATA_MODE="FANTASY_GAME_DATA";
    public static final class Star {
        public final String id; public final double azimuth,elevation,distance,brightness;
        Star(String id,double a,double e,double d,double b){this.id=id;this.azimuth=a;this.elevation=e;this.distance=d;this.brightness=b;}
    }
    private final File root;
    private final List<Star> cache=new ArrayList<>();
    private long signature=Long.MIN_VALUE,lastScan=0;

    public FantasyStarmap(File gameDir){
        File modular=gameDir.getParentFile();
        root=(modular!=null&&modular.getParentFile()!=null)?modular.getParentFile():gameDir;
    }
    public List<Star> stars(){
        long now=System.currentTimeMillis();
        if(now-lastScan<3000&&!cache.isEmpty())return cache;
        lastScan=now; long sig=signature(root,0);
        if(sig==signature&&!cache.isEmpty())return cache;
        signature=sig;cache.clear();scan(root,root,0);
        return cache;
    }
    private void scan(File base,File f,int depth){
        if(cache.size()>=900||depth>5||f==null||!f.exists())return;
        if(f.isFile()){
            String rel=base.toPath().relativize(f.toPath()).toString();
            long h=1125899906842597L;for(char c:rel.toCharArray())h=31*h+c;
            double az=Math.floorMod(h,36000)/100.0;
            double el=(Math.floorMod(h/36000,14000)/100.0)-70.0;
            double dist=1.0+Math.log10(Math.max(1,f.length()));
            double bright=Math.max(.15,Math.min(1.0,.25+Math.log10(Math.max(1,f.length()))*.10));
            cache.add(new Star(rel,az,el,dist,bright));return;
        }
        File[] a=f.listFiles();if(a==null)return;
        Arrays.sort(a,Comparator.comparing(File::getName));
        for(File x:a){String n=x.getName();if(n.equals(".git")||n.equals("venv")||n.equals("__pycache__"))continue;scan(base,x,depth+1);}
    }
    private long signature(File f,int depth){
        if(f==null||!f.exists()||depth>3)return 0; if(f.isFile())return f.length()^f.lastModified();
        long s=f.lastModified();File[] a=f.listFiles();if(a!=null)for(File x:a)s=31*s+signature(x,depth+1);return s;
    }
}
