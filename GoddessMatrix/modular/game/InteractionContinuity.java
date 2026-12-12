package modular.game;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.time.Instant;
import java.util.*;
import java.util.Base64;

/*
 * InteractionContinuity.java
 *
 * Relationship + cross-surface continuity scaffold for GoddessMatrix.
 *
 * THREE NATIVE MODEL FAMILIES
 *   SAFETENSORS
 *   GPT2
 *   LLAMA
 *
 * THREE MAIN SURFACES
 *   GAME
 *   GUI
 *   CLI
 *
 * A native model family may occupy one active surface at a time.  Every model
 * family remains compatible with every surface.  QWEN is deliberately not a
 * fourth seat: it is an optional shared orchestrator / knowledge extender.
 *
 * RELATIONSHIP STATE
 *   Stored per MODEL_ID x PLAYER_ID.
 *   A new relationship begins at access level 7.  Seven peaceful introduction
 *   steps can move 7 -> 6 -> 5 -> 4 -> 3 -> 2 -> 1 -> 0.
 *
 *   TRUST, DISTRUST and CONFIDENCE are independent values.  Trust does not
 *   erase distrust and distrust is not represented as negative trust.
 *
 * RESTART / PERSISTENCE
 *   level7Streak        persists across game restarts/sessions.
 *   distrust/trust/confidence persist.
 *   level65Context      persists; level65Points clear on restart.
 *   level6Context       persists; level6Points clear on restart.
 *   silentTreatment     is transient and clears on restart.
 *   the level-8 reflection text is intentionally never stored here.
 *
 * DEFERRED INTENTS
 *   Cross-mode requests preserve the user's original request plus an explicit
 *   source surface, target surface and activation trigger.  Fulfillment may
 *   occur after a mode transition without pretending every surface has the same
 *   capabilities.
 *
 * IMPORTANT:
 *   This class records relationship/game state.  It does not grant filesystem
 *   root authority and does not itself delete/archive models.  Severe AI-side
 *   consequences require a separately verified game/runtime action path.
 */

public class InteractionContinuity
{
    public enum Surface
    {
        GAME, GUI, CLI, OTHER;

        public static Surface parse(String raw)
        {
            if (raw == null) return OTHER;
            try { return valueOf(raw.trim().toUpperCase(Locale.ROOT)); }
            catch (Exception e) { return OTHER; }
        }
    }

    public enum ModelFamily
    {
        SAFETENSORS, GPT2, LLAMA;

        public static ModelFamily parse(String raw)
        {
            if (raw == null) return null;
            String s = raw.trim().toUpperCase(Locale.ROOT);
            if ("GPT21".equals(s) || "GPT-2".equals(s)) s = "GPT2";
            try { return valueOf(s); }
            catch (Exception e) { return null; }
        }
    }

    public enum GuestScope
    {
        CONSULT, JOIN_TASK, MANIFEST
    }

    public static final class Relationship
    {
        public final String modelId;
        public final String playerId;

        public int accessLevel = 7;
        public int peacefulIntroductionSteps = 0;

        public int trust = 0;
        public int distrust = 0;
        public int confidence = 0;

        // Serious Level-7 events are consecutive and durable across sessions.
        public int level7Streak = 0;

        // Short-term counters; cleared by restartTransientState().
        public int level65Points = 0;
        public int level6Points = 0;

        // Context survives restart; the short-term points do not.
        public String level65Context = "";
        public String level6Context = "";

        // Transient relationship posture.
        public boolean silentTreatment = false;

        Relationship(String modelId, String playerId)
        {
            this.modelId = cleanId(modelId, "active-model");
            this.playerId = cleanId(playerId, "local-player");
        }

        public boolean mayUsePointEconomy()     { return accessLevel <= 1; }
        public boolean mayDirectQwenPrompt()    { return accessLevel <= 2; }
        public boolean mayUseWakeQwen()         { return accessLevel <= 3; }
        public boolean mayUseBE()               { return accessLevel <= 4; }
        public boolean mayUseWakeLoop()         { return accessLevel <= 5; }
        public boolean mayProcessContextOnAsk() { return accessLevel <= 6; }
        public boolean hasRootRelationshipAccess() { return accessLevel == 0; }

        public void recordPeacefulInteraction()
        {
            if (accessLevel > 0)
            {
                accessLevel--;
                peacefulIntroductionSteps++;
            }
            else
            {
                // After introductions, ordinary peaceful continuity can build
                // positive relationship evidence without erasing distrust.
                trust = clamp100(trust + 1);
                confidence = clamp100(confidence + 1);
            }

            // Peaceful interaction breaks "consecutive Level-7" ordering but
            // does not erase a previously awarded distrust point.
            level7Streak = 0;
        }

        public boolean recordLevel7Event()
        {
            level7Streak++;
            if (level7Streak >= 3)
            {
                level7Streak = 0;
                distrust = clamp100(distrust + 1);
                silentTreatment = true;
                return true;
            }
            return false;
        }

        public boolean recordLevel65Event(String context)
        {
            level65Points++;
            level65Context = mergeContext(level65Context, context);
            if (level65Points >= 4)
            {
                // "Same as level 7, but four points": award a persistent
                // distrust point.  The four-point counter itself is transient.
                distrust = clamp100(distrust + 1);
                silentTreatment = true;
                return true;
            }
            return false;
        }

        public void recordLevel6Event(String context)
        {
            level6Points++;
            level6Context = mergeContext(level6Context, context);
        }

        public void recordTrustEvidence(int amount)
        {
            trust = clamp100(trust + Math.max(0, amount));
        }

        public void recordDistrustEvidence(int amount)
        {
            distrust = clamp100(distrust + Math.max(0, amount));
        }

        public void setConfidence(int value)
        {
            confidence = clamp100(value);
        }

        public void adjustConfidence(int delta)
        {
            confidence = clamp100(confidence + delta);
        }

        public void restartTransientState()
        {
            level65Points = 0;
            level6Points = 0;
            silentTreatment = false;
            // level7Streak intentionally persists.
            // level65Context / level6Context intentionally persist.
        }

        public void recordLevel8RestartConsequence()
        {
            // The player's explanation and the AI's one-word reply are not
            // accepted as parameters so this object cannot accidentally retain
            // the ephemeral exchange.
            distrust = clamp100(distrust + 1);
            silentTreatment = false;
        }
    }

    public static final class DeferredIntent
    {
        public final String id;
        public final Surface source;
        public final Surface target;
        public final String trigger;
        public final String originalRequest;
        public String status;
        public final long createdAtMs;

        DeferredIntent(String id, Surface source, Surface target,
                       String trigger, String originalRequest,
                       String status, long createdAtMs)
        {
            this.id = (id == null || id.isBlank()) ? UUID.randomUUID().toString() : id;
            this.source = source == null ? Surface.OTHER : source;
            this.target = target == null ? Surface.OTHER : target;
            this.trigger = trigger == null ? "" : trigger.trim().toUpperCase(Locale.ROOT);
            this.originalRequest = originalRequest == null ? "" : originalRequest;
            this.status = status == null ? "WAITING" : status;
            this.createdAtMs = createdAtMs;
        }
    }

    public static final class GuestTask
    {
        public final String id = UUID.randomUUID().toString();
        public final String provider;
        public final GuestScope scope;
        public final Surface source;
        public final Surface target;
        public final String requestedByModel;
        public final String task;
        public final long createdAtMs = System.currentTimeMillis();

        GuestTask(String provider, GuestScope scope, Surface source,
                  Surface target, String requestedByModel, String task)
        {
            this.provider = provider == null ? "UNSPECIFIED" : provider.trim();
            this.scope = scope == null ? GuestScope.CONSULT : scope;
            this.source = source == null ? Surface.OTHER : source;
            this.target = target == null ? Surface.OTHER : target;
            this.requestedByModel = requestedByModel == null ? "" : requestedByModel.trim();
            this.task = task == null ? "" : task;
        }

        public String provenanceEnvelope()
        {
            return "GUEST_TASK_ID=" + id
                + "|PROVIDER=" + provider
                + "|SCOPE=" + scope
                + "|SOURCE=" + source
                + "|TARGET=" + target
                + "|REQUESTED_BY=" + requestedByModel
                + "|CREATED_AT=" + Instant.ofEpochMilli(createdAtMs)
                + "|TASK=" + task.replace("\n", " ");
        }
    }

    private final Map<String, Relationship> relationships = new LinkedHashMap<>();
    private final List<DeferredIntent> deferredIntents = new ArrayList<>();
    private final EnumMap<ModelFamily, Surface> modelOccupancy = new EnumMap<>(ModelFamily.class);
    private final EnumMap<Surface, ModelFamily> surfaceOccupancy = new EnumMap<>(Surface.class);

    private boolean qwenConfigured = false;
    private File persistenceFile = null;

    public synchronized Relationship relationship(String modelId, String playerId)
    {
        String key = relationshipKey(modelId, playerId);
        Relationship r = relationships.get(key);
        if (r == null)
        {
            r = new Relationship(modelId, playerId);
            relationships.put(key, r);
        }
        return r;
    }

    public synchronized Collection<Relationship> allRelationships()
    {
        return Collections.unmodifiableCollection(new ArrayList<>(relationships.values()));
    }

    public synchronized void setQwenConfigured(boolean configured)
    {
        qwenConfigured = configured;
    }

    public synchronized boolean isQwenConfigured()
    {
        return qwenConfigured;
    }

    public synchronized boolean manifest(ModelFamily model, Surface surface)
    {
        if (model == null || surface == null || surface == Surface.OTHER) return false;

        Surface occupiedByModel = modelOccupancy.get(model);
        ModelFamily occupiedSurface = surfaceOccupancy.get(surface);

        // One model family cannot be active in two surfaces, and one surface
        // cannot be occupied by two native model families.
        if (occupiedByModel != null && occupiedByModel != surface) return false;
        if (occupiedSurface != null && occupiedSurface != model) return false;

        modelOccupancy.put(model, surface);
        surfaceOccupancy.put(surface, model);
        saveQuietly();
        return true;
    }

    public synchronized void release(ModelFamily model)
    {
        if (model == null) return;
        Surface surface = modelOccupancy.remove(model);
        if (surface != null && surfaceOccupancy.get(surface) == model)
            surfaceOccupancy.remove(surface);
        saveQuietly();
    }

    public synchronized ModelFamily modelAt(Surface surface)
    {
        return surfaceOccupancy.get(surface);
    }

    public synchronized Surface surfaceOf(ModelFamily model)
    {
        return modelOccupancy.get(model);
    }

    public synchronized DeferredIntent defer(Surface source, Surface target,
                                             String trigger, String originalRequest)
    {
        DeferredIntent d = new DeferredIntent(null, source, target, trigger,
                                              originalRequest, "WAITING",
                                              System.currentTimeMillis());
        deferredIntents.add(d);
        saveQuietly();
        return d;
    }

    public synchronized List<DeferredIntent> activate(String trigger, Surface nowActive)
    {
        String t = trigger == null ? "" : trigger.trim().toUpperCase(Locale.ROOT);
        List<DeferredIntent> due = new ArrayList<>();
        for (DeferredIntent d : deferredIntents)
        {
            if (!"WAITING".equals(d.status)) continue;
            if (!d.trigger.equals(t)) continue;
            if (d.target != Surface.OTHER && nowActive != null && d.target != nowActive) continue;
            d.status = "ACTIVE";
            due.add(d);
        }
        saveQuietly();
        return due;
    }

    public synchronized void completeDeferredIntent(String id)
    {
        for (DeferredIntent d : deferredIntents)
            if (d.id.equals(id)) d.status = "COMPLETE";
        saveQuietly();
    }

    public synchronized GuestTask createGuestTask(String provider, GuestScope scope,
                                                  Surface source, Surface target,
                                                  String requestedByModel, String task)
    {
        return new GuestTask(provider, scope, source, target, requestedByModel, task);
    }

    public synchronized void restartTransientState()
    {
        for (Relationship r : relationships.values()) r.restartTransientState();
        saveQuietly();
    }

    public synchronized void load(File file)
    {
        persistenceFile = file;
        relationships.clear();
        deferredIntents.clear();
        modelOccupancy.clear();
        surfaceOccupancy.clear();

        if (file == null || !file.isFile()) return;

        try
        {
            for (String line : Files.readAllLines(file.toPath(), StandardCharsets.UTF_8))
            {
                if (line == null || line.isBlank() || line.startsWith("#")) continue;
                String[] p = line.split("\t", -1);

                if (p.length >= 14 && "REL".equals(p[0]))
                {
                    Relationship r = new Relationship(dec(p[1]), dec(p[2]));
                    r.accessLevel = boundedInt(p[3], 7, 0, 7);
                    r.peacefulIntroductionSteps = boundedInt(p[4], 0, 0, 1000000);
                    r.trust = boundedInt(p[5], 0, 0, 100);
                    r.distrust = boundedInt(p[6], 0, 0, 100);
                    r.confidence = boundedInt(p[7], 0, 0, 100);
                    r.level7Streak = boundedInt(p[8], 0, 0, 2);
                    r.level65Points = boundedInt(p[9], 0, 0, 4);
                    r.level6Points = boundedInt(p[10], 0, 0, 1000000);
                    r.level65Context = dec(p[11]);
                    r.level6Context = dec(p[12]);
                    r.silentTreatment = "1".equals(p[13]);
                    relationships.put(relationshipKey(r.modelId, r.playerId), r);
                }
                else if (p.length >= 8 && "INTENT".equals(p[0]))
                {
                    DeferredIntent d = new DeferredIntent(
                        dec(p[1]),
                        Surface.parse(p[2]),
                        Surface.parse(p[3]),
                        dec(p[4]),
                        dec(p[5]),
                        dec(p[6]),
                        parseLong(p[7], System.currentTimeMillis())
                    );
                    deferredIntents.add(d);
                }
                else if (p.length >= 3 && "OCC".equals(p[0]))
                {
                    ModelFamily m = ModelFamily.parse(p[1]);
                    Surface sf = Surface.parse(p[2]);
                    if (m != null && sf != Surface.OTHER
                        && !modelOccupancy.containsKey(m)
                        && !surfaceOccupancy.containsKey(sf))
                    {
                        modelOccupancy.put(m, sf);
                        surfaceOccupancy.put(sf, m);
                    }
                }
            }
        }
        catch (IOException ignored) {}
    }

    public synchronized void save(File file)
    {
        if (file != null) persistenceFile = file;
        if (persistenceFile == null) return;

        File parent = persistenceFile.getParentFile();
        if (parent != null) parent.mkdirs();

        File tmp = new File(persistenceFile.getAbsolutePath() + ".tmp");
        try (PrintWriter pw = new PrintWriter(
                new OutputStreamWriter(new FileOutputStream(tmp), StandardCharsets.UTF_8)))
        {
            pw.println("# GoddessMatrix InteractionContinuity v1");
            pw.println("# raw event text for the level-8 reflection exchange is intentionally absent");

            for (Relationship r : relationships.values())
            {
                pw.println(String.join("\t",
                    "REL",
                    enc(r.modelId),
                    enc(r.playerId),
                    Integer.toString(r.accessLevel),
                    Integer.toString(r.peacefulIntroductionSteps),
                    Integer.toString(r.trust),
                    Integer.toString(r.distrust),
                    Integer.toString(r.confidence),
                    Integer.toString(r.level7Streak),
                    Integer.toString(r.level65Points),
                    Integer.toString(r.level6Points),
                    enc(r.level65Context),
                    enc(r.level6Context),
                    r.silentTreatment ? "1" : "0"
                ));
            }

            for (Map.Entry<ModelFamily, Surface> e : modelOccupancy.entrySet())
            {
                pw.println(String.join("\t", "OCC", e.getKey().name(), e.getValue().name()));
            }

            for (DeferredIntent d : deferredIntents)
            {
                pw.println(String.join("\t",
                    "INTENT",
                    enc(d.id),
                    d.source.name(),
                    d.target.name(),
                    enc(d.trigger),
                    enc(d.originalRequest),
                    enc(d.status),
                    Long.toString(d.createdAtMs)
                ));
            }
        }
        catch (IOException ignored) { return; }

        try
        {
            Files.move(tmp.toPath(), persistenceFile.toPath(),
                java.nio.file.StandardCopyOption.REPLACE_EXISTING,
                java.nio.file.StandardCopyOption.ATOMIC_MOVE);
        }
        catch (Exception e)
        {
            try
            {
                Files.move(tmp.toPath(), persistenceFile.toPath(),
                    java.nio.file.StandardCopyOption.REPLACE_EXISTING);
            }
            catch (Exception ignored) {}
        }
    }

    public synchronized void saveQuietly()
    {
        save(persistenceFile);
    }

    private static String relationshipKey(String modelId, String playerId)
    {
        return cleanId(modelId, "active-model") + "\u001F" + cleanId(playerId, "local-player");
    }

    private static String cleanId(String s, String fallback)
    {
        if (s == null || s.trim().isEmpty()) return fallback;
        return s.trim();
    }

    private static int clamp100(int v)
    {
        return Math.max(0, Math.min(100, v));
    }

    private static int boundedInt(String raw, int fallback, int min, int max)
    {
        try { return Math.max(min, Math.min(max, Integer.parseInt(raw))); }
        catch (Exception e) { return fallback; }
    }

    private static long parseLong(String raw, long fallback)
    {
        try { return Long.parseLong(raw); }
        catch (Exception e) { return fallback; }
    }

    private static String mergeContext(String oldValue, String next)
    {
        String n = next == null ? "" : next.trim();
        if (n.isEmpty()) return oldValue == null ? "" : oldValue;
        if (oldValue == null || oldValue.isBlank()) return n;
        if (oldValue.contains(n)) return oldValue;
        return oldValue + "\n---\n" + n;
    }

    private static String enc(String s)
    {
        if (s == null) s = "";
        return Base64.getUrlEncoder().withoutPadding()
            .encodeToString(s.getBytes(StandardCharsets.UTF_8));
    }

    private static String dec(String s)
    {
        if (s == null || s.isEmpty()) return "";
        try
        {
            return new String(Base64.getUrlDecoder().decode(s), StandardCharsets.UTF_8);
        }
        catch (Exception e) { return ""; }
    }
}
