package modular.game;

/*
 * GameGraphicsSettings.java
 *
 * Hardware-aware graphics/profile controller for GoddessMatrix Game.
 * Java2D is the active renderer today, so visual quality/governor controls are
 * applied immediately while processing-device selections are retained as the
 * stable policy surface for a future Vulkan/OpenCL/CUDA/ROCm compute backend.
 */

import javax.swing.*;
import java.awt.*;
import java.awt.event.MouseEvent;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.List;

public class GameGraphicsSettings {
    private static final String SLOT_AUTO="1", SLOT_USER_A="2", SLOT_USER_B="3", SLOT_USER_C="4", SLOT_WORK="5";
    private final File stateDir, settingsFile, profilesFile;
    private final Properties cfg=new Properties(), profiles=new Properties();
    private final List<Device> devices=new ArrayList<>();
    private volatile double fpsEma=30.0;
    private volatile long lastFrameNs=0L, lowSinceMs=0L;
    private volatile boolean recoveryVisible=false, recoveryUsed=false, recoveryHover=false;
    private String loadedProfile="1";

    public static final class Device {
        public final String id,name,vendor; public final boolean cpu;
        Device(String id,String name,String vendor,boolean cpu){this.id=id;this.name=name;this.vendor=vendor;this.cpu=cpu;}
        public String toString(){return name+" ["+vendor+"]";}
    }

    public GameGraphicsSettings(File gameDir){
        stateDir=new File(gameDir,"state"); stateDir.mkdirs();
        settingsFile=new File(stateDir,"graphics-settings.properties");
        profilesFile=new File(stateDir,"graphics-profiles.properties");
        seedDefaults(); load(); detectDevices(); ensureSelections(); ensureProfiles(); applyRuntime();
    }

    private void seedDefaults(){
        cfg.setProperty("AutoBalance","true"); cfg.setProperty("AdaptiveQuality","true");
        cfg.setProperty("AntiAliasing","true"); cfg.setProperty("TargetFPS","30");
        cfg.setProperty("QualityMultiplier","1.0"); cfg.setProperty("GraphicsPreset","auto");
        cfg.setProperty("SelectedDevices",""); cfg.setProperty("BaseProfile","1");
        cfg.setProperty("RecoveryUsed","false"); cfg.setProperty("RecoveryFPSTarget","5"); cfg.setProperty("InternalRenderScale","1.0"); cfg.setProperty("RaySampleScale","1.0");
    }
    private void load(){
        loadProps(settingsFile,cfg); loadProps(profilesFile,profiles);
        recoveryUsed=Boolean.parseBoolean(cfg.getProperty("RecoveryUsed","false"));
        loadedProfile=cfg.getProperty("BaseProfile","1");
    }
    private void loadProps(File f,Properties p){if(!f.isFile())return;try(InputStream in=new FileInputStream(f)){Properties x=new Properties();x.load(in);for(String k:x.stringPropertyNames())p.setProperty(k,x.getProperty(k));}catch(Exception ignored){}}
    private void save(){saveProps(settingsFile,cfg,"GoddessMatrix game graphics settings");saveProps(profilesFile,profiles,"GoddessMatrix graphics profile slots: 1 and 5 are system-owned; 2-4 are user-owned");}
    private void saveProps(File f,Properties p,String c){try(OutputStream out=new FileOutputStream(f)){p.store(out,c);}catch(Exception ignored){}}

    private static String run(String...cmd){try{Process p=new ProcessBuilder(cmd).redirectErrorStream(true).start();byte[] b=p.getInputStream().readAllBytes();p.waitFor();return new String(b,StandardCharsets.UTF_8);}catch(Exception e){return "";}}
    private void detectDevices(){
        devices.clear(); devices.add(new Device("cpu","CPU ("+Runtime.getRuntime().availableProcessors()+" threads)","CPU",true));
        String os=System.getProperty("os.name","").toLowerCase(Locale.ROOT);
        if(os.contains("linux")){
            String out=run("sh","-c","command -v lspci >/dev/null 2>&1 && lspci -mm | grep -Ei 'VGA|3D controller|Display controller' || true");
            int n=0; for(String line:out.split("\\R")){if(line.isBlank())continue;String low=line.toLowerCase(Locale.ROOT);String vendor=low.contains("nvidia")?"NVIDIA":(low.contains("amd")||low.contains("ati")?"AMD":(low.contains("intel")?"Intel":"GPU"));String name=line.replace('\t',' ').replaceAll("\\s+"," ").trim();devices.add(new Device("gpu"+(n++),name,vendor,false));}
        }
        if(devices.size()==1){
            GraphicsEnvironment ge=GraphicsEnvironment.getLocalGraphicsEnvironment(); int n=0;
            for(GraphicsDevice gd:ge.getScreenDevices()) devices.add(new Device("display"+(n++),gd.getIDstring(),"Display GPU",false));
        }
    }
    private void ensureSelections(){if(!cfg.getProperty("SelectedDevices","").isBlank())return;StringJoiner j=new StringJoiner(",");for(Device d:devices)j.add(d.id);cfg.setProperty("SelectedDevices",j.toString());}
    private Set<String> selected(){return new LinkedHashSet<>(Arrays.asList(cfg.getProperty("SelectedDevices","").split(",")));}
    private void setSelected(Set<String>s){cfg.setProperty("SelectedDevices",String.join(",",s));}

    private void ensureProfiles(){
        if(!profiles.containsKey("slot.1.name")){profiles.setProperty("slot.1.name","Auto-Optimized Default");saveCurrentToSlot(SLOT_AUTO,"Auto-Optimized Default",false);}
        if(!profiles.containsKey("slot.2.name"))profiles.setProperty("slot.2.name","Balanced");
        if(!profiles.containsKey("slot.3.name"))profiles.setProperty("slot.3.name","Quiet");
        if(!profiles.containsKey("slot.4.name"))profiles.setProperty("slot.4.name","Cinematic");
        if(!profiles.containsKey("slot.5.name"))profiles.setProperty("slot.5.name","Current Modified Profile");
        saveCurrentToSlot(SLOT_WORK,"Current Modified Profile",false); save();
    }
    private static final String[] PROFILE_KEYS={"AutoBalance","AdaptiveQuality","AntiAliasing","TargetFPS","RecoveryFPSTarget","QualityMultiplier","GraphicsPreset","InternalRenderScale","RaySampleScale","SelectedDevices"};
    private void saveCurrentToSlot(String slot,String name,boolean write){profiles.setProperty("slot."+slot+".name",name);for(String k:PROFILE_KEYS)profiles.setProperty("slot."+slot+"."+k,cfg.getProperty(k,""));if(write)save();}
    private void loadSlot(String slot){for(String k:PROFILE_KEYS){String v=profiles.getProperty("slot."+slot+"."+k);if(v!=null)cfg.setProperty(k,v);}loadedProfile=slot;cfg.setProperty("BaseProfile",slot);saveCurrentToSlot(SLOT_WORK,"Current Modified Profile",false);applyRuntime();save();}
    private void markModified(){if(!SLOT_WORK.equals(loadedProfile)){cfg.setProperty("BaseProfile",loadedProfile);}saveCurrentToSlot(SLOT_WORK,"Current Modified Profile",false);save();}

    public void applyGraphicsHints(Graphics2D g){
        boolean aa=Boolean.parseBoolean(cfg.getProperty("AntiAliasing","true"));
        g.setRenderingHint(RenderingHints.KEY_ANTIALIASING,aa?RenderingHints.VALUE_ANTIALIAS_ON:RenderingHints.VALUE_ANTIALIAS_OFF);
        g.setRenderingHint(RenderingHints.KEY_TEXT_ANTIALIASING,aa?RenderingHints.VALUE_TEXT_ANTIALIAS_ON:RenderingHints.VALUE_TEXT_ANTIALIAS_OFF);
        g.setRenderingHint(RenderingHints.KEY_RENDERING,Boolean.parseBoolean(cfg.getProperty("AdaptiveQuality","true"))?RenderingHints.VALUE_RENDER_SPEED:RenderingHints.VALUE_RENDER_QUALITY);
    }
    private void applyRuntime(){
        try{OptimizeRender.Governor.setTargetFPS(Double.parseDouble(cfg.getProperty("TargetFPS","30")));}catch(Exception ignored){}
        try{OptimizeRender.Governor.setAdaptiveEnabled(Boolean.parseBoolean(cfg.getProperty("AdaptiveQuality","true")));OptimizeRender.Governor.setQualityMultiplier(Double.parseDouble(cfg.getProperty("QualityMultiplier","1.0")));}catch(Throwable ignored){}
    }

    public void noteFrame(){
        long now=System.nanoTime(); if(lastFrameNs!=0){double fps=1_000_000_000.0/Math.max(1,now-lastFrameNs);fpsEma=fpsEma*0.90+fps*0.10;OptimizeRender.Governor.reportFPS(fpsEma);}lastFrameNs=now;
        long ms=System.currentTimeMillis(); if(fpsEma<2.0){if(lowSinceMs==0)lowSinceMs=ms;if(ms-lowSinceMs>=3000)recoveryVisible=true;}else{lowSinceMs=0;double rt=5.0;try{rt=Double.parseDouble(cfg.getProperty("RecoveryFPSTarget","5"));}catch(Exception ignored){}if(!recoveryUsed&&fpsEma>rt)recoveryVisible=false;}
    }
    private Polygon triangle(int w){int m=10,s=22,x=w-m-s,y=m;return new Polygon(new int[]{x+s,x+s,x},new int[]{y,y+s,y},3);}
    public void renderRecoveryTriangle(Graphics2D g,int w,int h){if(!(recoveryVisible||recoveryUsed))return;Polygon p=triangle(w);g.setColor(new Color(255,210,40,recoveryHover?165:95));g.fillPolygon(p);g.setColor(new Color(255,235,120,recoveryHover?210:120));g.drawPolygon(p);}
    public void updateRecoveryHover(int x,int y,int w){recoveryHover=(recoveryVisible||recoveryUsed)&&triangle(w).contains(x,y);}
    public boolean handleRecoveryClick(MouseEvent e,Component parent){if(!(recoveryVisible||recoveryUsed)||!triangle(parent.getWidth()).contains(e.getX(),e.getY()))return false;if(SwingUtilities.isRightMouseButton(e))showDialog(parent);else autoOptimize(true);return true;}

    private int capacityScore(){int score=0;Set<String> sel=selected();for(Device d:devices)if(sel.contains(d.id)){if(d.cpu)score+=Math.min(30,Runtime.getRuntime().availableProcessors()*2);else if("NVIDIA".equals(d.vendor)||"AMD".equals(d.vendor))score+=80;else if("Intel".equals(d.vendor))score+=45;else score+=35;}return score;}
    public void autoOptimize(boolean fromRecovery){
        if(fromRecovery){saveCurrentToSlot(SLOT_WORK,"Current Modified Profile",false);recoveryUsed=true;cfg.setProperty("RecoveryUsed","true");}
        int score=capacityScore(); double q=score>=120?2.0:(score>=70?1.25:(score>=35?0.8:0.45)); int fps=score>=70?60:30;
        cfg.setProperty("GraphicsPreset","auto");cfg.setProperty("AdaptiveQuality","true");
        if(fromRecovery){
            // Recovery preserves features first: lower internal resolution and ray/sample work
            // before disabling AA/effects. Default goal is merely a usable 5 FPS escape state.
            double rs=parseDouble(cfg.getProperty("InternalRenderScale","1.0"),1.0);
            double rays=parseDouble(cfg.getProperty("RaySampleScale","1.0"),1.0);
            cfg.setProperty("InternalRenderScale",String.valueOf(Math.max(0.45,rs*0.80)));
            cfg.setProperty("RaySampleScale",String.valueOf(Math.max(0.20,rays*0.70)));
            cfg.setProperty("QualityMultiplier",String.valueOf(Math.max(0.35,parseDouble(cfg.getProperty("QualityMultiplier","1.0"),1.0)*0.85)));
        }else{
            cfg.setProperty("AntiAliasing",score>=35?"true":"false");cfg.setProperty("TargetFPS",String.valueOf(fps));cfg.setProperty("QualityMultiplier",String.valueOf(q));
        }
        for(String k:PROFILE_KEYS)profiles.setProperty("slot.1."+k,cfg.getProperty(k,""));
        loadedProfile=SLOT_AUTO;cfg.setProperty("BaseProfile",SLOT_AUTO);applyRuntime();save();
    }

    private static double parseDouble(String s,double d){try{return Double.parseDouble(s);}catch(Exception e){return d;}}
    public double getRecoveryTargetFPS(){return parseDouble(cfg.getProperty("RecoveryFPSTarget","5"),5.0);}
    public double getInternalRenderScale(){return parseDouble(cfg.getProperty("InternalRenderScale","1.0"),1.0);}
    public double getRaySampleScale(){return parseDouble(cfg.getProperty("RaySampleScale","1.0"),1.0);}

    private String deviceLabel(String id){for(Device d:devices)if(d.id.equals(id))return d.toString();return id;}
    private String renderDevice(Component parent){try{GraphicsConfiguration gc=parent.getGraphicsConfiguration();return gc==null?"Unknown display":gc.getDevice().getIDstring();}catch(Exception e){return "Unknown display";}}
    private String profileLabel(String slot){String name=profiles.getProperty("slot."+slot+".name",slot);if(slot.equals(SLOT_AUTO))return "1. "+name+" [SYSTEM]";if(slot.equals(SLOT_WORK))return "5. "+name+" [SYSTEM]";return slot+". "+name;}

    public void showDialog(Component parent){
        detectDevices(); ensureSelections();
        JDialog d=new JDialog(SwingUtilities.getWindowAncestor(parent),"Graphics Settings",Dialog.ModalityType.APPLICATION_MODAL);
        d.setDefaultCloseOperation(WindowConstants.DISPOSE_ON_CLOSE);
        JPanel root=new JPanel(new BorderLayout(8,8));root.setBorder(BorderFactory.createEmptyBorder(10,10,10,10));
        JPanel top=new JPanel();top.setLayout(new BoxLayout(top,BoxLayout.Y_AXIS));
        top.add(new JLabel("Render device: "+renderDevice(parent)+" (follows the display containing GoddessMatrix)"));
        top.add(new JLabel("Compute backend: Java2D now; selected device policy is retained for multi-GPU backend dispatch."));
        JCheckBox autoBalance=new JCheckBox("Auto Balance selected processing devices",Boolean.parseBoolean(cfg.getProperty("AutoBalance","true")));top.add(autoBalance);
        JPanel devs=new JPanel();devs.setLayout(new BoxLayout(devs,BoxLayout.Y_AXIS));devs.setBorder(BorderFactory.createTitledBorder("Processing devices (enabled + priority)"));
        Map<String,JCheckBox> checks=new LinkedHashMap<>();Set<String> sel=selected();
        for(Device dv:devices){JCheckBox cb=new JCheckBox(dv.toString(),sel.contains(dv.id));checks.put(dv.id,cb);devs.add(cb);}
        DefaultListModel<String> priorityModel=new DefaultListModel<>();
        java.util.List<String> priorityIds=new ArrayList<>();
        for(String id:cfg.getProperty("SelectedDevices","").split(","))if(!id.isBlank()&&checks.containsKey(id)){priorityIds.add(id);priorityModel.addElement(deviceLabel(id));}
        for(Device dv:devices)if(!priorityIds.contains(dv.id)){priorityIds.add(dv.id);priorityModel.addElement(deviceLabel(dv.id));}
        JList<String> priorityList=new JList<>(priorityModel);priorityList.setVisibleRowCount(Math.min(5,Math.max(2,devices.size())));
        JPanel priorityButtons=new JPanel(new FlowLayout(FlowLayout.LEFT,4,0));JButton upDev=new JButton("↑");JButton downDev=new JButton("↓");
        priorityButtons.add(new JLabel("Top enabled device is preferred first:"));priorityButtons.add(upDev);priorityButtons.add(downDev);
        devs.add(new JScrollPane(priorityList));devs.add(priorityButtons);
        upDev.addActionListener(e->{int i=priorityList.getSelectedIndex();if(i>0){String id=priorityIds.remove(i);priorityIds.add(i-1,id);String s=priorityModel.remove(i);priorityModel.add(i-1,s);priorityList.setSelectedIndex(i-1);}});
        downDev.addActionListener(e->{int i=priorityList.getSelectedIndex();if(i>=0&&i<priorityIds.size()-1){String id=priorityIds.remove(i);priorityIds.add(i+1,id);String s=priorityModel.remove(i);priorityModel.add(i+1,s);priorityList.setSelectedIndex(i+1);}});
        top.add(devs);
        JPanel quality=new JPanel(new GridLayout(0,2,6,4));quality.setBorder(BorderFactory.createTitledBorder("Graphics"));
        JComboBox<String> preset=new JComboBox<>(new String[]{"Auto","Low","Medium","High","Ultra","Custom"});preset.setSelectedItem(cap(cfg.getProperty("GraphicsPreset","auto")));quality.add(new JLabel("Preset"));quality.add(preset);
        JCheckBox adaptive=new JCheckBox("Adaptive quality",Boolean.parseBoolean(cfg.getProperty("AdaptiveQuality","true")));quality.add(adaptive);quality.add(new JLabel(""));
        JCheckBox aa=new JCheckBox("Anti-aliasing",Boolean.parseBoolean(cfg.getProperty("AntiAliasing","true")));quality.add(aa);quality.add(new JLabel(""));
        JComboBox<String> fps=new JComboBox<>(new String[]{"15","30","60","90","120","144"});fps.setEditable(true);fps.setSelectedItem(cfg.getProperty("TargetFPS","30"));quality.add(new JLabel("Target FPS"));quality.add(fps);
        JComboBox<String> recoveryFps=new JComboBox<>(new String[]{"3","5","8","10","15","20"});recoveryFps.setEditable(true);recoveryFps.setSelectedItem(cfg.getProperty("RecoveryFPSTarget","5"));quality.add(new JLabel("Triangle recovery FPS"));quality.add(recoveryFps);
        JSlider qm=new JSlider(25,300,(int)(Double.parseDouble(cfg.getProperty("QualityMultiplier","1.0"))*100));qm.setMajorTickSpacing(50);qm.setPaintTicks(true);qm.setPaintLabels(true);quality.add(new JLabel("Quality %"));quality.add(qm);top.add(quality);

        DefaultListModel<String> lm=new DefaultListModel<>();for(int i=1;i<=5;i++)lm.addElement(profileLabel(String.valueOf(i)));JList<String> list=new JList<>(lm);list.setSelectionMode(ListSelectionModel.SINGLE_SELECTION);list.setSelectedIndex(Math.max(0,Integer.parseInt(loadedProfile)-1));JPanel prof=new JPanel(new BorderLayout());prof.setBorder(BorderFactory.createTitledBorder("Graphics profiles"));prof.add(new JScrollPane(list),BorderLayout.CENTER);
        JPanel profBtns=new JPanel();JButton load=new JButton("Load");JButton rename=new JButton("Rename");JButton clear=new JButton("Clear");profBtns.add(load);profBtns.add(rename);profBtns.add(clear);prof.add(profBtns,BorderLayout.SOUTH);
        load.addActionListener(e->{int i=list.getSelectedIndex()+1;if(i>0){loadSlot(String.valueOf(i));d.dispose();showDialog(parent);}});
        rename.addActionListener(e->{int i=list.getSelectedIndex()+1;if(i<2||i>4){Toolkit.getDefaultToolkit().beep();return;}String slot=String.valueOf(i);String name=JOptionPane.showInputDialog(d,"Preset name:",profiles.getProperty("slot."+slot+".name","Preset "+slot));if(name!=null&&!name.trim().isEmpty()){profiles.setProperty("slot."+slot+".name",name.trim());save();lm.set(i-1,profileLabel(slot));}});
        clear.addActionListener(e->{int i=list.getSelectedIndex()+1;if(i<2||i>4){Toolkit.getDefaultToolkit().beep();return;}String slot=String.valueOf(i);for(String k:PROFILE_KEYS)profiles.remove("slot."+slot+"."+k);profiles.setProperty("slot."+slot+".name","Preset "+slot);save();lm.set(i-1,profileLabel(slot));});

        JSplitPane split=new JSplitPane(JSplitPane.VERTICAL_SPLIT,new JScrollPane(top),prof);split.setResizeWeight(.72);root.add(split,BorderLayout.CENTER);
        JPanel buttons=new JPanel();JButton apply=new JButton("Apply");JButton savePreset=new JButton("Save");JButton optimize=new JButton("Auto Optimize");JButton cancel=new JButton("Cancel");buttons.add(optimize);buttons.add(apply);buttons.add(savePreset);buttons.add(cancel);root.add(buttons,BorderLayout.SOUTH);
        Runnable collect=()->{Set<String>x=new LinkedHashSet<>();for(String id:priorityIds){JCheckBox cb=checks.get(id);if(cb!=null&&cb.isSelected())x.add(id);}if(x.isEmpty()){x.add("cpu");JCheckBox c=checks.get("cpu");if(c!=null)c.setSelected(true);}setSelected(x);cfg.setProperty("AutoBalance",String.valueOf(autoBalance.isSelected()));cfg.setProperty("AdaptiveQuality",String.valueOf(adaptive.isSelected()));cfg.setProperty("AntiAliasing",String.valueOf(aa.isSelected()));cfg.setProperty("TargetFPS",String.valueOf(fps.getSelectedItem()));cfg.setProperty("RecoveryFPSTarget",String.valueOf(recoveryFps.getSelectedItem()));cfg.setProperty("QualityMultiplier",String.valueOf(qm.getValue()/100.0));cfg.setProperty("GraphicsPreset",String.valueOf(preset.getSelectedItem()).toLowerCase(Locale.ROOT));markModified();applyRuntime();};
        apply.addActionListener(e->{collect.run();});
        optimize.addActionListener(e->{collect.run();autoOptimize(false);d.dispose();showDialog(parent);});
        savePreset.addActionListener(e->{collect.run();String[] opts={profileLabel("2"),profileLabel("3"),profileLabel("4")};String pick=(String)JOptionPane.showInputDialog(d,"Save current configuration to:","Save Graphics Preset",JOptionPane.PLAIN_MESSAGE,null,opts,opts[0]);if(pick==null)return;int slot=pick.startsWith("2.")?2:(pick.startsWith("3.")?3:4);String name=JOptionPane.showInputDialog(d,"Preset name:",profiles.getProperty("slot."+slot+".name","Preset "+slot));if(name!=null&&!name.trim().isEmpty()){saveCurrentToSlot(String.valueOf(slot),name.trim(),true);lm.set(slot-1,profileLabel(String.valueOf(slot)));}});
        cancel.addActionListener(e->d.dispose());
        d.setContentPane(root);d.setSize(620,720);d.setLocationRelativeTo(parent);d.setVisible(true);
    }
    private static String cap(String s){if(s==null||s.isEmpty())return "Auto";return Character.toUpperCase(s.charAt(0))+s.substring(1).toLowerCase(Locale.ROOT);}
}
