package modular;

/* Server / external collaborator bridge.
 * SERVER — If it hasn't been tested, it doesn't work.
 *
 * Layout:
 *   top row    = Gemini | ChatGPT | Claude
 *   lower left = Local GGUF (AIDev/Orchestrator-compatible configuration)
 *   lower right= user-defined providers
 *
 * Local GGUF intentionally lives below the familiar online providers: those
 * services are a natural discovery path for users who are still learning where
 * GGUF models come from. Custom providers sit to its right for advanced users.
 */
import system.MatrixState;
import javax.swing.*;
import javax.swing.border.*;
import java.awt.*;
import java.io.*;
import java.net.*;
import java.net.http.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.List;
import java.util.concurrent.TimeUnit;

public class LLMs {
    private final MatrixState state;
    private final HttpClient client=HttpClient.newBuilder().connectTimeout(java.time.Duration.ofSeconds(2)).build();
    private Properties cfg; private File cfgFile; private JPanel panel;
    private final Map<String,JLabel> statusLabels=new LinkedHashMap<>();
    private JPanel otherProvidersPanel; private JLabel localStatus;
    private volatile Process localProcess; private volatile boolean localReady=false; private volatile boolean localStopRequested=false;
    private volatile String localModelName="";
    static final String[] CAPS={"text_chat","image_understanding","image_generation","video"};

    public LLMs(MatrixState s){state=s;}
    public void launch(){state.serverBridgeActive=true;state.setCapabilityActive("SERVER",true);state.llmBridge=this;load();build();focus();}
    public boolean isRunning(){return panel!=null;}
    public boolean isFocused(){return "SERVER".equals(state.foregroundFocus);}
    public void focus(){if(panel!=null&&state.chatHistory!=null)state.chatHistory.showRuntimeTab("SERVER",panel);state.setForegroundFocus("SERVER");}
    public void stop(){state.serverBridgeActive=false;state.setCapabilityActive("SERVER",false);}

    private void load(){
        try{
            File sd=state.sessionDirectories.get(state.currentSession);
            File d=new File(sd,"dgapi/datas");d.mkdirs();
            cfgFile=new File(d,"llms.properties");cfg=new Properties();
            if(cfgFile.isFile())try(FileInputStream in=new FileInputStream(cfgFile)){cfg.load(in);}
            seed(); importOrchestratorPrefs(); save();
        }catch(Exception e){cfg=new Properties();seed();}
    }
    private void seed(){
        put("provider","chatgpt");
        provider("gemini","Gemini","https://gemini.google.com/","https://ai.google.dev/gemini-api/docs/api-key","https://gemini.google.com/","GEMINI_API_KEY","gemini-2.5-flash");
        provider("chatgpt","ChatGPT","https://openai.com/chatgpt/","https://platform.openai.com/api-keys","https://chatgpt.com/","OPENAI_API_KEY","gpt-4.1-mini");
        provider("claude","Claude","https://www.anthropic.com/claude","https://platform.claude.com/settings/keys","https://claude.ai/","ANTHROPIC_API_KEY","claude-sonnet-4-20250514");
        put("name.local_gguf","Local GGUF");
        put("gguf.model_dir",new File(resolveAIDevRoot(),"models").getAbsolutePath());
        put("gguf.backend","Auto");
        put("gguf.koboldcpp_path","");
        put("gguf.host","127.0.0.1");
        put("gguf.port","5001");
        put("gguf.context","8192");
        put("gguf.custom_command","");
        put("gguf.frontend","None");
        put("gguf.selected_model","");
        put("gguf.status","UNCONFIGURED");
        put("cap.local_gguf.text_chat","UNTESTED");
        put("cap.local_gguf.image_understanding","UNKNOWN");
        put("cap.local_gguf.image_generation","UNKNOWN");
        put("cap.local_gguf.video","UNKNOWN");
    }
    private void provider(String id,String name,String home,String help,String chat,String env,String model){put("name."+id,name);put("home."+id,home);put("apihelp."+id,help);put("webchat."+id,chat);put("env."+id,env);put("model."+id,model);put("prompt."+id,"You are an optional external collaborator. Answer the request directly; the local AI will interpret your result.");for(String c:CAPS)put("cap."+id+"."+c,"UNTESTED");}
    private void put(String k,String v){if(!cfg.containsKey(k))cfg.setProperty(k,v==null?"":v);}
    private void save(){if(cfgFile==null)return;try(FileOutputStream o=new FileOutputStream(cfgFile)){cfg.store(o,"GoddessMatrix provider readiness — untested is not ready");}catch(Exception ignored){}}

    private void build(){
        if(panel!=null){refresh();return;}
        panel=new JPanel(new BorderLayout(8,8));panel.setBackground(new Color(10,10,12));
        JLabel title=new JLabel("SERVER — If it hasn't been tested, it doesn't work.");
        title.setForeground(new Color(250,205,104));title.setFont(new Font("Monospaced",Font.BOLD,13));panel.add(title,BorderLayout.NORTH);

        JPanel body=new JPanel();body.setOpaque(false);body.setLayout(new BoxLayout(body,BoxLayout.Y_AXIS));
        JPanel online=new JPanel(new GridLayout(1,3,8,8));online.setOpaque(false);
        online.add(card("gemini"));online.add(card("chatgpt"));online.add(card("claude"));
        body.add(online);body.add(Box.createVerticalStrut(8));

        JPanel lower=new JPanel(new GridLayout(1,2,8,8));lower.setOpaque(false);
        lower.add(localGGUFCard());
        otherProvidersPanel=new JPanel();otherProvidersPanel.setLayout(new BoxLayout(otherProvidersPanel,BoxLayout.Y_AXIS));
        otherProvidersPanel.setBackground(new Color(15,15,20));otherProvidersPanel.setBorder(new LineBorder(new Color(118,60,140),1));
        lower.add(otherProvidersPanel);
        body.add(lower);
        JScrollPane sc=new JScrollPane(body);sc.setBorder(null);sc.getViewport().setBackground(new Color(10,10,12));
        panel.add(sc,BorderLayout.CENTER);refresh();
    }

    private JPanel card(String id){
        JPanel p=baseCard();
        JLabel st=new JLabel();st.setAlignmentX(.5f);statusLabels.put(id,st);p.add(st);
        JPanel links=new JPanel(new FlowLayout(FlowLayout.CENTER,3,2));links.setOpaque(false);
        links.add(link("Homepage",cfg.getProperty("home."+id)));links.add(link("API Help",cfg.getProperty("apihelp."+id)));links.add(link("Web Chat",cfg.getProperty("webchat."+id)));p.add(links);
        JButton use=new JButton("Use Provider");use.setAlignmentX(.5f);use.addActionListener(e->{cfg.setProperty("provider",id);save();refresh();});p.add(use);
        JButton conf=new JButton("Configure");conf.setAlignmentX(.5f);conf.addActionListener(e->configure(id));p.add(conf);
        JButton test=new JButton("Test Chat");test.setAlignmentX(.5f);test.addActionListener(e->testChat(id));p.add(test);
        JButton caps=new JButton("Capabilities");caps.setAlignmentX(.5f);caps.addActionListener(e->showCaps(id));p.add(caps);return p;
    }
    private JPanel baseCard(){JPanel p=new JPanel();p.setLayout(new BoxLayout(p,BoxLayout.Y_AXIS));p.setBackground(new Color(15,15,20));p.setBorder(new LineBorder(new Color(118,60,140),1));return p;}

    private JPanel localGGUFCard(){
        JPanel p=baseCard();
        localStatus=new JLabel();localStatus.setAlignmentX(.5f);p.add(localStatus);
        JLabel note=new JLabel("Local model library / Orchestrator-compatible runtime");note.setForeground(Color.LIGHT_GRAY);note.setAlignmentX(.5f);p.add(note);
        JPanel links=new JPanel(new FlowLayout(FlowLayout.CENTER,3,2));links.setOpaque(false);
        links.add(link("Hugging Face GGUF","https://huggingface.co/models?library=gguf"));
        links.add(link("ModelScope","https://modelscope.cn/models"));
        links.add(link("KoboldCpp","https://github.com/LostRuins/koboldcpp"));p.add(links);
        JButton use=new JButton("Use Provider");use.setAlignmentX(.5f);use.addActionListener(e->{cfg.setProperty("provider","local_gguf");save();refresh();});p.add(use);
        JButton conf=new JButton("Configure");conf.setAlignmentX(.5f);conf.addActionListener(e->configureLocalGGUF());p.add(conf);
        JButton test=new JButton("Select Model / Launch");test.setAlignmentX(.5f);test.addActionListener(e->selectAndLaunchLocalGGUF());p.add(test);
        JButton stop=new JButton("Stop Local Model");stop.setAlignmentX(.5f);stop.addActionListener(e->stopLocalGGUF());p.add(stop);
        JButton caps=new JButton("Capabilities");caps.setAlignmentX(.5f);caps.addActionListener(e->showCaps("local_gguf"));p.add(caps);
        return p;
    }

    private JButton link(String text,String url){JButton b=new JButton(text);b.setMargin(new Insets(2,4,2,4));b.addActionListener(e->browse(url));return b;}
    private void browse(String url){try{if(Desktop.isDesktopSupported())Desktop.getDesktop().browse(URI.create(url));}catch(Exception e){msg("Could not open link: "+e.getMessage());}}

    private String overall(String id){
        if("local_gguf".equals(id)) return localOverall();
        boolean any=false,ready=false,fail=false,untested=false;
        for(String c:CAPS){String v=cfg.getProperty("cap."+id+"."+c,"UNTESTED");any=true;ready|="READY".equals(v);fail|=v.contains("FAILED")||"OFFLINE".equals(v);untested|="UNTESTED".equals(v);}
        if(key(id).isBlank())return "UNCONFIGURED";if(fail&&!ready)return "AUTH FAILED";if(ready&&untested)return "PARTIAL";if(ready)return "READY";return any?"UNTESTED":"UNKNOWN";
    }
    private String localOverall(){
        if(localProcess!=null && localProcess.isAlive()) return localReady?"RUNNING":"STARTING";
        String model=cfg.getProperty("gguf.selected_model","");
        return model.isBlank()?cfg.getProperty("gguf.status","UNCONFIGURED"):cfg.getProperty("gguf.status","CONFIGURED");
    }
    private void refresh(){
        for(Map.Entry<String,JLabel>e:statusLabels.entrySet()){String id=e.getKey();String sel=id.equals(cfg.getProperty("provider","chatgpt"))?" *":"";e.getValue().setText(cfg.getProperty("name."+id,id)+" ["+overall(id)+"]"+sel);e.getValue().setForeground(Color.WHITE);}
        if(localStatus!=null){String sel="local_gguf".equals(cfg.getProperty("provider"))?" *":"";String model=localModelName.isBlank()?cfg.getProperty("gguf.selected_model",""):localModelName;localStatus.setText("Local GGUF ["+localOverall()+"]"+sel+(model.isBlank()?"":" — "+model));localStatus.setForeground(Color.WHITE);}
        rebuildOtherProviders();
    }

    private String key(String id){String v=cfg.getProperty("key."+id,"").trim();if(!v.isBlank())return v;String env=cfg.getProperty("env."+id,"");String x=System.getenv(env);return x==null?"":x.trim();}
    private void configure(String id){JTextField model=new JTextField(cfg.getProperty("model."+id,""));JPasswordField k=new JPasswordField();JTextArea prompt=new JTextArea(cfg.getProperty("prompt."+id,""),4,32);Object[] fields={"Model",model,"API key (leave blank to keep env/local value)",k,"Custom prompt",new JScrollPane(prompt)};if(JOptionPane.showConfirmDialog(panel,fields,cfg.getProperty("name."+id,id)+" Configuration",JOptionPane.OK_CANCEL_OPTION)==JOptionPane.OK_OPTION){cfg.setProperty("model."+id,model.getText().trim());if(k.getPassword().length>0)cfg.setProperty("key."+id,new String(k.getPassword()));cfg.setProperty("prompt."+id,prompt.getText());for(String c:CAPS)cfg.setProperty("cap."+id+"."+c,"UNTESTED");save();refresh();}}
    private void testChat(String id){cfg.setProperty("cap."+id+".text_chat","TESTING");save();refresh();new Thread(()->{try{String r=call(id,"Reply with exactly: connection ready");String st=(r!=null&&r.toLowerCase().contains("connection ready"))?"READY":"UNKNOWN";cfg.setProperty("cap."+id+".text_chat",st);save();SwingUtilities.invokeLater(()->{refresh();msg(cfg.getProperty("name."+id,id)+" test: ["+st+"]\n"+r);});}catch(Exception x){cfg.setProperty("cap."+id+".text_chat",isAuth(x)?"AUTH_FAILED":"OFFLINE");save();SwingUtilities.invokeLater(()->{refresh();msg("Test failed: "+x.getMessage());});}},"ProviderTest-"+id).start();}
    private boolean isAuth(Exception e){String x=String.valueOf(e.getMessage()).toLowerCase();return x.contains("401")||x.contains("403")||x.contains("api key")||x.contains("unauthorized");}
    private void showCaps(String id){StringBuilder b=new StringBuilder();for(String c:CAPS)b.append(c).append(" = ").append(cfg.getProperty("cap."+id+"."+c,"UNTESTED")).append('\n');JOptionPane.showMessageDialog(panel,b.toString(),cfg.getProperty("name."+id,id)+" capabilities",JOptionPane.INFORMATION_MESSAGE);}
    public boolean isCapabilityReady(String id,String capability){return "READY".equals(cfg.getProperty("cap."+id+"."+capability,"UNTESTED"));}

    public void sendCloudPrompt(String prompt){
        String id=cfg.getProperty("provider","chatgpt");
        if(!isCapabilityReady(id,"text_chat")){msg(id+" text_chat has not passed its test.");return;}
        new Thread(()->{try{String r=call(id,prompt);SwingUtilities.invokeLater(()->{if(state.chatHistory!=null)state.chatHistory.appendRaw(("local_gguf".equals(id)?"LOCAL_GGUF":"CLOUD_"+id.toUpperCase())+"> "+r+"\n");});}catch(Exception e){msg("Provider request failed: "+e.getMessage());}},"ProviderPrompt").start();
    }
    /**
     * Explicit game lookup.  The Game surface calls this only after a user
     * request or when its visible auto-lookup toggle is enabled.
     */
    public void requestForGame(String provider,String prompt,java.util.function.Consumer<String> callback){
        if(cfg==null)load();
        String id=(provider==null||provider.isBlank())?cfg.getProperty("provider","gemini"):provider.trim().toLowerCase();
        new Thread(()->{
            try{
                String r=call(id,prompt);
                if(callback!=null)callback.accept(r);
            }catch(Exception e){
                if(callback!=null)callback.accept("");
                SwingUtilities.invokeLater(()->msg("Game lookup failed: "+e.getMessage()));
            }
        },"GameExternalLookup-"+id).start();
    }

    /**
     * Background static GGUF guide.  This is advisory context only; the mutable
     * game adaptation dataset is maintained separately by GameFeatureHub.
     */
    public void requestLocalGuide(String prompt,java.util.function.Consumer<String> callback){
        if(cfg==null)load();
        new Thread(()->{
            try{
                String r=localGenerate(prompt);
                if(callback!=null)callback.accept(r);
            }catch(Exception e){
                if(callback!=null)callback.accept("");
            }
        },"GameStaticGGUFGuide").start();
    }

    private String call(String id,String prompt)throws Exception{
        if("local_gguf".equals(id)) return localGenerate(prompt);
        String k=key(id);if(k.isBlank())throw new IOException("API key is not configured");String wrapped=cfg.getProperty("prompt."+id,"")+"\n\n"+prompt;if("chatgpt".equals(id))return openai(k,wrapped);if("claude".equals(id))return claude(k,wrapped);if("gemini".equals(id))return gemini(k,wrapped);return generic(id,k,wrapped);
    }
    private String openai(String k,String p)throws Exception{String body="{\"model\":\""+j(cfg.getProperty("model.chatgpt"))+"\",\"messages\":[{\"role\":\"user\",\"content\":\""+j(p)+"\"}]}";return request("https://api.openai.com/v1/chat/completions",body,"Authorization","Bearer "+k,"\"content\":\"");}
    private String claude(String k,String p)throws Exception{String body="{\"model\":\""+j(cfg.getProperty("model.claude"))+"\",\"max_tokens\":512,\"messages\":[{\"role\":\"user\",\"content\":\""+j(p)+"\"}]}";return request2("https://api.anthropic.com/v1/messages",body,new String[][]{{"x-api-key",k},{"anthropic-version","2023-06-01"}},"\"text\":\"");}
    private String gemini(String k,String p)throws Exception{String body="{\"contents\":[{\"parts\":[{\"text\":\""+j(p)+"\"}]}]}";return request("https://generativelanguage.googleapis.com/v1beta/models/"+cfg.getProperty("model.gemini")+":generateContent?key="+URLEncoder.encode(k,StandardCharsets.UTF_8),body,null,null,"\"text\":\"");}
    private String generic(String id,String k,String p)throws Exception{String u=cfg.getProperty("endpoint."+id,"");if(u.isBlank())throw new IOException("custom endpoint missing");String body="{\"model\":\""+j(cfg.getProperty("model."+id,""))+"\",\"messages\":[{\"role\":\"user\",\"content\":\""+j(p)+"\"}]}";return request(u,body,"Authorization","Bearer "+k,"\"content\":\"");}
    private String request(String u,String body,String hk,String hv,String marker)throws Exception{HttpRequest.Builder b=HttpRequest.newBuilder(URI.create(u)).header("Content-Type","application/json");if(hk!=null)b.header(hk,hv);HttpResponse<String>r=client.send(b.POST(HttpRequest.BodyPublishers.ofString(body)).build(),HttpResponse.BodyHandlers.ofString());if(r.statusCode()/100!=2)throw new IOException("HTTP "+r.statusCode());return extract(r.body(),marker);}
    private String request2(String u,String body,String[][]hs,String marker)throws Exception{HttpRequest.Builder b=HttpRequest.newBuilder(URI.create(u)).header("Content-Type","application/json");for(String[]h:hs)b.header(h[0],h[1]);HttpResponse<String>r=client.send(b.POST(HttpRequest.BodyPublishers.ofString(body)).build(),HttpResponse.BodyHandlers.ofString());if(r.statusCode()/100!=2)throw new IOException("HTTP "+r.statusCode());return extract(r.body(),marker);}
    private static String j(String s){if(s==null)return"";return s.replace("\\","\\\\").replace("\"","\\\"").replace("\n","\\n").replace("\r","");}
    private static String extract(String raw,String m){int a=raw.indexOf(m);if(a<0)return raw;a+=m.length();StringBuilder o=new StringBuilder();boolean esc=false;for(int i=a;i<raw.length();i++){char c=raw.charAt(i);if(esc){if(c=='n')o.append('\n');else o.append(c);esc=false;}else if(c=='\\')esc=true;else if(c=='\"')break;else o.append(c);}return o.toString();}

    private void rebuildOtherProviders(){
        if(otherProvidersPanel==null)return;otherProvidersPanel.removeAll();
        JLabel ol=new JLabel("Custom Providers");ol.setForeground(new Color(250,205,104));ol.setAlignmentX(.5f);otherProvidersPanel.add(ol);
        JLabel note=new JLabel("Advanced / user-defined endpoints");note.setForeground(Color.LIGHT_GRAY);note.setAlignmentX(.5f);otherProvidersPanel.add(note);
        String raw=cfg.getProperty("custom.providers","").trim();
        if(!raw.isBlank())for(String id:raw.split(",")){id=id.trim();if(id.isBlank())continue;String iid=id;JButton b=new JButton(cfg.getProperty("name."+id,id)+" ["+overall(id)+"]");b.setAlignmentX(.5f);b.addActionListener(e->configure(iid));otherProvidersPanel.add(b);}
        JButton add=new JButton("+ Add Provider");add.setAlignmentX(.5f);add.addActionListener(e->addProvider());otherProvidersPanel.add(add);otherProvidersPanel.revalidate();otherProvidersPanel.repaint();
    }
    private void addProvider(){JTextField id=new JTextField(),name=new JTextField(),ep=new JTextField(),home=new JTextField(),help=new JTextField(),chat=new JTextField();Object[]f={"ID",id,"Name",name,"OpenAI-compatible endpoint",ep,"Homepage",home,"API Help",help,"Web Chat",chat};if(JOptionPane.showConfirmDialog(panel,f,"Add Provider",JOptionPane.OK_CANCEL_OPTION)==JOptionPane.OK_OPTION){String x=id.getText().trim().toLowerCase().replaceAll("[^a-z0-9_-]","_");if(x.isBlank())return;provider(x,name.getText().trim().isBlank()?x:name.getText().trim(),home.getText(),help.getText(),chat.getText(),"","");cfg.setProperty("endpoint."+x,ep.getText().trim());String cp=cfg.getProperty("custom.providers","");LinkedHashSet<String> set=new LinkedHashSet<>();if(!cp.isBlank())for(String z:cp.split(","))if(!z.isBlank())set.add(z.trim());set.add(x);cfg.setProperty("custom.providers",String.join(",",set));save();refresh();msg("Provider added. It remains [UNTESTED] until configured and tested.");}}

    // ── Local GGUF / Orchestrator-compatible configuration ────────────────
    private File resolveAIDevRoot(){
        String ar=System.getenv("AITECH_ROOT");
        if(ar!=null&&!ar.isBlank())return new File(ar,"AIDev");
        File home=state.aiHomeDirectory!=null?state.aiHomeDirectory:new File(System.getProperty("user.dir"));
        File direct=new File(home,"AIDev"); if(direct.isDirectory())return direct;
        File parent=home.getParentFile(); if(parent!=null&&new File(parent,"AIDev").isDirectory())return new File(parent,"AIDev");
        return direct;
    }
    private File orchestratorPrefs(){return new File(resolveAIDevRoot(),"prefs.sh");}
    private void importOrchestratorPrefs(){
        File f=orchestratorPrefs(); if(!f.isFile())return;
        try{
            for(String line:Files.readAllLines(f.toPath(),StandardCharsets.UTF_8)){
                int eq=line.indexOf('=');if(eq<=0)continue;String k=line.substring(0,eq).trim(),v=line.substring(eq+1).trim();
                if("KOBOLDCPP_PATH".equals(k)&&cfg.getProperty("gguf.koboldcpp_path","").isBlank())cfg.setProperty("gguf.koboldcpp_path",v);
                else if("KOBOLDCPP_PORT".equals(k))cfg.setProperty("gguf.port",v);
                else if("KOBOLDCPP_CONTEXT".equals(k))cfg.setProperty("gguf.context",v);
            }
        }catch(Exception ignored){}
    }
    private void mirrorOrchestratorPrefs(){
        File f=orchestratorPrefs();
        try{
            f.getParentFile().mkdirs();List<String> lines=f.isFile()?Files.readAllLines(f.toPath(),StandardCharsets.UTF_8):new ArrayList<>();
            LinkedHashMap<String,String> vals=new LinkedHashMap<>();
            String backend=cfg.getProperty("gguf.backend","Auto");
            vals.put("KOBOLDCPP_PATH","Custom Command".equals(backend)?"no":cfg.getProperty("gguf.koboldcpp_path",""));
            vals.put("KOBOLDCPP_PORT",cfg.getProperty("gguf.port","5001"));vals.put("KOBOLDCPP_CONTEXT",cfg.getProperty("gguf.context","8192"));vals.put("KOBOLDCPP_AUTOSTART","1");
            Set<String> seen=new HashSet<>();List<String> out=new ArrayList<>();
            for(String line:lines){int eq=line.indexOf('=');String k=eq>0?line.substring(0,eq).trim():"";if(vals.containsKey(k)){out.add(k+"="+vals.get(k));seen.add(k);}else out.add(line);}
            for(Map.Entry<String,String>e:vals.entrySet())if(!seen.contains(e.getKey()))out.add(e.getKey()+"="+e.getValue());
            Files.write(f.toPath(),out,StandardCharsets.UTF_8,StandardOpenOption.CREATE,StandardOpenOption.TRUNCATE_EXISTING);
        }catch(Exception e){msg("Saved Server configuration, but could not mirror AIDev/prefs.sh: "+e.getMessage());}
    }
    private void configureLocalGGUF(){
        JTextField models=new JTextField(cfg.getProperty("gguf.model_dir",new File(resolveAIDevRoot(),"models").getAbsolutePath()));
        JComboBox<String> backend=new JComboBox<>(new String[]{"Auto","KoboldCpp","Custom Command"});backend.setSelectedItem(cfg.getProperty("gguf.backend","Auto"));
        JTextField kp=new JTextField(cfg.getProperty("gguf.koboldcpp_path",""));JTextField host=new JTextField(cfg.getProperty("gguf.host","127.0.0.1"));JTextField port=new JTextField(cfg.getProperty("gguf.port","5001"));JTextField ctx=new JTextField(cfg.getProperty("gguf.context","8192"));
        JTextField custom=new JTextField(cfg.getProperty("gguf.custom_command",""));JComboBox<String> front=new JComboBox<>(new String[]{"None","SillyTavern"});front.setSelectedItem(cfg.getProperty("gguf.frontend","None"));
        Object[] fields={"Model library (AIDev/models)",models,"Backend",backend,"KoboldCpp path (blank = auto-detect)",kp,"Host",host,"Port",port,"Context size",ctx,"Custom command template ({model} placeholder)",custom,"Optional frontend",front};
        if(JOptionPane.showConfirmDialog(panel,fields,"Local GGUF Configuration",JOptionPane.OK_CANCEL_OPTION)==JOptionPane.OK_OPTION){
            cfg.setProperty("gguf.model_dir",models.getText().trim());cfg.setProperty("gguf.backend",String.valueOf(backend.getSelectedItem()));cfg.setProperty("gguf.koboldcpp_path",kp.getText().trim());cfg.setProperty("gguf.host",host.getText().trim());cfg.setProperty("gguf.port",port.getText().trim());cfg.setProperty("gguf.context",ctx.getText().trim());cfg.setProperty("gguf.custom_command",custom.getText().trim());cfg.setProperty("gguf.frontend",String.valueOf(front.getSelectedItem()));cfg.setProperty("gguf.status","CONFIGURED");cfg.setProperty("cap.local_gguf.text_chat","UNTESTED");save();mirrorOrchestratorPrefs();refresh();
        }
    }
    private List<File> ggufModels(){
        File d=new File(cfg.getProperty("gguf.model_dir",new File(resolveAIDevRoot(),"models").getAbsolutePath()));d.mkdirs();File[] a=d.listFiles(f->f.isFile()&&f.getName().toLowerCase().endsWith(".gguf"));if(a==null)return new ArrayList<>();List<File> r=new ArrayList<>(Arrays.asList(a));r.sort(Comparator.comparing(File::getName,String.CASE_INSENSITIVE_ORDER));return r;
    }
    private void selectAndLaunchLocalGGUF(){
        List<File> models=ggufModels();if(models.isEmpty()){msg("No .gguf models were found in:\n"+cfg.getProperty("gguf.model_dir"));return;}
        String[] names=models.stream().map(File::getName).toArray(String[]::new);String last=cfg.getProperty("gguf.selected_model","");String chosen=(String)JOptionPane.showInputDialog(panel,"Select the GGUF model to launch. Startup has no overall GUI timeout.","Local GGUF",JOptionPane.PLAIN_MESSAGE,null,names,last.isBlank()?names[0]:last);if(chosen==null)return;
        File selected=models.stream().filter(f->f.getName().equals(chosen)).findFirst().orElse(null);if(selected==null)return;cfg.setProperty("gguf.selected_model",chosen);cfg.setProperty("gguf.status","STARTING");cfg.setProperty("cap.local_gguf.text_chat","TESTING");save();localModelName=chosen;refresh();new Thread(()->launchLocalGGUF(selected),"LocalGGUF-Launch").start();
    }
    private void launchLocalGGUF(File model){
        stopLocalGGUFProcessOnly();localStopRequested=false;localReady=false;
        try{
            String backend=cfg.getProperty("gguf.backend","Auto");List<String> cmd;
            if("Custom Command".equals(backend)){String template=cfg.getProperty("gguf.custom_command","").trim();if(template.isBlank())throw new IOException("Custom command is empty");String expanded=template.replace("{model}",model.getAbsolutePath());cmd=state.isWindows?Arrays.asList("cmd.exe","/c",expanded):Arrays.asList("bash","-lc",expanded);}
            else {File exe=findKoboldCpp();if(exe==null)throw new IOException("KoboldCpp was not found. Configure its path or install it under AIDev/KoboldCpp.");cmd=new ArrayList<>();if(exe.getName().toLowerCase().endsWith(".py")){cmd.add(state.isWindows?"python":"python3");cmd.add(exe.getAbsolutePath());}else cmd.add(exe.getAbsolutePath());cmd.add("--model");cmd.add(model.getAbsolutePath());cmd.add("--port");cmd.add(cfg.getProperty("gguf.port","5001"));cmd.add("--host");cmd.add(cfg.getProperty("gguf.host","127.0.0.1"));cmd.add("--contextsize");cmd.add(cfg.getProperty("gguf.context","8192"));}
            ProcessBuilder pb=new ProcessBuilder(cmd);pb.directory(resolveAIDevRoot());pb.redirectErrorStream(true);localProcess=pb.start();
            Thread out=new Thread(()->readLocalOutput(localProcess),"LocalGGUF-Output");out.setDaemon(true);out.start();
            // No overall startup timeout. Poll until the backend becomes ready, exits,
            // or the user presses Stop. Individual probes stay short so the GUI remains live.
            while(localProcess!=null&&localProcess.isAlive()&&!localStopRequested&&!localReady){if(localEndpointReady()){localReady=true;cfg.setProperty("gguf.status","RUNNING");cfg.setProperty("cap.local_gguf.text_chat","READY");cfg.setProperty("provider","local_gguf");save();SwingUtilities.invokeLater(this::refresh);break;}try{Thread.sleep(500);}catch(InterruptedException e){Thread.currentThread().interrupt();break;}}
            Process p=localProcess;if(p!=null&&p.isAlive())p.waitFor();
            if(!localStopRequested&&!localReady){cfg.setProperty("gguf.status","FAILED");cfg.setProperty("cap.local_gguf.text_chat","OFFLINE");save();SwingUtilities.invokeLater(this::refresh);}
        }catch(Exception e){cfg.setProperty("gguf.status","FAILED");cfg.setProperty("cap.local_gguf.text_chat","OFFLINE");save();SwingUtilities.invokeLater(()->{refresh();msg("Local GGUF launch failed: "+e.getMessage());});}
    }
    private void readLocalOutput(Process p){try(BufferedReader r=new BufferedReader(new InputStreamReader(p.getInputStream(),StandardCharsets.UTF_8))){String line;while((line=r.readLine())!=null){String out="LOCAL_GGUF> "+line+"\n";if(state.chatHistory!=null)SwingUtilities.invokeLater(()->state.chatHistory.appendRaw(out));}}catch(Exception ignored){}}
    private boolean localEndpointReady(){
        try{String u="http://"+cfg.getProperty("gguf.host","127.0.0.1")+":"+cfg.getProperty("gguf.port","5001")+"/api/v1/model";HttpRequest q=HttpRequest.newBuilder(URI.create(u)).timeout(java.time.Duration.ofMillis(750)).GET().build();HttpResponse<String> r=client.send(q,HttpResponse.BodyHandlers.ofString());return r.statusCode()/100==2;}catch(Exception e){return false;}
    }
    private String localGenerate(String prompt)throws Exception{
        if(!localReady)throw new IOException("Local GGUF is not ready");String u="http://"+cfg.getProperty("gguf.host","127.0.0.1")+":"+cfg.getProperty("gguf.port","5001")+"/api/v1/generate";String body="{\"prompt\":\""+j(prompt)+"\",\"max_length\":256}";HttpRequest q=HttpRequest.newBuilder(URI.create(u)).header("Content-Type","application/json").POST(HttpRequest.BodyPublishers.ofString(body)).build();HttpResponse<String>r=client.send(q,HttpResponse.BodyHandlers.ofString());if(r.statusCode()/100!=2)throw new IOException("HTTP "+r.statusCode());String raw=r.body();int k=raw.indexOf("\"text\":\"");return k>=0?extract(raw.substring(k),"\"text\":\""):raw;
    }
    private File findKoboldCpp(){
        String configured=cfg.getProperty("gguf.koboldcpp_path","").trim();if(!configured.isBlank()){File f=new File(configured);if(f.isFile())return f;}
        File a=resolveAIDevRoot();String[] rel={"KoboldCpp/koboldcpp","KoboldCpp/koboldcpp.py","koboldcpp/koboldcpp","koboldcpp/koboldcpp.py"};for(String r:rel){File f=new File(a,r);if(f.isFile())return f;}
        String[] names=state.isWindows?new String[]{"koboldcpp.exe","koboldcpp.py"}:new String[]{"koboldcpp","koboldcpp.py"};String path=System.getenv("PATH");if(path!=null)for(String dir:path.split(java.util.regex.Pattern.quote(File.pathSeparator)))for(String n:names){File f=new File(dir,n);if(f.isFile())return f;}return null;
    }
    private void stopLocalGGUF(){localStopRequested=true;stopLocalGGUFProcessOnly();localReady=false;cfg.setProperty("gguf.status","STOPPED");cfg.setProperty("cap.local_gguf.text_chat","UNTESTED");save();refresh();}
    private void stopLocalGGUFProcessOnly(){Process p=localProcess;localProcess=null;if(p!=null&&p.isAlive()){p.destroy();try{if(!p.waitFor(2,TimeUnit.SECONDS))p.destroyForcibly();}catch(Exception ignored){}}}

    private void msg(String x){SwingUtilities.invokeLater(()->JOptionPane.showMessageDialog(panel,x));}
}
