package modular.game;

/*
 * GameInventorySystem.java
 *
 * Canonical inventory + placement example for generated world objects.
 * Item 1 is intentionally a verified reference object so future AI-created
 * objects have a stable geometry/provenance/placement target to compare with.
 */

import javax.swing.*;
import java.awt.*;
import java.awt.event.*;
import java.awt.image.BufferedImage;
import java.io.*;
import java.util.*;
import javax.imageio.ImageIO;

public class GameInventorySystem {
    public static final int NONE=0, SELECTED=1, PLACED=2;

    public static final class ItemDef {
        public final String id,name,semantic,credit,creatorId,creatorMark;
        public final String[] emojiCandidates;
        public ItemDef(String id,String name,String semantic,String credit,String creatorId,String creatorMark,String...emojiCandidates){
            this.id=id;this.name=name;this.semantic=semantic;this.credit=credit;
            this.creatorId=creatorId==null?"":creatorId; this.creatorMark=creatorMark==null?"":creatorMark;
            this.emojiCandidates=emojiCandidates;
        }
    }
    private static final class PlacedItem {
        final ItemDef def; final float nx,ny,nz,scale;
        PlacedItem(ItemDef d,float nx,float ny,float nz,float scale){this.def=d;this.nx=nx;this.ny=ny;this.nz=nz;this.scale=scale;}
    }

    private final File gameDir;
    private final java.util.List<ItemDef> inventory=new ArrayList<>();
    private final java.util.List<PlacedItem> placed=new ArrayList<>();
    private ItemDef selected;
    private boolean placementActive=false;
    private float placementScale=1.0f;
    private float previewNx=0f,previewNy=0f,previewNz=1f;
    private boolean previewValid=false;
    private final Map<String,BufferedImage> generatedIcons=new HashMap<>();
    private int hoverSlot=-1;

    public GameInventorySystem(File gameDir){
        this.gameDir=gameDir;
        inventory.add(new ItemDef("reference-table","Reference Table","table furniture placeable",
            "Built-in verified generation example • concept/provenance demonstration: ChatGPT / OpenAI",
            "openai-chatgpt","◎ ChatGPT"));
        ensureGeneratedIcon(inventory.get(0));
    }

    public boolean isPlacementActive(){return placementActive;}
    public String selectedName(){return selected==null?"":selected.name;}
    public float getPlacementScale(){return placementScale;}
    public void cancelPlacement(){placementActive=false;previewValid=false;}

    public void updatePointer(int mx,int my,WorldState world,int W,int H){
        hoverSlot=hotbarSlotAt(mx,my,W,H);
        if(placementActive) previewValid=pickSphere(mx,my,world,W,H);
    }

    public int handleClick(int mx,int my,WorldState world,int W,int H,boolean panelsVisible){
        int slot=hotbarSlotAt(mx,my,W,H);
        if(slot>=0 && slot<inventory.size()){
            selected=inventory.get(slot); placementActive=true; previewValid=false;
            return SELECTED;
        }
        if(placementActive && !panelsVisible){
            if(pickSphere(mx,my,world,W,H)){
                placed.add(new PlacedItem(selected,previewNx,previewNy,previewNz,placementScale));
                placementActive=false; previewValid=false;
                return PLACED;
            }
        }
        return NONE;
    }

    public boolean handleWheel(MouseWheelEvent e){
        if(!placementActive)return false;
        float factor=(float)Math.pow(1.10,-e.getPreciseWheelRotation());
        placementScale=Math.max(0.20f,Math.min(5.0f,placementScale*factor));
        return true;
    }

    public void render(Graphics2D g,WorldState world,int W,int H,boolean panelsVisible){
        for(PlacedItem p:placed) drawTable(g,world,W,H,p,false);
        if(placementActive && previewValid && selected!=null)
            drawTable(g,world,W,H,new PlacedItem(selected,previewNx,previewNy,previewNz,placementScale),true);
        renderHotbar(g,W,H,panelsVisible);
        if(placementActive){
            g.setFont(new Font("Monospaced",Font.PLAIN,10));
            String t="PLACE: "+selected.name+"  •  wheel=size "+String.format(Locale.ROOT,"%.2fx",placementScale)+"  •  click surface  •  ESC cancel";
            FontMetrics fm=g.getFontMetrics(); int x=Math.max(8,(W-fm.stringWidth(t))/2), y=H-74;
            g.setColor(new Color(0,0,0,150));g.fillRoundRect(x-7,y-13,fm.stringWidth(t)+14,18,8,8);
            g.setColor(new Color(250,205,104,225));g.drawString(t,x,y);
        }
    }

    private void renderHotbar(Graphics2D g,int W,int H,boolean panelsVisible){
        final int slots=6, d=44, gap=8, total=slots*d+(slots-1)*gap;
        int x0=(W-total)/2, cy=H-(panelsVisible?38:30);
        for(int i=0;i<slots;i++){
            int x=x0+i*(d+gap), y=cy-d/2;
            boolean occupied=i<inventory.size(), sel=occupied&&inventory.get(i)==selected;
            g.setColor(new Color(5,8,18,sel?235:190));g.fillOval(x,y,d,d);
            g.setStroke(new BasicStroke(sel?2.2f:1.1f));
            g.setColor(sel?new Color(250,205,104,235):new Color(157,80,187,180));g.drawOval(x,y,d,d);
            g.setFont(new Font("Monospaced",Font.BOLD,8));g.setColor(new Color(220,235,255,180));g.drawString(String.valueOf(i+1),x+4,y+10);
            if(occupied) drawItemIcon(g,inventory.get(i),x+6,y+6,d-12,d-12);
            if(i==hoverSlot&&occupied){
                String tt=inventory.get(i).name+" — "+inventory.get(i).credit;
                g.setFont(new Font("Monospaced",Font.PLAIN,8)); FontMetrics fm=g.getFontMetrics();
                int tw=Math.min(W-20,fm.stringWidth(tt)+12), tx=Math.max(10,Math.min(W-tw-10,x+d/2-tw/2)), ty=y-24;
                g.setColor(new Color(4,6,12,230));g.fillRoundRect(tx,ty,tw,18,6,6);g.setColor(new Color(220,235,255,220));
                String shown=tt;while(shown.length()>4&&fm.stringWidth(shown)>tw-10)shown=shown.substring(0,shown.length()-1);g.drawString(shown,tx+5,ty+12);
            }
        }
    }

    private int hotbarSlotAt(int mx,int my,int W,int H){
        final int slots=6,d=44,gap=8,total=slots*d+(slots-1)*gap;int x0=(W-total)/2,cy=H-30;
        // E panel shifts only a few pixels; accept both hotbar vertical bands.
        for(int shift:new int[]{0,-8}) for(int i=0;i<slots;i++){int x=x0+i*(d+gap),y=cy+shift-d/2;double dx=mx-(x+d/2.0),dy=my-(y+d/2.0);if(dx*dx+dy*dy<=(d*d/4.0))return i;}
        return -1;
    }

    private String systemEmoji(ItemDef d){
        if(d.emojiCandidates==null)return null;
        Font f=new Font("Dialog",Font.PLAIN,24);
        for(String e:d.emojiCandidates) if(e!=null&&!e.isEmpty()&&f.canDisplayUpTo(e)==-1)return e;
        return null;
    }

    private void drawItemIcon(Graphics2D g,ItemDef d,int x,int y,int w,int h){
        String emoji=systemEmoji(d);
        if(emoji!=null){g.setFont(new Font("Dialog",Font.PLAIN,Math.max(16,h-3)));FontMetrics fm=g.getFontMetrics();g.drawString(emoji,x+(w-fm.stringWidth(emoji))/2,y+h-3);return;}
        BufferedImage img=generatedIcons.get(d.id);
        if(img!=null){g.drawImage(img,x,y,w,h,null);return;}
        // final in-process fallback if Python is unavailable
        g.setColor(new Color(145,92,50));g.fillRect(x+3,y+6,w-6,7);g.fillRect(x+5,y+13,4,h-15);g.fillRect(x+w-9,y+13,4,h-15);
    }

    private void ensureGeneratedIcon(ItemDef d){
        if(systemEmoji(d)!=null)return;
        try{
            File dir=new File(gameDir,"state/item-icons");dir.mkdirs();File png=new File(dir,d.id+".png");
            if(!png.isFile()){
                File script=new File(gameDir,"generate_item_icon.py");
                if(script.isFile()){
                    Process p=new ProcessBuilder("python3",script.getAbsolutePath(),png.getAbsolutePath(),d.semantic).redirectErrorStream(true).start();
                    try{p.getInputStream().readAllBytes();}catch(Exception ignored){} p.waitFor();
                }
            }
            if(png.isFile())generatedIcons.put(d.id,ImageIO.read(png));
        }catch(Exception ignored){}
    }

    private boolean pickSphere(int mx,int my,WorldState w,int W,int H){
        if(W<=0||H<=0)return false; WorldState.SystemPlanet planet=w.planets[w.activePlanet];if(planet==null)return false;
        float[] cam=w.camPos,tgt=w.camTarget,fwd=norm(sub(tgt,cam));
        float lat=(float)Math.toRadians(w.playerLatDeg),ang=(float)Math.toRadians(w.playerAngleDeg);
        float[] playerUp={(float)(Math.cos(lat)*Math.sin(ang)),(float)Math.sin(lat),(float)(Math.cos(lat)*Math.cos(ang))};
        float[] right=norm(cross(fwd,playerUp)),up=cross(right,fwd);
        float aspect=(float)W/Math.max(1,H),tan=(float)Math.tan(Math.toRadians(w.camFOV*.5));
        float nx=(2f*mx/W-1f)*aspect*tan,ny=(1f-2f*my/H)*tan;
        float[] rd=norm(new float[]{fwd[0]+right[0]*nx+up[0]*ny,fwd[1]+right[1]*nx+up[1]*ny,fwd[2]+right[2]*nx+up[2]*ny});
        float b=2f*dot(cam,rd),c=dot(cam,cam)-planet.coreRadius*planet.coreRadius,disc=b*b-4*c;if(disc<0)return false;
        float t=(-b-(float)Math.sqrt(disc))/2f;if(t<0)t=(-b+(float)Math.sqrt(disc))/2f;if(t<0)return false;
        float[] hit={cam[0]+rd[0]*t,cam[1]+rd[1]*t,cam[2]+rd[2]*t};float[] n=norm(hit);previewNx=n[0];previewNy=n[1];previewNz=n[2];return true;
    }

    private void drawTable(Graphics2D g,WorldState w,int W,int H,PlacedItem p,boolean ghost){
        WorldState.SystemPlanet planet=w.planets[w.activePlanet];if(planet==null)return;float R=planet.coreRadius,s=p.scale;
        float[] n={p.nx,p.ny,p.nz};float[] ref=Math.abs(n[1])<.85f?new float[]{0,1,0}:new float[]{1,0,0};float[] u=norm(cross(ref,n));float[] v=norm(cross(n,u));
        float halfW=1.45f*s,halfD=.78f*s,legH=1.55f*s,topT=.16f*s,in=.18f*s;
        float[][] bottoms=new float[4][],tops=new float[4][];int q=0;
        for(int sx:new int[]{-1,1})for(int sz:new int[]{-1,1}){
            float ox=sx*(halfW-in),oz=sz*(halfD-in);float[] raw=add(scale(n,R),add(scale(u,ox),scale(v,oz)));bottoms[q]=scale(norm(raw),R+.02f);tops[q]=add(bottoms[q],scale(n,legH));q++;
        }
        float[] tc=scale(n,R+legH+topT);float[][] corners={add(tc,add(scale(u,-halfW),scale(v,-halfD))),add(tc,add(scale(u,halfW),scale(v,-halfD))),add(tc,add(scale(u,halfW),scale(v,halfD))),add(tc,add(scale(u,-halfW),scale(v,halfD)))};
        Point[] cp=new Point[4];for(int i=0;i<4;i++)cp[i]=project(w,corners[i],W,H);for(Point x:cp)if(x==null)return;
        int alpha=ghost?115:235;g.setStroke(new BasicStroke(Math.max(1f,3f*s)));
        for(int i=0;i<4;i++){Point a=project(w,bottoms[i],W,H),b=project(w,tops[i],W,H);if(a!=null&&b!=null){g.setColor(new Color(92,55,30,alpha));g.drawLine(a.x,a.y,b.x,b.y);}}
        Polygon poly=new Polygon();for(Point x:cp)poly.addPoint(x.x,x.y);g.setColor(new Color(145,92,50,ghost?90:225));g.fillPolygon(poly);g.setColor(new Color(224,177,108,alpha));g.setStroke(new BasicStroke(ghost?1.2f:1.8f));g.drawPolygon(poly);
        Point logo=project(w,add(tc,scale(n,.03f)),W,H);if(logo!=null){g.setFont(new Font("SansSerif",Font.BOLD,Math.max(7,(int)(9*s))));String mark=(p.def.creatorMark==null||p.def.creatorMark.isBlank())?"◇":p.def.creatorMark;FontMetrics fm=g.getFontMetrics();g.setColor(new Color(225,245,235,ghost?100:220));g.drawString(mark,logo.x-fm.stringWidth(mark)/2,logo.y+3);}
    }

    private Point project(WorldState w,float[] p,int W,int H){
        float[] cam=w.camPos,fwd=norm(sub(w.camTarget,cam));float lat=(float)Math.toRadians(w.playerLatDeg),ang=(float)Math.toRadians(w.playerAngleDeg);float[] pu={(float)(Math.cos(lat)*Math.sin(ang)),(float)Math.sin(lat),(float)(Math.cos(lat)*Math.cos(ang))};float[] r=norm(cross(fwd,pu)),up=cross(r,fwd),d=sub(p,cam);float z=dot(d,fwd);if(z<=.05f)return null;float x=dot(d,r),y=dot(d,up),tan=(float)Math.tan(Math.toRadians(w.camFOV*.5)),aspect=(float)W/Math.max(1,H);int sx=(int)(W*.5f+(x/(z*tan*aspect))*W*.5f),sy=(int)(H*.5f-(y/(z*tan))*H*.5f);return new Point(sx,sy);
    }

    private static float[] add(float[]a,float[]b){return new float[]{a[0]+b[0],a[1]+b[1],a[2]+b[2]};}
    private static float[] sub(float[]a,float[]b){return new float[]{a[0]-b[0],a[1]-b[1],a[2]-b[2]};}
    private static float[] scale(float[]a,float s){return new float[]{a[0]*s,a[1]*s,a[2]*s};}
    private static float dot(float[]a,float[]b){return a[0]*b[0]+a[1]*b[1]+a[2]*b[2];}
    private static float[] cross(float[]a,float[]b){return new float[]{a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]};}
    private static float[] norm(float[]a){float l=(float)Math.sqrt(dot(a,a));return l<1e-6f?new float[]{0,0,1}:scale(a,1f/l);}
}
