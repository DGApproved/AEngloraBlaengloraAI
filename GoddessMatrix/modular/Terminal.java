package modular;

/*
 * Terminal.java — persistent GoddessMatrix process surfaces.
 *
 * V14.44 keeps this module fully integrated when present but non-fatal when
 * absent.  Core classes reach it through reflection; Terminal owns all process,
 * pipe, reader-thread and managed-slot details.
 *
 * TERMINAL owns AItech.sh. AItech may launch EXEC/SCRPT/APP children. EXEC and
 * SCRPT are presented by ChatHistory as transient WEST-edge tabs rotated 90°
 * counterclockwise; normal input comes from the shared GoddessMatrix chat bar.
 */
import system.MatrixState;
import javax.swing.*;
import javax.swing.border.LineBorder;
import java.awt.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

public class Terminal {
    private static final Object LOCK = new Object();
    private static final Map<String,Slot> SLOTS = new LinkedHashMap<>();
    private final MatrixState state;

    private static class Slot {
        final String name;
        JPanel panel;
        JTextArea view;
        Process process;
        BufferedWriter stdin;
        MatrixState owner;
        Slot(String n){ name=n; }
    }

    public Terminal(MatrixState state){ this.state=state; }

    public void launch(){
        Slot slot=slot("TERMINAL");
        slot.owner=state;
        ensureSurface(slot);
        focus();
        synchronized(LOCK){
            if(slot.process!=null && slot.process.isAlive()) return;
            startAItech(slot);
        }
    }

    public void focus(){
        show("TERMINAL");
        state.setCapabilityActive("TERMINAL",true);
        state.setForegroundFocus(MatrixState.FOCUS_TERMINAL);
    }
    public boolean isRunning(){ return hasRunningSlot("TERMINAL"); }
    public boolean isFocused(){ return MatrixState.FOCUS_TERMINAL.equals(state.foregroundFocus); }
    public void stop(){ stopSlot("TERMINAL"); state.setCapabilityActive("TERMINAL",false); }

    public static boolean hasRunningSlot(String name){
        try {
            synchronized(LOCK){
                Slot s=SLOTS.get(name==null?"":name.toUpperCase());
                return s!=null && s.process!=null && s.process.isAlive();
            }
        } catch (Exception ignored) { return false; }
    }

    public static boolean sendToSlot(MatrixState state,String name,String text){
        try {
            Slot s=slot(name==null?"":name.toUpperCase());
            s.owner=state;
            synchronized(LOCK){
                if(s.stdin==null || s.process==null || !s.process.isAlive()) return false;
                s.stdin.write(text==null?"":text);
                s.stdin.newLine();
                s.stdin.flush();
                return true;
            }
        } catch (Exception e) {
            report(state,name,"INPUT",e);
            return false;
        }
    }

    public static void focusSlot(MatrixState state,String name){
        try { new Terminal(state).show(name.toUpperCase()); }
        catch (Exception e) { report(state,name,"FOCUS",e); }
    }

    public static void stopManagedSlot(MatrixState state,String name){
        try { new Terminal(state).stopSlot(name.toUpperCase()); }
        catch (Exception e) { report(state,name,"STOP",e); }
    }

    public static boolean isManagedSlotFocused(MatrixState state,String name){
        try {
            String n=name.toUpperCase();
            if("EXEC".equals(n)) return "EXEC".equals(state.foregroundFocus);
            if("SCRPT".equals(n)) return MatrixState.FOCUS_SCRIPT.equals(state.foregroundFocus);
            if("APP".equals(n)) return MatrixState.FOCUS_APP.equals(state.foregroundFocus);
            if("AUTOKERNEL".equals(n)) return "AUTOKERNEL".equals(state.foregroundFocus);
            return MatrixState.FOCUS_TERMINAL.equals(state.foregroundFocus);
        } catch (Exception ignored) { return false; }
    }

    public static void toggleAutoKernel(MatrixState state){
        try {
            Terminal t=new Terminal(state); String n="AUTOKERNEL";
            if(hasRunningSlot(n)) {
                if(isManagedSlotFocused(state,n)) t.stopSlot(n); else t.show(n);
                return;
            }
            String path=System.getenv("AUTOKERNEL_PATH");
            if(path==null||path.isBlank()){
                if(state.statusLabel!=null) state.statusLabel.setText("SYS_AUTOKERNEL: PATH_UNKNOWN");
                return;
            }
            t.startManaged(n,new File(path),new String[0]);
            t.show(n);
        } catch (Exception e) { report(state,"AUTOKERNEL","TOGGLE",e); }
    }

    private static Slot slot(String name){
        synchronized(LOCK){ return SLOTS.computeIfAbsent(name,Slot::new); }
    }

    private void ensureSurface(Slot s){
        if(s.panel!=null)return;
        synchronized(LOCK){
            if(s.panel!=null)return;
            s.owner=state;
            s.view=new JTextArea();
            s.view.setEditable(false);
            s.view.setBackground(Color.BLACK);
            s.view.setForeground(new Color(148,163,184));
            s.view.setFont(new Font("Monospaced",Font.PLAIN,12));
            s.view.setCaretColor(new Color(250,205,104));
            JScrollPane sp=new JScrollPane(s.view);
            sp.setBorder(new LineBorder(new Color(118,60,140,110),1));
            s.panel=new JPanel(new BorderLayout());
            s.panel.setBackground(Color.BLACK);
            s.panel.add(sp,BorderLayout.CENTER);
        }
    }

    private void show(String name){
        Slot s=slot(name);
        s.owner=state;
        ensureSurface(s);
        if(state.chatHistory!=null) {
            if("EXEC".equals(name) || "SCRPT".equals(name))
                state.chatHistory.showSideRuntimeTab(name,s.panel);
            else
                state.chatHistory.showRuntimeTab(name,s.panel);
        }
        switch(name){
            case "EXEC": state.setForegroundFocus("EXEC"); break;
            case "SCRPT": state.setForegroundFocus(MatrixState.FOCUS_SCRIPT); break;
            case "APP": state.setForegroundFocus(MatrixState.FOCUS_APP); break;
            case "AUTOKERNEL": state.setForegroundFocus("AUTOKERNEL"); break;
            default: state.setForegroundFocus(MatrixState.FOCUS_TERMINAL);
        }
        if(state.chatHistory!=null) SwingUtilities.invokeLater(state.chatHistory::focusTypingBuffer);
    }

    private void startAItech(Slot s){
        File f=resolveAItech();
        if(f==null){ append(s,"[Terminal] AItech.sh not found.\n"); return; }
        startManagedProcess(s,Arrays.asList("bash",f.getAbsolutePath()),f.getParentFile());
        append(s,"[Terminal] AItech.sh started inside GoddessMatrix.\n");
    }

    private File resolveAItech(){
        java.util.List<File> roots=new ArrayList<>();
        String er=System.getenv("AITECH_ROOT");
        if(er!=null&&!er.isBlank())roots.add(new File(er));
        if(state.aiHomeDirectory!=null){
            roots.add(state.aiHomeDirectory);
            roots.add(new File(state.aiHomeDirectory,"AItech"));
            File par=state.aiHomeDirectory.getParentFile();
            if(par!=null){roots.add(par);roots.add(new File(par,"AItech"));}
        }
        for(File r:roots)
            for(String n:new String[]{"AItech.sh","AItech/AItech.sh"}){
                File f=new File(r,n);
                if(f.isFile())return f;
            }
        return null;
    }

    private void startManaged(String name,File file,String[] args){
        Slot s=slot(name);
        s.owner=state;
        ensureSurface(s);
        java.util.List<String> cmd=new ArrayList<>();
        if(file.getName().toLowerCase().endsWith(".py"))cmd.add(state.isWindows?"python":"python3");
        else cmd.add("bash");
        cmd.add(file.getAbsolutePath());
        Collections.addAll(cmd,args);
        startManagedProcess(s,cmd,file.getParentFile());
    }

    private void startManagedProcess(Slot s,java.util.List<String> cmd,File cwd){
        try{
            ProcessBuilder pb=new ProcessBuilder(cmd);
            if(cwd!=null)pb.directory(cwd);
            pb.redirectErrorStream(true);
            pb.environment().put("PYTHONUNBUFFERED","1");
            pb.environment().put("TERM","xterm-256color");
            pb.environment().put("GODDESS_MATRIX_EMBEDDED_TERMINAL","1");
            s.process=pb.start();
            s.stdin=new BufferedWriter(new OutputStreamWriter(s.process.getOutputStream(),StandardCharsets.UTF_8));
            if(s.owner!=null){
                s.owner.publishRuntimeState(s.name,"STAGE","RUNNING");
                s.owner.publishRuntimeState(s.name,"ACTIVITY","RUNNING");
            }
            Process owned=s.process;
            Thread th=new Thread(()->read(s,owned),"Matrix-"+s.name);
            th.setDaemon(true);
            th.setUncaughtExceptionHandler((t,e)->report(s.owner,s.name,"READER",new Exception(e)));
            th.start();
        } catch(Exception e){
            append(s,"["+s.name+"] launch failed: "+e.getMessage()+"\n");
            report(state,s.name,"LAUNCH",e);
        }
    }

    private void read(Slot s,Process owned){
        try{
            // EXEC is the Orchestrator surface.  Its stdout/stderr is treated as a
            // terminal transcript, not as a cleaned log.  Preserve every character
            // exactly as produced except the one presentation-space immediately after
            // the literal [INPUT] tag.  Protocol records are still consumed by Matrix.
            if("EXEC".equals(s.name)) readExecStream(s,owned);
            else readFilteredLines(s,owned);
        } catch(IOException e){
            append(s,"reader stopped: "+e.getMessage()+"\n");
        } finally {
            int rc=-1;
            try{rc=owned.waitFor();}catch(InterruptedException e){Thread.currentThread().interrupt();}
            synchronized(LOCK){
                if(s.process==owned){s.process=null;s.stdin=null;}
            }
            if(s.owner!=null){
                s.owner.publishRuntimeState(s.name,"STAGE","IDLE");
                s.owner.publishRuntimeState(s.name,"ACTIVITY","IDLE");
            }
            append(s,"["+s.name+"] exited with status "+rc+".\n");
            if(s.owner!=null && s.owner.chatHistory!=null && ("EXEC".equals(s.name)||"SCRPT".equals(s.name)))
                s.owner.chatHistory.hideSideRuntimeTab(s.name);
        }
    }

    private void readFilteredLines(Slot s,Process owned) throws IOException {
        try(BufferedReader br=new BufferedReader(new InputStreamReader(owned.getInputStream(),StandardCharsets.UTF_8))){
            String line;
            while((line=br.readLine())!=null){
                if(handleMarker(line) || handleStateMarker(s,line)) continue;
                append(s,strip(line)+"\n");
            }
        }
    }

    /**
     * High-fidelity EXEC reader for the embedded Orchestrator.
     *
     * Ordinary output is emitted character-for-character, including ANSI escape
     * sequences, carriage returns, indentation, repeated spaces, Unicode and
     * prompts that do not end in a newline.  Only two things are interpreted:
     *   1) complete GoddessMatrix control records at the beginning of a line;
     *   2) exactly one ASCII space immediately following the literal [INPUT] tag.
     *
     * The small prefix probe delays only bracket-led records long enough to decide
     * whether they are Matrix protocol.  All other output is flushed once per read
     * block so interactive prompts remain visible without creating one EDT task per
     * character.
     */
    private void readExecStream(Slot s,Process owned) throws IOException {
        try(Reader reader=new InputStreamReader(owned.getInputStream(),StandardCharsets.UTF_8)){
            char[] block=new char[2048];
            StringBuilder visible=new StringBuilder(4096);
            StringBuilder probe=new StringBuilder(256);
            boolean atLineStart=true;
            boolean probing=false;
            boolean controlCandidate=false;
            boolean suppressInputSpace=false;
            int n;

            while((n=reader.read(block))!=-1){
                for(int i=0;i<n;i++){
                    char c=block[i];

                    if(probing){
                        probe.append(c);
                        String p=probe.toString();

                        if(controlCandidate){
                            if(c=='\n'){
                                emitOrConsumeExecProbe(s,probe,visible);
                                probe.setLength(0);
                                probing=false;
                                controlCandidate=false;
                                atLineStart=true;
                            }
                            continue;
                        }

                        if("[INPUT]".equals(p)){
                            visible.append(p);
                            probe.setLength(0);
                            probing=false;
                            suppressInputSpace=true;
                            atLineStart=false;
                            continue;
                        }

                        boolean statePrefix="[STATE:".startsWith(p);
                        boolean launchPrefix="[[GODDESS_MATRIX_LAUNCH|".startsWith(p);
                        boolean inputPrefix="[INPUT]".startsWith(p);

                        if(statePrefix || launchPrefix || inputPrefix){
                            if("[STATE:".equals(p) || "[[GODDESS_MATRIX_LAUNCH|".equals(p))
                                controlCandidate=true;
                            continue;
                        }

                        // It began with '[' but is not one of our private protocol
                        // records.  Release it exactly as received and stop probing.
                        visible.append(p);
                        probe.setLength(0);
                        probing=false;
                        atLineStart=(c=='\n');
                        continue;
                    }

                    if(suppressInputSpace){
                        suppressInputSpace=false;
                        if(c==' ') continue; // the sole EXEC presentation normalization
                    }

                    if(atLineStart && c=='['){
                        probe.setLength(0);
                        probe.append(c);
                        probing=true;
                        controlCandidate=false;
                        continue;
                    }

                    visible.append(c);
                    if(c=='\n') atLineStart=true;
                    else if(c!='\r') atLineStart=false;
                }

                if(visible.length()>0){
                    append(s,visible.toString());
                    visible.setLength(0);
                }
            }

            if(probing && probe.length()>0)
                emitOrConsumeExecProbe(s,probe,visible);
            if(visible.length()>0)
                append(s,visible.toString());
        }
    }

    private void emitOrConsumeExecProbe(Slot s,StringBuilder probe,StringBuilder visible){
        String raw=probe.toString();
        String logical=raw;
        if(logical.endsWith("\n")) logical=logical.substring(0,logical.length()-1);
        if(logical.endsWith("\r")) logical=logical.substring(0,logical.length()-1);

        if(handleMarker(logical) || handleStateMarker(s,logical)) return;
        visible.append(raw);
    }

    private boolean handleStateMarker(Slot slot,String line){
        if(line==null || !line.startsWith("[STATE:") || !line.endsWith("]")) return false;
        try {
            String body=line.substring(7,line.length()-1);
            String[] p=body.split(":",3);
            if(p.length!=3) return false;
            MatrixState owner=slot.owner!=null?slot.owner:state;
            owner.publishRuntimeState(p[0],p[1],p[2]);
            return true;
        } catch(Exception e) {
            report(slot.owner,slot.name,"STATE_MARKER",e);
            return true;
        }
    }

    private boolean handleMarker(String line){
        if(!line.startsWith("[[GODDESS_MATRIX_LAUNCH|")||!line.endsWith("]]"))return false;
        String body=line.substring(2,line.length()-2);
        String[] p=body.split("\\|",4);
        if(p.length<3)return false;
        String name=p[1];
        File file=new File(p[2]);
        String[] args=(p.length>3&&!p[3].isBlank())?p[3].trim().split("\\s+"):new String[0];
        SwingUtilities.invokeLater(()->{
            try{startManaged(name,file,args);show(name);}
            catch(Exception e){report(state,name,"MARKER_LAUNCH",e);}
        });
        return true;
    }

    private void stopSlot(String name){
        Slot s=slot(name);
        s.owner=state;
        synchronized(LOCK){
            try{if(s.stdin!=null)s.stdin.close();}catch(Exception ignored){}
            if(s.process!=null&&s.process.isAlive())s.process.destroy();
            s.process=null;s.stdin=null;
        }
        state.publishRuntimeState(name,"STAGE","IDLE");
        state.publishRuntimeState(name,"ACTIVITY","IDLE");
        if(state.chatHistory!=null && ("EXEC".equals(name)||"SCRPT".equals(name)))
            state.chatHistory.hideSideRuntimeTab(name);
        append(s,"["+name+"] stopped.\n");
    }

    public static void startExternalSlot(MatrixState state,String name,File file,String[] args){
        try{
            Terminal t=new Terminal(state);
            t.startManaged(name.toUpperCase(),file,args==null?new String[0]:args);
            t.show(name.toUpperCase());
        }catch(Exception e){report(state,name,"START_EXTERNAL",e);}
    }

    private static void report(MatrixState state,String name,String op,Exception e){
        try{
            if(state!=null&&state.statusLabel!=null)
                state.statusLabel.setText("SYS_TERMINAL: "+String.valueOf(name).toUpperCase()+"_"+op+"_ERROR");
        }catch(Exception ignored){}
        System.err.println("[Terminal:"+name+":"+op+"] "+e.getClass().getSimpleName()+": "+e.getMessage());
    }

    private static String strip(String x){
        return x==null?"":x.replaceAll("\\u001B\\[[;?0-9]*[ -/]*[@-~]","").replace("\r","");
    }
    private static void append(Slot s,String x){
        if(s==null||s.view==null)return;
        SwingUtilities.invokeLater(()->{
            try{s.view.append(x);s.view.setCaretPosition(s.view.getDocument().getLength());}
            catch(Exception ignored){}
        });
    }
}
