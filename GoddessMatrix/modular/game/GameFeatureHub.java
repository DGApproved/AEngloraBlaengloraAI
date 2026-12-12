package modular.game;

/*
 * GameFeatureHub.java
 *
 * Additive game capability coordinator for the GoddessMatrix Game surface.
 *
 * This class keeps the feature set requested for AutoKernel(31) inside the
 * GoddessMatrix directory.  It does not rewrite AutoKernel.sh, does not create
 * hidden telemetry, and does not grant plugins authority merely because they
 * are present.
 *
 * Responsibilities:
 *   - AEnglora Blaenglora local identity + configurable NPC honorific.
 *   - Local-only settings and provenance watermark.
 *   - Opt-in external-AI lookup cache and two-step lookup -> spawn flow.
 *   - Static GGUF guide / mutable adaptation folder structure and snapshots.
 *   - Read-only local project-status queries.
 *   - Recent-scene ring buffer for the standalone debug/feedback application.
 *   - 2x PNG + 1x TXT entity/item packages and live section reconciliation.
 *   - Conversational undo/redo for creations managed by this hub.
 *   - Duplicate/conflict picker, saved-folder parking and trash confirmation.
 *   - Additive per-world plugin/experimental directories.
 *   - Long-term fabrication export scaffolding (.stl/.3mf/cut-list).
 *
 * The class is deliberately filesystem-visible.  Users can inspect/edit the
 * data it creates without needing a hidden database.
 */

import javax.imageio.ImageIO;
import javax.swing.*;
import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.time.Instant;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.*;
import java.util.List;
import java.util.function.Consumer;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

public class GameFeatureHub
{
    public static final String LOCAL_AI_NAME = "AEnglora Blaenglora";
    public static final String DEFAULT_HONORIFIC = "the Goddess";

    public interface ExternalLookupHook {
        void request(String provider, String prompt, Consumer<String> callback);
    }
    public interface HybridGuideHook {
        void request(String prompt, Consumer<String> callback);
    }

    private final File gameDir;
    private final File goddessRoot;
    private final File runtimeDir;
    private final File stateDir;
    private final File debugDir;
    private final File worldsDir;
    private final File worldDir;
    private final File projectDir;
    private final File hybridDir;
    private final File adaptationDir;
    private final File datasetDir;
    private final File snapshotDir;
    private final File adapterDir;
    private final File staticGuideDir;
    private final File loreDir;
    private final File worldPluginsDir;
    private final File experimentalDir;
    private final File settingsFile;
    private final File sceneRingFile;
    private final File lookupCacheFile;

    private final Properties settings = new Properties();
    private final Deque<EntityAction> undoStack = new ArrayDeque<>();
    private final Deque<EntityAction> redoStack = new ArrayDeque<>();

    private ExternalLookupHook externalLookupHook;
    private HybridGuideHook hybridGuideHook;
    private Runnable providerConfigHook;
    private Runnable graphicsSettingsHook;

    private long lastSceneRecordMs = 0L;
    private long lastLoreMs = 0L;
    private int adaptationEntries = 0;

    private volatile String lookupSubject = "";
    private volatile String lookupTraits = "";
    private volatile String lookupProvenance = "";

    private static final DateTimeFormatter STAMP =
        DateTimeFormatter.ofPattern("yyyyMMdd-HHmmss").withZone(ZoneOffset.UTC);

    private static final class EntityAction {
        final File packageDir;
        final String name;
        final boolean item;
        EntityAction(File packageDir, String name, boolean item) {
            this.packageDir = packageDir; this.name = name; this.item = item;
        }
    }

    public GameFeatureHub(File gameDir)
    {
        this.gameDir = canonicalOrAbsolute(gameDir);
        File modular = this.gameDir.getParentFile();
        this.goddessRoot = modular != null && modular.getParentFile() != null
                         ? canonicalOrAbsolute(modular.getParentFile())
                         : canonicalOrAbsolute(new File("."));

        runtimeDir = new File(goddessRoot, ".runtime");
        stateDir = new File(gameDir, "state");
        debugDir = new File(goddessRoot, "debug");
        worldsDir = new File(gameDir, "worlds");
        worldDir = new File(worldsDir, "default");
        projectDir = new File(gameDir, "projects");
        hybridDir = new File(gameDir, "hybrid");
        staticGuideDir = new File(hybridDir, "static-gguf");
        adaptationDir = new File(hybridDir, "adaptation");
        datasetDir = new File(adaptationDir, "datasets");
        snapshotDir = new File(adaptationDir, "snapshots");
        adapterDir = new File(adaptationDir, "adapters");
        loreDir = new File(gameDir, "lore");
        worldPluginsDir = new File(worldDir, "plugins");
        experimentalDir = new File(worldDir, "experimental");

        settingsFile = new File(stateDir, "game-settings.properties");
        sceneRingFile = new File(debugDir, "recent-scenes.tsv");
        lookupCacheFile = new File(stateDir, "last-external-lookup.properties");

        initialize();
    }

    private void initialize()
    {
        for (File d : new File[]{
                runtimeDir, new File(runtimeDir, "scratch"), stateDir, debugDir,
                worldsDir, worldDir, new File(worldDir, "section_0/saved"),
                new File(worldDir, "trash"), projectDir, hybridDir,
                staticGuideDir, adaptationDir, datasetDir, snapshotDir, adapterDir,
                loreDir, worldPluginsDir, experimentalDir}) {
            if (d != null) d.mkdirs();
        }

        try {
            File sentinel = new File(goddessRoot, ".goddessmatrix-managed");
            if (!sentinel.exists())
                Files.writeString(sentinel.toPath(),
                    "GoddessMatrix managed root\nCreated=" + Instant.now() + "\n",
                    StandardCharsets.UTF_8, StandardOpenOption.CREATE_NEW);
        } catch (Exception ignored) {}

        seedDefaults();
        loadSettings();
        loadLookupCache();
        seedLore();
        seedExperimentalReadme();
    }

    private void seedDefaults()
    {
        settings.setProperty("LocalAIName", LOCAL_AI_NAME);
        settings.setProperty("NPCHonorific", DEFAULT_HONORIFIC);
        settings.setProperty("AutoExternalLookup", "false");
        settings.setProperty("ExternalLookupProvider", "gemini");
        settings.setProperty("WatermarkSymbol", "✦");
        settings.setProperty("WatermarkLabel", LOCAL_AI_NAME);
        settings.setProperty("TelemetryEnabled", "false");
        settings.setProperty("HybridGuideEnabled", "true");
        settings.setProperty("WorldPluginsEnabled", "true");
        settings.setProperty("ExperimentalResidualOverride", "false");
        settings.setProperty("VRWorkshopEnabled", "false");
        settings.setProperty("ConflictMarkerUnix", "*");
        settings.setProperty("ConflictMarkerWindows", "~");
    }

    private void loadSettings()
    {
        Properties loaded = new Properties();
        if (settingsFile.isFile()) {
            try (InputStream in = new FileInputStream(settingsFile)) {
                loaded.load(in);
            } catch (IOException ignored) {}
        }
        for (String k : loaded.stringPropertyNames())
            settings.setProperty(k, loaded.getProperty(k));
        saveSettings();
    }

    private void saveSettings()
    {
        try {
            stateDir.mkdirs();
            try (OutputStream out = new FileOutputStream(settingsFile)) {
                settings.store(out,
                    "GoddessMatrix Game settings. User-editable; source code is never rewritten.");
            }
        } catch (IOException ignored) {}
    }

    private void loadLookupCache()
    {
        if (!lookupCacheFile.isFile()) return;
        Properties p = new Properties();
        try (InputStream in = new FileInputStream(lookupCacheFile)) {
            p.load(in);
            lookupSubject = p.getProperty("Subject", "");
            lookupTraits = p.getProperty("Traits", "");
            lookupProvenance = p.getProperty("Provenance", "");
        } catch (IOException ignored) {}
    }

    private void saveLookupCache()
    {
        Properties p = new Properties();
        p.setProperty("Subject", lookupSubject);
        p.setProperty("Traits", lookupTraits);
        p.setProperty("Provenance", lookupProvenance);
        p.setProperty("CachedAt", Instant.now().toString());
        try (OutputStream out = new FileOutputStream(lookupCacheFile)) {
            p.store(out, "Last explicit external lookup; retained for two-step spawn flow.");
        } catch (IOException ignored) {}
    }

    private void seedLore()
    {
        File f = new File(loreDir, "mnemonic_relics.txt");
        if (f.exists()) return;
        String lore =
            "# Aenglorian mnemonic relics\n"
          + "# These are deliberately vague world-lore fragments, not build manuals.\n"
          + "A shard marked 243D casts only a three-dimensional shadow when held to ordinary light.\n"
          + "An old key remembers a wireless door, but never says whether the door was WUSB or something older.\n"
          + "A slim pre-boot relic describes itself as a waypoint between firmware and the thing that wakes next.\n"
          + "A sealed boot-key box insists that observation and authority are different permissions.\n";
        try { Files.writeString(f.toPath(), lore, StandardCharsets.UTF_8,
                StandardOpenOption.CREATE_NEW); } catch (IOException ignored) {}
    }

    private void seedExperimentalReadme()
    {
        File f = new File(experimentalDir, "README.txt");
        if (f.exists()) return;
        String s =
            "Experimental world overrides live here.\n"
          + "They are additive and local to this world. Peer custom mechanics are used\n"
          + "only when both peers report the same plugin signature.\n"
          + "Deleting or disabling an override must not rewrite AutoKernel.sh.\n";
        try { Files.writeString(f.toPath(), s, StandardCharsets.UTF_8,
                StandardOpenOption.CREATE_NEW); } catch (IOException ignored) {}
    }

    public File getGoddessRoot() { return goddessRoot; }
    public File getDebugDir() { return debugDir; }
    public File getWorldDir() { return worldDir; }
    public File getWorldPluginsDir() { return worldPluginsDir; }

    public String localAIName() { return settings.getProperty("LocalAIName", LOCAL_AI_NAME); }
    public String npcHonorific() { return settings.getProperty("NPCHonorific", DEFAULT_HONORIFIC); }
    public boolean isTelemetryEnabled() { return boolSetting("TelemetryEnabled"); }
    public boolean isAutoExternalLookupEnabled() { return boolSetting("AutoExternalLookup"); }
    public boolean isHybridGuideEnabled() { return boolSetting("HybridGuideEnabled"); }
    public boolean isExperimentalResidualOverrideEnabled() { return boolSetting("ExperimentalResidualOverride"); }

    private boolean boolSetting(String key)
    {
        return Boolean.parseBoolean(settings.getProperty(key, "false"));
    }

    public void setExternalLookupHook(ExternalLookupHook hook) { externalLookupHook = hook; }
    public void setHybridGuideHook(HybridGuideHook hook) { hybridGuideHook = hook; }
    public void setProviderConfigHook(Runnable hook) { providerConfigHook = hook; }
    public void setGraphicsSettingsHook(Runnable hook) { graphicsSettingsHook = hook; }

    public void showSettingsDialog(Component parent)
    {
        JTextField honorific = new JTextField(npcHonorific(), 20);
        JTextField symbol = new JTextField(settings.getProperty("WatermarkSymbol", "✦"), 8);
        JTextField label = new JTextField(settings.getProperty("WatermarkLabel", LOCAL_AI_NAME), 20);
        JCheckBox lookup = new JCheckBox("Allow automatic external lookup", isAutoExternalLookupEnabled());
        JCheckBox telemetry = new JCheckBox("Enable game host telemetry", isTelemetryEnabled());
        JCheckBox guide = new JCheckBox("Use static local GGUF as background guide when available", isHybridGuideEnabled());
        JCheckBox plugins = new JCheckBox("Enable additive world plugins", boolSetting("WorldPluginsEnabled"));
        JCheckBox residual = new JCheckBox("Experimental multiplayer residual override",
                                           boolSetting("ExperimentalResidualOverride"));
        JCheckBox vr = new JCheckBox("Experimental VR workshop / fabrication path",
                                     boolSetting("VRWorkshopEnabled"));

        JButton graphics = new JButton("Graphics...");
        graphics.addActionListener(e -> {
            if (graphicsSettingsHook != null) graphicsSettingsHook.run();
        });
        JButton provider = new JButton("API / External AI setup");
        provider.addActionListener(e -> {
            if (providerConfigHook != null) providerConfigHook.run();
        });
        JButton debug = new JButton("Open Debug / Feedback App");
        debug.addActionListener(e -> launchDebugApp(parent));
        JButton importEdited = new JButton("Import Edited Entity Folder");
        importEdited.addActionListener(e -> chooseEditedEntity(parent));
        JButton fabrication = new JButton("Fabrication Export...");
        fabrication.addActionListener(e -> chooseFabricationExport(parent));
        JButton pluginFolder = new JButton("Open World Plugins Folder");
        pluginFolder.addActionListener(e -> openFolder(worldPluginsDir));

        JPanel p = new JPanel();
        p.setLayout(new BoxLayout(p, BoxLayout.Y_AXIS));
        p.add(new JLabel("Local AI: " + localAIName()));
        p.add(new JLabel("NPC honorific:")); p.add(honorific);
        p.add(new JLabel("Watermark symbol:")); p.add(symbol);
        p.add(new JLabel("Watermark label:")); p.add(label);
        p.add(lookup); p.add(telemetry); p.add(guide); p.add(plugins); p.add(residual); p.add(vr);
        p.add(Box.createVerticalStrut(6));
        p.add(graphics); p.add(provider); p.add(debug); p.add(importEdited); p.add(fabrication); p.add(pluginFolder);

        if (JOptionPane.showConfirmDialog(parent, p, "Game Settings",
                JOptionPane.OK_CANCEL_OPTION, JOptionPane.PLAIN_MESSAGE)
                == JOptionPane.OK_OPTION) {
            settings.setProperty("NPCHonorific", honorific.getText().trim().isEmpty()
                    ? DEFAULT_HONORIFIC : honorific.getText().trim());
            settings.setProperty("WatermarkSymbol", symbol.getText().trim().isEmpty()
                    ? "✦" : symbol.getText().trim());
            settings.setProperty("WatermarkLabel", label.getText().trim().isEmpty()
                    ? LOCAL_AI_NAME : label.getText().trim());
            settings.setProperty("AutoExternalLookup", String.valueOf(lookup.isSelected()));
            settings.setProperty("TelemetryEnabled", String.valueOf(telemetry.isSelected()));
            settings.setProperty("HybridGuideEnabled", String.valueOf(guide.isSelected()));
            settings.setProperty("WorldPluginsEnabled", String.valueOf(plugins.isSelected()));
            settings.setProperty("ExperimentalResidualOverride", String.valueOf(residual.isSelected()));
            settings.setProperty("VRWorkshopEnabled", String.valueOf(vr.isSelected()));
            saveSettings();
        }
    }

    public void renderWatermark(Graphics2D g, int W, int H, boolean connected)
    {
        String symbol = settings.getProperty("WatermarkSymbol", "✦");
        String label = settings.getProperty("WatermarkLabel", LOCAL_AI_NAME);
        String s = symbol + " Created with " + label;
        g.setFont(new Font("SansSerif", Font.PLAIN, 9));
        FontMetrics fm = g.getFontMetrics();
        int pad = 6, bw = fm.stringWidth(s) + 26, bh = 20, x = 8, y = H - bh - 8;
        g.setColor(new Color(0,0,0,95));
        g.fillRoundRect(x,y,bw,bh,9,9);
        g.setColor(new Color(230,230,240,145));
        g.drawString(s,x+pad,y+14);
        g.setColor(connected ? new Color(80,220,120,180) : new Color(150,150,160,130));
        g.fillOval(x+bw-14,y+7,6,6);
    }

    public void recordScene(WorldState world)
    {
        long now = System.currentTimeMillis();
        if (now - lastSceneRecordMs < 5000L) return;
        lastSceneRecordMs = now;
        String line = now + "\t"
            + clean(WorldState.celestialName(world.activePlanet)) + "\t"
            + String.format(Locale.ROOT,"%.2f",world.playerAngleDeg) + "\t"
            + String.format(Locale.ROOT,"%.2f",world.playerLatDeg) + "\t"
            + String.format(Locale.ROOT,"%.2f",world.playerAltitudeFeet) + "\t"
            + world.entities.size() + "\t" + clean(world.narrateText);
        try {
            List<String> lines = sceneRingFile.isFile()
                    ? Files.readAllLines(sceneRingFile.toPath(), StandardCharsets.UTF_8)
                    : new ArrayList<>();
            lines.add(line);
            if (lines.size() > 64) lines = new ArrayList<>(lines.subList(lines.size()-64, lines.size()));
            Files.write(sceneRingFile.toPath(), lines, StandardCharsets.UTF_8,
                    StandardOpenOption.CREATE, StandardOpenOption.TRUNCATE_EXISTING);
        } catch (IOException ignored) {}
    }

    public void recordAdaptation(String role, String text)
    {
        if (text == null || text.isBlank()) return;
        File f = new File(datasetDir, "game-session.tsv");
        String line = Instant.now() + "\t" + clean(role) + "\t" + clean(text) + "\n";
        try {
            Files.writeString(f.toPath(), line, StandardCharsets.UTF_8,
                StandardOpenOption.CREATE, StandardOpenOption.APPEND);
            adaptationEntries++;
            if (adaptationEntries % 25 == 0) snapshotAdaptation();
        } catch (IOException ignored) {}
    }

    public void snapshotAdaptation()
    {
        File src = new File(datasetDir, "game-session.tsv");
        if (!src.isFile()) return;
        File dst = new File(snapshotDir, "game-session-" + STAMP.format(Instant.now()) + ".tsv");
        try {
            Files.copy(src.toPath(), dst.toPath());
            // Rollback snapshots are created read-only. Users remain sovereign
            // over their files and may deliberately change permissions later,
            // but ordinary runtime code never mutates a completed snapshot.
            dst.setWritable(false, false);
        }
        catch (FileAlreadyExistsException ignored) {}
        catch (IOException ignored) {}
    }

    public void requestHybridGuide(String prompt, Consumer<String> callback)
    {
        if (!isHybridGuideEnabled() || hybridGuideHook == null) return;
        hybridGuideHook.request(prompt, result -> {
            if (result != null && !result.isBlank()) {
                File f = new File(staticGuideDir, "last-guide.txt");
                try {
                    Files.writeString(f.toPath(),
                        "Prompt:\n" + prompt + "\n\nGuide:\n" + result + "\n",
                        StandardCharsets.UTF_8, StandardOpenOption.CREATE,
                        StandardOpenOption.TRUNCATE_EXISTING);
                } catch (IOException ignored) {}
                if (callback != null) callback.accept(result);
            }
        });
    }

    public String handleLocalChat(String text, WorldState world)
    {
        if (text == null) return null;
        String t = text.trim();
        String lower = t.toLowerCase(Locale.ROOT);

        recordAdaptation("YOU", t);

        if (lower.equals("who are you") || lower.equals("what is your name")
                || lower.equals("who is the goddess")) {
            return "I am " + localAIName() + "; local NPCs currently call me "
                 + npcHonorific() + ".";
        }

        if (lower.startsWith("call the goddess ")) {
            String h = t.substring("call the goddess ".length()).trim();
            if (!h.isEmpty()) {
                settings.setProperty("NPCHonorific", h); saveSettings();
                return "NPC honorific updated locally to \"" + h + "\".";
            }
        }
        if (lower.startsWith("npc honorific ")) {
            String h = t.substring("npc honorific ".length()).trim();
            if (!h.isEmpty()) {
                settings.setProperty("NPCHonorific", h); saveSettings();
                return "NPC honorific updated locally to \"" + h + "\".";
            }
        }

        if (lower.startsWith("project status ")) {
            return projectStatus(t.substring("project status ".length()).trim());
        }

        if (lower.equals("undo") || lower.contains("undo that last creation")) {
            return undoLast(world);
        }
        if (lower.equals("redo") || lower.startsWith("redo it")) {
            return redoLast(world);
        }

        if (lower.contains("use that description to generate one")
                || lower.contains("use that description to make one")) {
            if (lookupSubject.isBlank() || lookupTraits.isBlank())
                return "No cached external description is available yet.";
            WorldState.GameEntity e = createEntityFromLookup(world);
            return e == null ? "The cached description could not be turned into an entity package."
                             : "Created " + e.label + " from the cached description; provenance is stored with it.";
        }

        String[] providers = {"gemini","chatgpt","claude"};
        for (String provider : providers) {
            String prefix = "ask " + provider + " ";
            if (lower.startsWith(prefix)) {
                String q = t.substring(prefix.length()).trim();
                if (q.isEmpty()) return "Please include a lookup subject or question.";
                requestExternal(provider, q, world);
                return "External lookup requested from " + provider
                     + ". The result will be cached locally for a follow-up creation request.";
            }
        }

        if (isAutoExternalLookupEnabled() && lower.startsWith("what does ")
                && (lower.endsWith(" look like") || lower.endsWith(" look like?"))) {
            String subject = t.substring("what does ".length())
                    .replaceFirst("(?i)\\s+look like\\??$", "").trim();
            if (!subject.isEmpty()) {
                String provider = settings.getProperty("ExternalLookupProvider","gemini");
                requestExternal(provider, "Describe how " + subject + " looks", world);
                return "Automatic lookup is enabled; requesting a visual description of " + subject + ".";
            }
        }

        return null;
    }

    private void requestExternal(String provider, String question, WorldState world)
    {
        if (externalLookupHook == null) {
            world.narrateText = "External provider bridge is not active.";
            world.narrateExpireMs = System.currentTimeMillis() + 5000L;
            return;
        }
        String subject = inferSubject(question);
        externalLookupHook.request(provider,
            "Give a concise visual description useful for creating an in-world entity. "
          + "Do not claim provenance beyond this response. Request: " + question,
            result -> {
                if (result == null || result.isBlank()) return;
                lookupSubject = subject;
                lookupTraits = result.trim();
                lookupProvenance = "external:" + provider + ":" + Instant.now();
                saveLookupCache();
                recordAdaptation("EXTERNAL_" + provider.toUpperCase(Locale.ROOT), result);
                SwingUtilities.invokeLater(() -> {
                    world.narrateText = "Description cached for " + subject + ".";
                    world.narrateExpireMs = System.currentTimeMillis() + 5000L;
                });
            });
    }

    private String inferSubject(String q)
    {
        String s = q == null ? "entity" : q.trim();
        s = s.replaceFirst("(?i)^how\\s+", "")
             .replaceFirst("(?i)^what\\s+", "")
             .replaceFirst("(?i)\\s+looks?\\s+like\\??$", "")
             .replaceFirst("(?i)\\s+looks?\\??$", "");
        return s.isBlank() ? "entity" : s;
    }

    private String projectStatus(String project)
    {
        String safe = safeName(project);
        if (safe.isBlank()) return "Project name required.";
        File[] choices = {
            new File(projectDir, safe + ".status"),
            new File(projectDir, safe + ".txt"),
            new File(projectDir, safe + ".md")
        };
        for (File f : choices) if (f.isFile()) {
            try {
                String s = Files.readString(f.toPath(), StandardCharsets.UTF_8);
                if (s.length() > 1200) s = s.substring(0,1200) + "\n...";
                return "Read-only project status [" + project + "]:\n" + s;
            } catch (IOException e) {
                return "Project status could not be read: " + e.getMessage();
            }
        }
        return "No registered local status file for \"" + project + "\" under "
             + projectDir.getAbsolutePath() + ".";
    }

    private WorldState.GameEntity createEntityFromLookup(WorldState world)
    {
        String name = safeName(lookupSubject);
        if (name.isBlank()) name = "GeneratedEntity";
        try {
            File dir = createEntityPackage(name, false, world.playerAngleDeg,
                    world.playerLatDeg, lookupTraits, lookupProvenance);
            WorldState.GameEntity e = new WorldState.GameEntity(
                    "entity", world.playerAngleDeg, world.playerLatDeg,
                    name, dir, name, false);
            world.entities.add(e);
            undoStack.push(new EntityAction(dir, name, false));
            redoStack.clear();
            return e;
        } catch (Exception e) {
            return null;
        }
    }

    public File createEntityPackage(String requestedName, boolean item,
                                    float angle, float lat,
                                    String traits, String provenance) throws IOException
    {
        String name = safeName(requestedName);
        if (name.isBlank()) name = item ? "Item" : "Entity";
        int section = sectionFor(angle, lat);
        File parent = new File(worldDir, "section_" + section + "/entities");
        parent.mkdirs();
        File dir = uniqueDirectory(parent, name);
        dir.mkdirs();

        File front = new File(dir, "front.png");
        File back = new File(dir, "back.png");
        writePlaceholderPng(front, item ? new Color(180,160,110) : new Color(105,160,210), "F");
        writePlaceholderPng(back, item ? new Color(120,100,80) : new Color(80,105,150), "B");

        Properties d = new Properties();
        d.setProperty("DefaultName", dir.getName());
        d.setProperty("NickName", requestedName == null ? dir.getName() : requestedName);
        d.setProperty("Kind", item ? "Item" : "Entity");
        d.setProperty("FrontPng", front.getName());
        d.setProperty("BackPng", back.getName());
        d.setProperty("EdgeCol", item ? "#806040" : "#506A96");
        d.setProperty("HingeAxis", item ? "Optional:Y" : "None");
        d.setProperty("Motion", item ? "StaticOrHinge" : "FreeLocomotion");
        d.setProperty("RenderStage", "Directional2DCardboardCutout");
        d.setProperty("VoiceLines", "");
        d.setProperty("LearnedPrefs", "");
        d.setProperty("Capabilities", "");
        d.setProperty("CtxWin", "0");
        d.setProperty("WmkSlot", "BottomRight");
        d.setProperty("AngleDeg", Float.toString(angle));
        d.setProperty("Latitude", Float.toString(lat));
        d.setProperty("Section", Integer.toString(section));
        d.setProperty("CreatedWith", localAIName());
        d.setProperty("Traits", traits == null ? "" : traits);
        d.setProperty("Provenance", provenance == null ? "local" : provenance);
        d.setProperty("CreatedAt", Instant.now().toString());
        saveDescriptor(new File(dir, "entity.txt"), d);
        return dir;
    }

    private void writePlaceholderPng(File file, Color c, String mark) throws IOException
    {
        BufferedImage img = new BufferedImage(64,64,BufferedImage.TYPE_INT_ARGB);
        Graphics2D g = img.createGraphics();
        g.setColor(new Color(0,0,0,0)); g.fillRect(0,0,64,64);
        g.setColor(c); g.fillRoundRect(7,7,50,50,12,12);
        g.setColor(new Color(255,255,255,210));
        g.setFont(new Font("SansSerif",Font.BOLD,18));
        FontMetrics fm=g.getFontMetrics();
        g.drawString(mark,32-fm.stringWidth(mark)/2,38);
        g.dispose();
        ImageIO.write(img,"png",file);
    }

    private void saveDescriptor(File f, Properties p) throws IOException
    {
        try (Writer w = new OutputStreamWriter(new FileOutputStream(f), StandardCharsets.UTF_8)) {
            for (String key : new TreeSet<>(p.stringPropertyNames()))
                w.write(key + "=" + p.getProperty(key,"").replace("\n","\\n") + "\n");
        }
    }

    private Properties loadDescriptor(File f)
    {
        Properties p = new Properties();
        if (!f.isFile()) return p;
        try (Reader r = new InputStreamReader(new FileInputStream(f), StandardCharsets.UTF_8)) {
            p.load(r);
        } catch (IOException ignored) {}
        return p;
    }

    public void reconcileEntityPackages(WorldState world)
    {
        for (WorldState.GameEntity e : new ArrayList<>(world.entities)) {
            if (e.packageDir == null || !e.packageDir.isDirectory()) continue;
            int target = sectionFor(e.angleDeg, e.latitude);
            File descriptor = new File(e.packageDir, "entity.txt");
            Properties p = loadDescriptor(descriptor);
            int current;
            try { current = Integer.parseInt(p.getProperty("Section","-1")); }
            catch (NumberFormatException ex) { current = -1; }
            if (current == target) continue;
            File targetParent = new File(worldDir, "section_" + target + "/entities");
            targetParent.mkdirs();
            File dest = uniqueDirectory(targetParent, e.packageDir.getName());
            try {
                Files.move(e.packageDir.toPath(), dest.toPath());
                e.packageDir = dest;
                p.setProperty("Section", Integer.toString(target));
                p.setProperty("AngleDeg", Float.toString(e.angleDeg));
                p.setProperty("Latitude", Float.toString(e.latitude));
                saveDescriptor(new File(dest,"entity.txt"),p);
            } catch (IOException ignored) {}
        }
    }

    private int sectionFor(float angle, float lat)
    {
        float a = angle % 360f; if (a < 0) a += 360f;
        int lonBand = Math.min(7, Math.max(0, (int)(a / 45f)));
        int latBand = Math.min(3, Math.max(0, (int)((lat + 90f) / 45f)));
        return 1 + lonBand * 4 + latBand;
    }

    public String unloadToSaved(WorldState.GameEntity e)
    {
        if (e == null || e.packageDir == null || !e.packageDir.isDirectory()) return "No package to unload.";
        File saved = new File(worldDir, "section_0/saved");
        saved.mkdirs();
        File dest = uniqueDirectory(saved, e.packageDir.getName());
        try {
            Files.move(e.packageDir.toPath(), dest.toPath());
            e.packageDir = dest;
            return "Parked " + e.label + " in section_0/saved.";
        } catch (IOException x) { return "Could not park entity: " + x.getMessage(); }
    }

    public boolean confirmTrash(Component parent, WorldState.GameEntity e)
    {
        if (e == null || e.packageDir == null || !e.packageDir.exists()) return false;
        int r = JOptionPane.showConfirmDialog(parent,
            "Move the saved entity package to the world's Trash?\n" + e.packageDir,
            "Confirm Trash", JOptionPane.YES_NO_OPTION, JOptionPane.WARNING_MESSAGE);
        if (r != JOptionPane.YES_OPTION) return false;
        File trash = new File(worldDir, "trash");
        trash.mkdirs();
        File dest = uniqueDirectory(trash, STAMP.format(Instant.now()) + "-" + e.packageDir.getName());
        try { Files.move(e.packageDir.toPath(),dest.toPath()); e.packageDir=dest; return true; }
        catch (IOException ex) { return false; }
    }

    private String undoLast(WorldState world)
    {
        if (undoStack.isEmpty()) return "Nothing created by this session is available to undo.";
        EntityAction a = undoStack.pop();
        File saved = new File(worldDir, "section_0/saved");
        saved.mkdirs();
        File dest = uniqueDirectory(saved, a.packageDir.getName());
        try {
            if (a.packageDir.exists()) Files.move(a.packageDir.toPath(), dest.toPath());
            world.entities.removeIf(e -> e.packageDir != null && sameFile(e.packageDir, a.packageDir));
            redoStack.push(new EntityAction(dest, a.name, a.item));
            return "Undid creation of " + a.name + "; package parked in section_0/saved.";
        } catch (IOException e) { undoStack.push(a); return "Undo failed: " + e.getMessage(); }
    }

    private String redoLast(WorldState world)
    {
        if (redoStack.isEmpty()) return "Nothing is available to redo.";
        EntityAction a = redoStack.pop();
        try {
            File parent = new File(worldDir, "section_" + sectionFor(world.playerAngleDeg, world.playerLatDeg) + "/entities");
            parent.mkdirs();
            File dest = uniqueDirectory(parent, a.name);
            Files.move(a.packageDir.toPath(), dest.toPath());
            WorldState.GameEntity e = new WorldState.GameEntity(a.item ? "item":"entity",
                    world.playerAngleDeg, world.playerLatDeg, a.name, dest, a.name, a.item);
            world.entities.add(e);
            undoStack.push(new EntityAction(dest,a.name,a.item));
            return "Redid " + a.name + ".";
        } catch (IOException e) { redoStack.push(a); return "Redo failed: " + e.getMessage(); }
    }

    public void createBoundaryMarker(WorldState world, String peer, boolean twoWay)
    {
        String safePeer = safeName(peer);
        if (safePeer.isBlank()) safePeer = "peer";
        String name = twoWay ? "SharedBoundary-" + safePeer : "OneWayDoorway-" + safePeer;
        try {
            File dir = createEntityPackage(name, true,
                    world.peerSpawnAngleDeg, world.peerSpawnLatitude,
                    twoWay
                        ? "Mutual world boundary marker; two-way crossing may exchange items/companions."
                        : "One-way doorway; return is permitted but followers/items remain on their origin side.",
                    "multiplayer-session");
            world.entities.add(new WorldState.GameEntity("item",
                    world.peerSpawnAngleDeg, world.peerSpawnLatitude,
                    name, dir, name, true));
        } catch (IOException ignored) {}
    }

    public void createResidualContainer(WorldState world, boolean oneWay, boolean onHomeSide)
    {
        createResidualContainer(world, oneWay, onHomeSide, false);
    }

    public void createResidualContainer(WorldState world, boolean oneWay, boolean onHomeSide,
                                        boolean peerExperimentalOverride)
    {
        boolean itemStatue = oneWay && onHomeSide;
        // Experimental inversion is honored only when both peers explicitly
        // enabled it. A local preference alone never changes shared mechanics.
        boolean override = boolSetting("ExperimentalResidualOverride")
                        && peerExperimentalOverride;
        String type = itemStatue ? "PlayerStatue" : "ResidualChest";
        if (override) type = itemStatue ? "ResidualChest" : "PlayerStatue";
        try {
            File dir = createEntityPackage(type, true, world.playerAngleDeg,
                    world.playerLatDeg,
                    "Residual multiplayer items; breakable/repositionable container.",
                    "multiplayer-disconnect");
            world.entities.add(new WorldState.GameEntity("item",world.playerAngleDeg,
                world.playerLatDeg,type,dir,type,true));
        } catch (IOException ignored) {}
    }

    public String pluginSignature()
    {
        if (!boolSetting("WorldPluginsEnabled")) return "plugins-disabled";
        try {
            List<String> names = new ArrayList<>();
            File[] files = worldPluginsDir.listFiles();
            if (files != null) for (File f : files)
                if (f.isFile()) names.add(f.getName() + ":" + f.length());
            Collections.sort(names);
            java.security.MessageDigest md = java.security.MessageDigest.getInstance("SHA-256");
            byte[] dig = md.digest(String.join("\n",names).getBytes(StandardCharsets.UTF_8));
            StringBuilder b=new StringBuilder();
            for (int i=0;i<8 && i<dig.length;i++) b.append(String.format("%02x",dig[i]));
            return b.toString();
        } catch (Exception e) { return "unknown"; }
    }

    public void maybeSurfaceLore(WorldState world)
    {
        long now = System.currentTimeMillis();
        if (now - lastLoreMs < 300000L || !world.narrateText.isBlank()) return;
        lastLoreMs = now;
        File f = new File(loreDir,"mnemonic_relics.txt");
        try {
            List<String> lines = Files.readAllLines(f.toPath(),StandardCharsets.UTF_8);
            List<String> lore = new ArrayList<>();
            for (String line : lines) if (!line.isBlank() && !line.startsWith("#")) lore.add(line);
            if (lore.isEmpty()) return;
            int idx = (int)((now / 300000L) % lore.size());
            world.narrateText = lore.get(idx);
            world.narrateExpireMs = now + 7000L;
        } catch (IOException ignored) {}
    }

    public void launchDebugApp(Component parent)
    {
        try {
            Class<?> c = Class.forName("debug.FeedbackApp");
            c.getMethod("launch", File.class).invoke(null, goddessRoot);
        } catch (Exception e) {
            JOptionPane.showMessageDialog(parent,
                "Debug application is unavailable.\nExpected generated source: debug/FeedbackApp.java\n"
                + e.getMessage(), "Debug App", JOptionPane.INFORMATION_MESSAGE);
        }
    }

    private void chooseEditedEntity(Component parent)
    {
        JFileChooser fc = new JFileChooser();
        fc.setFileSelectionMode(JFileChooser.DIRECTORIES_ONLY);
        if (fc.showOpenDialog(parent) != JFileChooser.APPROVE_OPTION) return;
        File edited = fc.getSelectedFile();
        File live = findLiveEntityPackage(edited.getName());
        if (live == null) {
            JOptionPane.showMessageDialog(parent,
                "No live package with the same default folder name was found.\n"
              + "The edited folder was not changed.", "Entity Import",
                JOptionPane.INFORMATION_MESSAGE);
            return;
        }
        resolveConflict(parent, live, edited);
    }

    private File findLiveEntityPackage(String name)
    {
        for (int i=1;i<=32;i++) {
            File f = new File(worldDir,"section_"+i+"/entities/"+name);
            if (f.isDirectory()) return f;
        }
        return null;
    }

    public void resolveConflict(Component parent, File live, File edited)
    {
        if (live == null || edited == null || !live.isDirectory() || !edited.isDirectory()) return;
        String marker = System.getProperty("os.name","").toLowerCase(Locale.ROOT).contains("win")
                ? settings.getProperty("ConflictMarkerWindows","~")
                : settings.getProperty("ConflictMarkerUnix","*");

        JCheckBox liveUse = new JCheckBox("Use in-game entity", true);
        JCheckBox editUse = new JCheckBox("Use edited entity", false);
        JTextField liveName = new JTextField(live.getName() + marker, 22);
        JTextField editName = new JTextField(edited.getName(), 22);
        JButton liveFiles = new JButton("▶ files");
        JButton editFiles = new JButton("▶ files");
        liveFiles.addActionListener(e -> showFileList(parent,live));
        editFiles.addActionListener(e -> showFileList(parent,edited));

        JPanel rows = new JPanel(new GridLayout(2,4,4,4));
        rows.add(liveFiles); rows.add(liveUse); rows.add(liveName); rows.add(new JLabel("default"));
        rows.add(editFiles); rows.add(editUse); rows.add(editName); rows.add(new JLabel("edited"));

        JButton allDefault = new JButton("All default");
        JButton allEdited = new JButton("All edited");
        allDefault.addActionListener(e -> { liveUse.setSelected(true); editUse.setSelected(false); });
        allEdited.addActionListener(e -> { liveUse.setSelected(false); editUse.setSelected(true); });
        JPanel outer = new JPanel(new BorderLayout(4,4));
        outer.add(rows,BorderLayout.CENTER);
        JPanel b=new JPanel(); b.add(allDefault); b.add(allEdited); outer.add(b,BorderLayout.SOUTH);

        if (JOptionPane.showConfirmDialog(parent,outer,"Entity Conflict",
                JOptionPane.OK_CANCEL_OPTION,JOptionPane.PLAIN_MESSAGE)!=JOptionPane.OK_OPTION) return;

        String ln=safeNameForOS(liveName.getText(),marker);
        String en=safeNameForOS(editName.getText(),marker);
        if (ln.equals(en)) ln = safeNameForOS(ln + marker,marker);

        File parentDir = live.getParentFile();
        try {
            if (liveUse.isSelected()) {
                File target = uniqueDirectory(parentDir,ln);
                if (!sameFile(live,target)) Files.move(live.toPath(),target.toPath());
            }
            if (editUse.isSelected()) {
                File target = uniqueDirectory(parentDir,en);
                copyDirectory(edited.toPath(),target.toPath());
            }
        } catch (IOException ex) {
            JOptionPane.showMessageDialog(parent,"Conflict operation failed: "+ex.getMessage());
        }
    }

    private void showFileList(Component parent, File dir)
    {
        StringBuilder b=new StringBuilder();
        File[] f=dir.listFiles();
        if(f!=null)for(File x:f)b.append(x.getName()).append("  ").append(x.isFile()?x.length():0).append(" bytes\n");
        JOptionPane.showMessageDialog(parent,b.length()==0?"(empty)":b.toString(),
                dir.getName(),JOptionPane.INFORMATION_MESSAGE);
    }

    private String safeNameForOS(String s,String displayMarker)
    {
        String x=s==null?"":s.trim();
        boolean win=System.getProperty("os.name","").toLowerCase(Locale.ROOT).contains("win");
        if(win)x=x.replaceAll("[<>:\"/\\\\|?*]","_");
        else x=x.replace('/','_');
        return x.isBlank()?"Entity":x;
    }

    private void chooseFabricationExport(Component parent)
    {
        JFileChooser fc=new JFileChooser(worldDir);
        fc.setFileSelectionMode(JFileChooser.DIRECTORIES_ONLY);
        if(fc.showOpenDialog(parent)!=JFileChooser.APPROVE_OPTION)return;
        File dir=fc.getSelectedFile();
        File out=exportFabrication(dir);
        JOptionPane.showMessageDialog(parent,out==null?"Export failed.":"Exported to:\n"+out,
                "Fabrication Export",JOptionPane.INFORMATION_MESSAGE);
    }

    public File exportFabrication(File entityPackage)
    {
        if(entityPackage==null||!entityPackage.isDirectory())return null;
        File out=new File(entityPackage,"fabrication");
        out.mkdirs();
        try {
            String stl="solid entity\n"
                    +" facet normal 0 0 1\n  outer loop\n"
                    +"   vertex 0 0 0\n   vertex 1 0 0\n   vertex 0 1 0\n"
                    +"  endloop\n endfacet\nendsolid entity\n";
            Files.writeString(new File(out,"model.stl").toPath(),stl,StandardCharsets.UTF_8);
            Files.writeString(new File(out,"cut-list.txt").toPath(),
                "Experimental fabrication export\n"
               +"Entity="+entityPackage.getName()+"\n"
               +"PanelFront=1\nPanelBack=1\n"
               +"Review dimensions manually before fabrication.\n",StandardCharsets.UTF_8);
            File mf=new File(out,"model.3mf");
            try(ZipOutputStream z=new ZipOutputStream(new FileOutputStream(mf))){
                z.putNextEntry(new ZipEntry("[Content_Types].xml"));
                z.write(("<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
                    +"<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\">"
                    +"<Default Extension=\"model\" ContentType=\"application/vnd.ms-package.3dmanufacturing-3dmodel+xml\"/>"
                    +"</Types>").getBytes(StandardCharsets.UTF_8));z.closeEntry();
                z.putNextEntry(new ZipEntry("3D/3dmodel.model"));
                z.write(("<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
                    +"<model unit=\"millimeter\" xmlns=\"http://schemas.microsoft.com/3dmanufacturing/core/2015/02\">"
                    +"<resources/><build/></model>").getBytes(StandardCharsets.UTF_8));z.closeEntry();
            }
            return out;
        }catch(IOException e){return null;}
    }

    public void openFolder(File dir)
    {
        try {
            dir.mkdirs();
            if (Desktop.isDesktopSupported()) Desktop.getDesktop().open(dir);
        } catch (Exception ignored) {}
    }

    private static File uniqueDirectory(File parent,String base)
    {
        File f=new File(parent,base);
        if(!f.exists())return f;
        for(int i=1;i<10000;i++){f=new File(parent,base+"-"+i);if(!f.exists())return f;}
        return new File(parent,base+"-"+System.currentTimeMillis());
    }

    private static void copyDirectory(Path source, Path target) throws IOException
    {
        Files.walk(source).forEach(p -> {
            try {
                Path rel=source.relativize(p), dst=target.resolve(rel);
                if(Files.isDirectory(p))Files.createDirectories(dst);
                else Files.copy(p,dst,StandardCopyOption.COPY_ATTRIBUTES);
            } catch(IOException e){throw new UncheckedIOException(e);}
        });
    }

    private static boolean sameFile(File a,File b)
    {
        try{return Files.isSameFile(a.toPath(),b.toPath());}
        catch(Exception e){return a.getAbsolutePath().equals(b.getAbsolutePath());}
    }

    private static File canonicalOrAbsolute(File f)
    {
        try{return f.getCanonicalFile();}catch(IOException e){return f.getAbsoluteFile();}
    }

    private static String safeName(String s)
    {
        if(s==null)return"";
        String x=s.trim().replaceAll("[^A-Za-z0-9._-]+","_");
        while(x.startsWith("."))x=x.substring(1);
        return x;
    }

    private static String clean(String s)
    {
        return s==null?"":s.replace('\t',' ').replace('\n',' ').replace('\r',' ').trim();
    }
}
