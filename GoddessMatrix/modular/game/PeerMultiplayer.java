package modular.game;

/*
 * PeerMultiplayer.java
 *
 * Explicit, user-started direct IP:port peer transport for the GoddessMatrix
 * Game surface. Nothing listens until the user presses Start Listening.
 *
 * Safety / behavior:
 *   - Direct peer transport only; no relay/friends-list assumption.
 *   - Incoming requests are surfaced to the user before acceptance.
 *   - Two failed outgoing attempts require the port to be re-entered.
 *   - Two consecutive denies place that address in the session blocklist.
 *   - Allowlist counters are inspectable and individually resettable.
 *   - One-way and two-way session modes are explicit.
 *   - Custom world mechanics are enabled only when plugin signatures match.
 *   - Disconnect creates the requested residual chest/statue representation.
 *
 * This is intentionally a small experimental transport, not an internet-facing
 * service. It does not provide encryption/authentication and should be used only
 * with peers the user deliberately chooses to connect to.
 */

import javax.swing.*;
import java.awt.*;
import java.awt.event.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

public class PeerMultiplayer implements AutoCloseable
{
    public enum SessionMode { ONE_WAY, TWO_WAY }

    private static final String PROTOCOL = "GM-P2P/1";
    private static final String BUILD = "V14.45";

    private final WorldState world;
    private final GameFeatureHub features;

    private volatile ServerSocket server;
    private volatile Thread acceptThread;
    private volatile boolean listening = false;

    private volatile Socket peerSocket;
    private volatile PrintWriter peerOut;
    private volatile BufferedReader peerIn;
    private volatile Thread peerReader;
    private volatile String peerAddress = "";
    private volatile SessionMode sessionMode = SessionMode.ONE_WAY;
    private volatile boolean homeSide = true;
    private volatile boolean customMechanicsEnabled = false;
    private volatile boolean sharedExperimentalResidualOverride = false;

    private volatile IncomingRequest pending;

    private final Map<String, Integer> failedAttempts = new LinkedHashMap<>();
    private final Map<String, Integer> lastFailedPort = new LinkedHashMap<>();
    private final Map<String, Integer> denyCounts = new LinkedHashMap<>();
    private final Set<String> blocklist = new LinkedHashSet<>();
    private final Map<String, PeerStats> allowlist = new LinkedHashMap<>();

    private static final class PeerStats {
        int attempts;
        int successes;
    }

    private static final class IncomingRequest {
        final Socket socket;
        final String ip;
        final String version;
        final String pluginSignature;
        final SessionMode requestedMode;
        final float angle;
        final float latitude;
        final boolean experimentalResidualOverride;
        final CountDownLatch decision = new CountDownLatch(1);
        volatile String response = "DENY";
        volatile SessionMode acceptedMode = SessionMode.ONE_WAY;

        IncomingRequest(Socket socket,String ip,String version,String pluginSignature,
                        SessionMode requestedMode,float angle,float latitude,
                        boolean experimentalResidualOverride) {
            this.socket=socket;this.ip=ip;this.version=version;
            this.pluginSignature=pluginSignature;this.requestedMode=requestedMode;
            this.angle=angle;this.latitude=latitude;
            this.experimentalResidualOverride=experimentalResidualOverride;
        }
    }

    public PeerMultiplayer(WorldState world, GameFeatureHub features)
    {
        this.world=world;
        this.features=features;
    }

    public boolean isListening() { return listening && server != null && !server.isClosed(); }
    public boolean isConnected() { return peerSocket != null && peerSocket.isConnected() && !peerSocket.isClosed(); }
    public boolean hasPendingRequest() { return pending != null; }
    public String peerAddress() { return peerAddress; }
    public SessionMode getSessionMode() { return sessionMode; }
    public boolean customMechanicsEnabled() { return customMechanicsEnabled; }

    public synchronized String startListening(int port)
    {
        if (isListening()) return "Already listening on port " + server.getLocalPort() + ".";
        if (port < 1 || port > 65535) return "Port must be between 1 and 65535.";
        try {
            server = new ServerSocket();
            server.setReuseAddress(true);
            server.bind(new InetSocketAddress(port));
            listening=true;
            acceptThread=new Thread(this::acceptLoop,"GoddessMatrix-P2P-Accept");
            acceptThread.setDaemon(true);
            acceptThread.start();
            return "Listening for explicit peer requests on port " + port + ".";
        } catch (IOException e) {
            listening=false;
            closeQuietly(server);
            server=null;
            return "Could not listen on port " + port + ": " + e.getMessage();
        }
    }

    public synchronized void stopListening()
    {
        listening=false;
        closeQuietly(server);
        server=null;
    }

    private void acceptLoop()
    {
        while (listening && server != null && !server.isClosed()) {
            try {
                Socket s=server.accept();
                Thread t=new Thread(() -> handleIncomingSocket(s),
                    "GoddessMatrix-P2P-Incoming");
                t.setDaemon(true);
                t.start();
            } catch (IOException e) {
                if (listening) sleepQuietly(150);
            }
        }
    }

    private void handleIncomingSocket(Socket s)
    {
        String ip=s.getInetAddress()==null?"unknown":s.getInetAddress().getHostAddress();
        if (blocklist.contains(ip)) {
            try(PrintWriter out=new PrintWriter(new OutputStreamWriter(s.getOutputStream(),
                    StandardCharsets.UTF_8),true)){out.println("BLOCKED");}
            catch(IOException ignored){}
            closeQuietly(s);return;
        }
        try {
            s.setSoTimeout(65000);
            BufferedReader in=new BufferedReader(new InputStreamReader(s.getInputStream(),StandardCharsets.UTF_8));
            PrintWriter out=new PrintWriter(new OutputStreamWriter(s.getOutputStream(),StandardCharsets.UTF_8),true);
            String hello=in.readLine();
            IncomingRequest req=parseHello(s,ip,hello);
            if(req==null){out.println("ERROR|BAD_HANDSHAKE");closeQuietly(s);return;}

            if(pending!=null){out.println("BUSY");closeQuietly(s);return;}
            pending=req;

            boolean decided=req.decision.await(60,TimeUnit.SECONDS);
            if(!decided){
                req.response="DENY";
                req.decision.countDown();
            }

            out.println(req.response);
            out.flush();

            if(req.response.startsWith("ACCEPT|")){
                establishAcceptedPeer(s,in,out,req);
                pending=null;
                return;
            }
            pending=null;
            closeQuietly(s);
        } catch(Exception e){
            if(pending!=null && pending.socket==s) pending=null;
            closeQuietly(s);
        }
    }

    private IncomingRequest parseHello(Socket s,String ip,String hello)
    {
        if(hello==null)return null;
        String[] p=hello.split("\\|",-1);
        if(p.length<7 || !PROTOCOL.equals(p[0]))return null;
        SessionMode mode="TWO_WAY".equalsIgnoreCase(p[4])?SessionMode.TWO_WAY:SessionMode.ONE_WAY;
        float a=parseFloat(p[5],world.playerAngleDeg),lat=parseFloat(p[6],world.playerLatDeg);
        boolean experimental=p.length>7 && "EXP1".equalsIgnoreCase(p[7]);
        return new IncomingRequest(s,ip,p[2],p[3],mode,a,lat,experimental);
    }

    public void reviewPending(Component parent)
    {
        IncomingRequest req=pending;
        if(req==null){
            JOptionPane.showMessageDialog(parent,"No incoming peer request is waiting.");
            return;
        }
        String trust=allowlist.containsKey(req.ip)?"ALLOWLISTED":"not allowlisted";
        Object[] options={"Accept","Deny","Block"};
        int action=JOptionPane.showOptionDialog(parent,
            "Incoming peer request\n\nIP: "+req.ip+"\nBuild: "+req.version
            +"\nRequested: "+req.requestedMode+"\nPlugins: "+req.pluginSignature
            +"\nLocal plugin signature: "+features.pluginSignature()
            +"\nExperimental residual override: remote="
            +(req.experimentalResidualOverride?"enabled":"disabled")
            +", local="+(features.isExperimentalResidualOverrideEnabled()?"enabled":"disabled")
            +"\nStatus: "+trust,
            "Multiplayer Request",JOptionPane.DEFAULT_OPTION,
            JOptionPane.QUESTION_MESSAGE,null,options,options[0]);

        if(action==0){
            JComboBox<String> mode=new JComboBox<>(new String[]{"One-way doorway","Two-way boundary merge"});
            int m=JOptionPane.showConfirmDialog(parent,new Object[]{
                    "Choose recipient session mode:",mode},
                    "Accept Peer",JOptionPane.OK_CANCEL_OPTION);
            if(m!=JOptionPane.OK_OPTION)return;
            req.acceptedMode=mode.getSelectedIndex()==1?SessionMode.TWO_WAY:SessionMode.ONE_WAY;
            boolean match=Objects.equals(req.pluginSignature,features.pluginSignature());
            boolean experimentalBoth=match
                    && req.experimentalResidualOverride
                    && features.isExperimentalResidualOverrideEnabled();
            req.response="ACCEPT|"+req.acceptedMode.name()+"|"
                    +world.peerSpawnAngleDeg+"|"+world.peerSpawnLatitude+"|"
                    +(match?"PLUGINS_MATCH":"PLUGINS_BASE_ONLY")+"|"
                    +(experimentalBoth?"EXPERIMENTAL_BOTH":"EXPERIMENTAL_BASE");
            denyCounts.remove(req.ip);
            stats(req.ip).attempts++;
            stats(req.ip).successes++;
        } else if(action==2){
            blocklist.add(req.ip);
            req.response="BLOCK";
            stats(req.ip).attempts++;
        } else {
            int d=denyCounts.getOrDefault(req.ip,0)+1;
            denyCounts.put(req.ip,d);
            stats(req.ip).attempts++;
            if(d>=2){
                blocklist.add(req.ip);
                req.response="BLOCK";
            }else req.response="DENY";
        }
        req.decision.countDown();
    }

    private synchronized void establishAcceptedPeer(Socket s,BufferedReader in,PrintWriter out,
                                                    IncomingRequest req) throws IOException
    {
        disconnectInternal(false);
        peerSocket=s;peerIn=in;peerOut=out;peerAddress=req.ip;
        sessionMode=req.acceptedMode;
        homeSide=true;
        customMechanicsEnabled=Objects.equals(req.pluginSignature,features.pluginSignature());
        sharedExperimentalResidualOverride=customMechanicsEnabled
                && req.experimentalResidualOverride
                && features.isExperimentalResidualOverrideEnabled();
        addOrUpdateRemoteEntity(req.ip,req.angle,req.latitude);
        features.createBoundaryMarker(world, req.ip, sessionMode == SessionMode.TWO_WAY);
        startPeerReader();
    }

    public synchronized String connect(String host,int port,SessionMode requested)
    {
        host=host==null?"":host.trim();
        if(host.isEmpty())return "Host/IP is required.";
        if(port<1||port>65535)return "Port must be between 1 and 65535.";

        Integer failures=failedAttempts.get(host);
        Integer oldPort=lastFailedPort.get(host);
        if(failures!=null && failures>=2 && oldPort!=null && oldPort==port)
            return "Two connection attempts failed. Re-enter a different port before trying again.";

        PeerStats st=stats(host);st.attempts++;
        try {
            Socket s=new Socket();
            s.connect(new InetSocketAddress(host,port),4000);
            s.setSoTimeout(15000);
            BufferedReader in=new BufferedReader(new InputStreamReader(s.getInputStream(),StandardCharsets.UTF_8));
            PrintWriter out=new PrintWriter(new OutputStreamWriter(s.getOutputStream(),StandardCharsets.UTF_8),true);
            out.println(PROTOCOL+"|HELLO|"+BUILD+"|"+features.pluginSignature()+"|"
                    +requested.name()+"|"+world.peerSpawnAngleDeg+"|"+world.peerSpawnLatitude+"|"
                    +(features.isExperimentalResidualOverrideEnabled()?"EXP1":"EXP0"));
            String response=in.readLine();
            if(response==null||!response.startsWith("ACCEPT|")){
                closeQuietly(s);
                failed(host,port);
                return "Peer did not accept the connection: "+String.valueOf(response);
            }

            String[] p=response.split("\\|",-1);
            SessionMode accepted=p.length>1&&"TWO_WAY".equals(p[1])
                    ?SessionMode.TWO_WAY:SessionMode.ONE_WAY;
            float remoteA=p.length>2?parseFloat(p[2],world.playerAngleDeg):world.playerAngleDeg;
            float remoteL=p.length>3?parseFloat(p[3],world.playerLatDeg):world.playerLatDeg;
            boolean pluginMatch=p.length>4&&"PLUGINS_MATCH".equals(p[4]);
            boolean experimentalBoth=p.length>5&&"EXPERIMENTAL_BOTH".equals(p[5]);

            disconnectInternal(false);
            peerSocket=s;peerIn=in;peerOut=out;peerAddress=host;
            sessionMode=accepted;homeSide=false;customMechanicsEnabled=pluginMatch;
            sharedExperimentalResidualOverride=pluginMatch&&experimentalBoth;
            failedAttempts.remove(host);lastFailedPort.remove(host);
            st.successes++;
            addOrUpdateRemoteEntity(host,remoteA,remoteL);
            features.createBoundaryMarker(world, host, sessionMode == SessionMode.TWO_WAY);
            startPeerReader();
            return "Connected to "+host+":"+port+" using "+accepted
                    +(pluginMatch?" with matching custom mechanics.":" in base-mechanics compatibility.");
        }catch(IOException e){
            failed(host,port);
            return "Connection failed: "+e.getMessage();
        }
    }

    private void failed(String host,int port)
    {
        failedAttempts.put(host,failedAttempts.getOrDefault(host,0)+1);
        lastFailedPort.put(host,port);
    }

    private void startPeerReader()
    {
        peerReader=new Thread(() -> {
            try {
                String line;
                while(isConnected() && (line=peerIn.readLine())!=null) handlePeerLine(line);
            }catch(IOException ignored){}
            finally{disconnectInternal(true);}
        },"GoddessMatrix-P2P-Reader");
        peerReader.setDaemon(true);peerReader.start();
    }

    private void handlePeerLine(String line)
    {
        if(line==null)return;
        if(line.startsWith("POS|")){
            String[]p=line.split("\\|",-1);
            if(p.length>=3)addOrUpdateRemoteEntity(peerAddress,parseFloat(p[1],0f),parseFloat(p[2],0f));
        }else if(line.startsWith("CHAT|")){
            String msg=line.substring(5);
            world.chatMessages.addLast(new WorldState.ChatMessage("AI","PEER "+peerAddress+": "+msg));
            while(world.chatMessages.size()>WorldState.MAX_CHAT_MESSAGES)world.chatMessages.removeFirst();
        }else if(line.startsWith("ITEM|") || line.startsWith("FOLLOWER|")){
            // One-way doorways never transport carried items or followers.
            if(sessionMode==SessionMode.TWO_WAY){
                world.pendingEvents.add("PEER_TRANSFER:"+line);
            }
        }else if(line.startsWith("BOUNDARY|")){
            if(sessionMode==SessionMode.TWO_WAY)
                world.pendingEvents.add("BOUNDARY_MERGE:"+line.substring("BOUNDARY|".length()));
        }else if(line.startsWith("SIDE|")){
            homeSide="HOME".equalsIgnoreCase(line.substring(5).trim());
        }
    }

    public void tick()
    {
        if(!isConnected()||peerOut==null)return;
        long now=System.currentTimeMillis();
        if(now%500L<90L){
            peerOut.println("POS|"+world.playerAngleDeg+"|"+world.playerLatDeg);
            peerOut.flush();
        }
    }

    public synchronized void disconnect()
    {
        disconnectInternal(true);
    }

    private synchronized void disconnectInternal(boolean createResidual)
    {
        boolean wasConnected=isConnected();
        Socket old=peerSocket;
        peerSocket=null;peerOut=null;peerIn=null;
        closeQuietly(old);
        if(wasConnected&&createResidual)
            features.createResidualContainer(world,sessionMode==SessionMode.ONE_WAY,homeSide,
                    sharedExperimentalResidualOverride);
        peerAddress="";
        customMechanicsEnabled=false;
        sharedExperimentalResidualOverride=false;
        sessionMode=SessionMode.ONE_WAY;
        homeSide=true;
    }

    public void showControlPanel(Component parent)
    {
        JTextField hostField=new JTextField(peerAddress.isBlank()?"127.0.0.1":peerAddress,18);
        JTextField portField=new JTextField(isListening()?String.valueOf(server.getLocalPort()):"48160",8);
        JComboBox<String> mode=new JComboBox<>(new String[]{"One-way doorway","Two-way boundary merge"});

        for(;;){
            String status="Listening: "+(isListening()?server.getLocalPort():"OFF")
                +" | Connected: "+(isConnected()?peerAddress+" / "+sessionMode:"NO")
                +" | Incoming: "+(hasPendingRequest()?"WAITING":"none");
            Object[] body={"Direct peer IP:",hostField,"Port:",portField,
                "Requested mode:",mode,new JLabel(status)};
            Object[] choices={"Start Listening","Stop Listening","Connect",
                "Review Incoming","Allowlist","Blocklist","Disconnect","Close"};
            int x=JOptionPane.showOptionDialog(parent,body,"Multiplayer Connect",
                    JOptionPane.DEFAULT_OPTION,JOptionPane.PLAIN_MESSAGE,
                    null,choices,choices[7]);
            if(x<0||x==7)return;
            int port=parseInt(portField.getText(),-1);
            if(x==0)message(parent,startListening(port));
            else if(x==1){stopListening();message(parent,"Listening stopped.");}
            else if(x==2){
                SessionMode sm=mode.getSelectedIndex()==1?SessionMode.TWO_WAY:SessionMode.ONE_WAY;
                String host=hostField.getText().trim();
                Integer old=lastFailedPort.get(host);
                if(old!=null&&old!=port){failedAttempts.remove(host);lastFailedPort.remove(host);}
                message(parent,connect(host,port,sm));
            }
            else if(x==3)reviewPending(parent);
            else if(x==4)showAllowlist(parent);
            else if(x==5)showBlocklist(parent);
            else if(x==6){disconnect();message(parent,"Peer disconnected.");}
        }
    }

    private void showAllowlist(Component parent)
    {
        DefaultListModel<String> model=new DefaultListModel<>();
        Runnable refresh=()->{
            model.clear();
            for(Map.Entry<String,PeerStats>e:allowlist.entrySet())
                model.addElement(e.getKey()+" | attempted "+e.getValue().attempts
                    +" | successful "+e.getValue().successes);
        };
        refresh.run();
        JList<String> list=new JList<>(model);
        list.addMouseListener(new MouseAdapter(){
            @Override public void mousePressed(MouseEvent e){if(SwingUtilities.isRightMouseButton(e))popup(e);}
            @Override public void mouseReleased(MouseEvent e){if(SwingUtilities.isRightMouseButton(e))popup(e);}
            private void popup(MouseEvent e){
                int idx=list.locationToIndex(e.getPoint());if(idx<0)return;
                list.setSelectedIndex(idx);
                String raw=model.get(idx);
                String ip=raw.split("\\s+\\|",2)[0].trim();
                JPopupMenu pm=new JPopupMenu();
                JMenuItem ra=new JMenuItem("Reset attempted connects");
                JMenuItem rs=new JMenuItem("Reset successful connects");
                JMenuItem rb=new JMenuItem("Reset both counters");
                JMenuItem rm=new JMenuItem("Remove from Allowlist");
                ra.addActionListener(a->{stats(ip).attempts=0;refresh.run();});
                rs.addActionListener(a->{stats(ip).successes=0;refresh.run();});
                rb.addActionListener(a->{stats(ip).attempts=0;stats(ip).successes=0;refresh.run();});
                rm.addActionListener(a->{allowlist.remove(ip);refresh.run();});
                pm.add(ra);pm.add(rs);pm.add(rb);pm.addSeparator();pm.add(rm);pm.show(list,e.getX(),e.getY());
            }
        });
        JTextField add=new JTextField(16);
        JButton addBtn=new JButton("Add IP");
        addBtn.addActionListener(e->{String ip=add.getText().trim();if(!ip.isEmpty()){allowlist.computeIfAbsent(ip,k->new PeerStats());refresh.run();}});
        JPanel bottom=new JPanel();bottom.add(add);bottom.add(addBtn);
        JPanel p=new JPanel(new BorderLayout());p.add(new JScrollPane(list),BorderLayout.CENTER);p.add(bottom,BorderLayout.SOUTH);
        p.setPreferredSize(new Dimension(430,230));
        JOptionPane.showMessageDialog(parent,p,"Allowlist — right-click a row to Reset #",JOptionPane.PLAIN_MESSAGE);
    }

    private void showBlocklist(Component parent)
    {
        DefaultListModel<String> model=new DefaultListModel<>();
        for(String ip:blocklist)model.addElement(ip);
        JList<String> list=new JList<>(model);
        JButton unblock=new JButton("Unblock");
        unblock.addActionListener(e->{String ip=list.getSelectedValue();if(ip!=null){blocklist.remove(ip);model.removeElement(ip);denyCounts.remove(ip);}});
        JPanel p=new JPanel(new BorderLayout());p.add(new JScrollPane(list),BorderLayout.CENTER);p.add(unblock,BorderLayout.SOUTH);
        p.setPreferredSize(new Dimension(360,220));
        JOptionPane.showMessageDialog(parent,p,"Session Blocklist",JOptionPane.PLAIN_MESSAGE);
    }

    private PeerStats stats(String ip)
    {
        return allowlist.computeIfAbsent(ip,k->new PeerStats());
    }

    private void addOrUpdateRemoteEntity(String id,float a,float lat)
    {
        String label="Peer-"+id;
        for(WorldState.GameEntity e:world.entities)if(label.equals(e.label)){e.angleDeg=a;e.latitude=lat;return;}
        world.entities.add(new WorldState.GameEntity("peer",a,lat,label));
    }

    private static float parseFloat(String s,float def)
    {
        try{return Float.parseFloat(s);}catch(Exception e){return def;}
    }
    private static int parseInt(String s,int def)
    {
        try{return Integer.parseInt(s.trim());}catch(Exception e){return def;}
    }
    private static void message(Component p,String s)
    {
        JOptionPane.showMessageDialog(p,s,"Multiplayer",JOptionPane.INFORMATION_MESSAGE);
    }
    private static void sleepQuietly(long ms){try{Thread.sleep(ms);}catch(InterruptedException ignored){Thread.currentThread().interrupt();}}
    private static void closeQuietly(Closeable c){try{if(c!=null)c.close();}catch(Exception ignored){}}
    private static void closeQuietly(ServerSocket s){try{if(s!=null)s.close();}catch(Exception ignored){}}
    private static void closeQuietly(Socket s){try{if(s!=null)s.close();}catch(Exception ignored){}}

    @Override public void close()
    {
        stopListening();
        disconnectInternal(false);
        IncomingRequest r=pending;
        if(r!=null){r.response="DENY";r.decision.countDown();}
        pending=null;
    }
}
