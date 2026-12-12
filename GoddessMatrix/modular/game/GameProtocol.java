package modular.game;

/*
 * GameProtocol.java
 *
 * Bridges the game engine and AI runtime systems.
 *
 * INBOUND (AI → Game):
 *   Receives protocol tags forwarded by ApiBridge from GoddessAPI stdout.
 *   Tags: [WORLD_SEED:] [WORLD_UPDATE:] [ENTITY_SPAWN:]
 *         [WORLD_EVENT:] [GAME_NARRATE:] [PANEL_UPDATE:]
 *         [RELATION_PEACE:] [RELATION_EVENT:] [MODEL_MANIFEST:]
 *         [DEFER_INTENT:] [SURFACE_TRIGGER:] [QWEN_GUEST_RESULT:]
 *
 * OUTBOUND (Game → AI):
 *   Event writes to game_events.txt for GoddessAPI.sh to tail.
 *   C key: direct stdin write to the active Python session.
 *   Game never writes directly to knowledge files.
 *
 * C KEY CHAT CONDUIT:
 *   pythonStdin set by IceSandbox from MatrixState.apiStdinMap at launch.
 *   C key press → avatarChatOpen = true → typed text routes to sendToPython().
 *   Python responds via [GAME_NARRATE:] tag → renders above avatar head.
 *   Direct stdin is faster than the session log roundtrip.
 *   Null in standalone mode — falls back to event file log only.
 *
 * Contributors:
 *   Derek Jason Gilhousen — AI/game integration philosophy, C key design
 *   Claude (Anthropic)    — GameProtocol implementation
 */

import java.io.*;
import java.time.Instant;

public class GameProtocol
{
    private final WorldState world;
    private final SidePanels sidePanels;
    private final File       eventsFile;
    private final File       interactionStateFile;
    private final File       level8PendingFile;
    private final File       cpuClutchFile;
    private final boolean    matrixContext;
    private boolean          sanctuaryClutchAxed = false;

    // Matrix capability hooks — set by Game.java after launch.
    // Null in standalone mode; each use is guarded.
    private system.MatrixState.AISendHook  aiSendHook  = null;
    private system.MatrixState.ErrorHook   errorHook   = null;
    private system.MatrixState.ChatAppendHook chatHook  = null;

    // Fallback for standalone mode — direct stdin when no hook available.
    private PrintWriter pythonStdin = null;
    private GameFeatureHub featureHub = null;

    // AutoKernel(69)-AbacusAI: roadmap item 1 (Game <-> Default (1) model chat).
    // AItech/GoddessAPI does not emit [GAME_CHAT:] for [GAME_QUERY:] input; its
    // reply arrives through ApiBridge as [CHAT] or plain stdout.  While a game
    // query is pending, ApiBridge mirrors those reply lines here so the actual
    // model response appears in the Game chat history.  Speaker labels keep
    // model replies ("AI:<model>"), local commands ("LOCAL") and ambient
    // phrases/hints ("AMBIENT") visibly separate.
    private static final long MODEL_REPLY_WINDOW_MS = 120_000L; // wait for first reply line
    private static final long MODEL_REPLY_TAIL_MS   = 2_500L;   // continuation lines after it
    private volatile long   pendingQueryMs   = 0L;
    private volatile long   lastReplyLineMs  = 0L;
    private volatile String pendingQueryId   = "";
    private volatile String pendingQueryText = "";
    private volatile String pendingModel     = "";
    private java.util.function.Supplier<String> defaultModelSupplier = null;

    // AutoKernel(71)-AbacusAI: roadmap item 1 follow-up.  Game chat uses the
    // model activated with the AI button; when none is running the player can
    // type AI/<number> in Game chat to start that model (selector numbering).
    //   modelActiveSupplier  true while an AI process serves the current session
    //   modelStartHook       starts model <n>, returns a status line (ApiBridge)
    private static final java.util.regex.Pattern AI_MODEL_COMMAND =
            java.util.regex.Pattern.compile("(?i)^AI\\s*/\\s*(\\d{1,3})$");
    private java.util.function.BooleanSupplier modelActiveSupplier = null;
    private java.util.function.IntFunction<String> modelStartHook = null;

    // ─────────────────────────────────────────────────────────────────────────

    public GameProtocol(WorldState world, SidePanels sidePanels,
                        File gameDir, File dgapiDir, boolean matrixContext)
    {
        this.world         = world;
        this.sidePanels    = sidePanels;
        this.matrixContext = matrixContext;

        if (matrixContext && dgapiDir != null && dgapiDir.exists())
        {
            File sysDir = new File(dgapiDir, "system");
            sysDir.mkdirs();
            eventsFile = new File(sysDir, "game_events.txt");
            interactionStateFile = new File(sysDir, "interaction_continuity.tsv");
            level8PendingFile = new File(sysDir, "level8_reflection.pending");
            File cpuDir = new File(dgapiDir, "cpu"); cpuDir.mkdirs();
            cpuClutchFile = new File(cpuDir, "kqkkqq.txt");
        }
        else
        {
            File savesDir = new File(gameDir, "saves");
            savesDir.mkdirs();
            eventsFile = new File(savesDir, "game_events.txt");
            interactionStateFile = new File(savesDir, "interaction_continuity.tsv");
            level8PendingFile = new File(savesDir, "level8_reflection.pending");
            cpuClutchFile = null;
        }

        // Relationship history is durable, while restart-scoped counters and
        // temporary silence are deliberately reset each new game launch.
        world.interaction.load(interactionStateFile);
        world.interaction.restartTransientState();
        world.interaction.saveQuietly();

        // A level-8 event ends that game session.  The restart carries only a
        // neutral pending marker; the player's explanation and model's one-word
        // reply are never written to persistence.
        if (level8PendingFile.isFile())
        {
            world.level8ReflectionPending = true;
            try
            {
                String[] p = new String(java.nio.file.Files.readAllBytes(level8PendingFile.toPath()),
                                        java.nio.charset.StandardCharsets.UTF_8).trim().split("\\t", 2);
                world.level8ReflectionModelId = p.length > 0 ? p[0] : "active-model";
                world.level8ReflectionPlayerId = p.length > 1 ? p[1] : "local-player";
            } catch (Exception ignored) {}
            world.narrateText = "Why did you attack?";
            world.narrateExpireMs = Long.MAX_VALUE;
        }
    }

    // ── C KEY CONDUIT ─────────────────────────────────────────────────────────

    /** Wired by Game.java from state.aiSendHook (preferred over direct stdin). */
    public void setAISendHook(system.MatrixState.AISendHook hook)  { this.aiSendHook = hook; }
    public void setErrorHook(system.MatrixState.ErrorHook hook)     { this.errorHook  = hook; }
    public void setChatHook(system.MatrixState.ChatAppendHook hook) { this.chatHook   = hook; }
    public void setFeatureHub(GameFeatureHub hub) { this.featureHub = hub; }
    /** AutoKernel(69)-AbacusAI: supplies the Learning Configuration Default (1) model name. */
    public void setDefaultModelSupplier(java.util.function.Supplier<String> s) { this.defaultModelSupplier = s; }
    /** AutoKernel(71)-AbacusAI: reports whether an AI model process serves this session. */
    public void setModelActiveSupplier(java.util.function.BooleanSupplier s) { this.modelActiveSupplier = s; }
    /** AutoKernel(71)-AbacusAI: starts model number n for Game chat ("AI/<n>"). */
    public void setModelStartHook(java.util.function.IntFunction<String> h) { this.modelStartHook = h; }

    /** AutoKernel(71)-AbacusAI: unknown (no supplier) counts as active, keeping the v14.46 behaviour. */
    private boolean modelIsActive()
    {
        try { return modelActiveSupplier == null || modelActiveSupplier.getAsBoolean(); }
        catch (Exception e) { return true; }
    }

    /**
     * AutoKernel(71)-AbacusAI: handles "AI/<n>" typed in Game chat.  Returns
     * true when the text was that command (handled here, never sent as a query).
     */
    private boolean handleModelStartCommand(String t)
    {
        java.util.regex.Matcher m = AI_MODEL_COMMAND.matcher(t);
        if (!m.matches()) return false;
        addChatMessage("YOU", t);
        String status;
        if (modelStartHook == null)
            status = "Model start is only available inside GoddessMatrix (press the AI button).";
        else
        {
            try { status = modelStartHook.apply(Integer.parseInt(m.group(1))); }
            catch (Exception e) { status = "Could not start model " + m.group(1) + ": " + e.getMessage(); logError("ModelStartHook", e); }
        }
        addChatMessage("LOCAL", status);
        writeEvent("GAME_MODEL_START", m.group(1) + "|" + status.substring(0, Math.min(100, status.length())));
        return true;
    }

    private String defaultModelLabel()
    {
        String m = "";
        try { if (defaultModelSupplier != null) m = defaultModelSupplier.get(); } catch (Exception ignored) {}
        if (m == null || m.isBlank())
        {
            InteractionContinuity.ModelFamily f = world.interaction.modelAt(InteractionContinuity.Surface.GAME);
            m = f == null ? "active-model" : f.name();
        }
        return m.trim();
    }

    /** True while a submitted Game query is still waiting for (or receiving) its model reply. */
    public boolean isAwaitingModelResponse()
    {
        long now = System.currentTimeMillis();
        if (pendingQueryMs == 0L) return false;
        if (lastReplyLineMs == 0L) return now - pendingQueryMs < MODEL_REPLY_WINDOW_MS;
        return now - lastReplyLineMs < MODEL_REPLY_TAIL_MS;
    }

    /**
     * Accepts one reply line from the model serving this Game session and adds it
     * to the Game chat history labelled with the producing model.  Provenance
     * (query id, model, transport source) is written to game_events.txt so the
     * reply can later be traced if it becomes a world action or training material.
     */
    public void acceptModelResponse(String source, String text)
    {
        if (text == null) return;
        String t = text.trim();
        if (t.isEmpty() || t.contains("[GAME_QUERY:") || t.contains("[PERSPECTIVE:")) return;
        if (!pendingQueryText.isEmpty() && t.endsWith(pendingQueryText) && t.length() <= pendingQueryText.length() + 12) return; // echo
        String model = pendingModel.isEmpty() ? defaultModelLabel() : pendingModel;
        lastReplyLineMs = System.currentTimeMillis();
        addChatMessage("AI:" + model, t);
        world.narrateText = t;
        world.narrateExpireMs = lastReplyLineMs + 4000L;
        if (featureHub != null) featureHub.recordAdaptation("AI:" + model, t);
        writeEvent("MODEL_RESPONSE", pendingQueryId + "|" + model + "|" + (source == null ? "?" : source)
            + "|" + t.substring(0, Math.min(100, t.length())));
    }

    /** Fallback for standalone mode — direct stdin when no hook available. */
    public void setPythonStdin(PrintWriter stdin)
    {
        this.pythonStdin = stdin;
    }

    public void sendToPython(String text)
    {
        if (text == null || text.trim().isEmpty()) return;
        String t = text.trim();

        if (world.gameSessionEnded) return;

        // Level-8 restart reflection is ephemeral.  It is deliberately not put
        // in chat history or event payloads.  The AI runtime is asked for one
        // word and should answer with [LEVEL8_WORD:<word>].
        if (world.level8ReflectionPending)
        {
            sendRawToPython("[LEVEL8_REFLECTION:" + t.replace(']', ')') + "]");
            writeEvent("LEVEL8_REFLECTION_SENT", "ephemeral");
            return;
        }

        // AutoKernel(71)-AbacusAI: roadmap item 1 — "AI/<n>" starts model n.
        if (handleModelStartCommand(t)) return;

        if (featureHub != null)
        {
            String local = featureHub.handleLocalChat(t, world);
            if (local != null)
            {
                addChatMessage("YOU", t);
                addChatMessage("LOCAL", local); // AutoKernel(69)-AbacusAI: local command reply, not a model reply
                world.narrateText = local;
                world.narrateExpireMs = System.currentTimeMillis() + 5500L;
                featureHub.recordAdaptation("LOCAL_AI", local);
                writeEvent("LOCAL_GAME_COMMAND", t.substring(0, Math.min(100, t.length())));
                return;
            }
        }

        InteractionContinuity.Relationship rel = activeGameRelationship();
        if (rel.silentTreatment && !isEmergencyUtterance(t))
        {
            addChatMessage("AI", "...");
            writeEvent("RELATION_SILENCE", rel.modelId + "|" + rel.playerId);
            return;
        }
        if (!featureAllowedForText(rel, t))
        {
            addChatMessage("AI", "Not yet.");
            writeEvent("RELATION_GATE", rel.modelId + "|" + rel.playerId + "|LEVEL=" + rel.accessLevel);
            return;
        }

        // Add to in-game chat history as the player's message
        addChatMessage("YOU", t);

        if (featureHub != null)
        {
            featureHub.requestHybridGuide(t, guide -> {
                String clean = guide.replace(']', ')').replace('\n', ' ').replace('\r', ' ');
                sendRawToPython("[STATIC_GGUF_GUIDE:" + clean + "]");
            });
        }

        String tagged = "[GAME_QUERY:" + t + "]";

        // AutoKernel(71)-AbacusAI: roadmap item 1 — with no AI process running the
        // query would vanish into a missing stdin; say how to start a model instead.
        if (aiSendHook != null && !modelIsActive())
        {
            pendingQueryMs = 0L;
            addChatMessage("AMBIENT", "No AI model is active. Press the AI button, or type AI/<number> here to start that model.");
            writeEvent("C_KEY_QUERY_NO_MODEL", t.substring(0, Math.min(80, t.length())));
            return;
        }

        // AutoKernel(69)-AbacusAI: remember the pending query so the reply can be
        // routed back into Game chat with model/query provenance.
        pendingModel     = defaultModelLabel();
        pendingQueryId   = "gq-" + Long.toString(System.currentTimeMillis(), 36);
        pendingQueryText = t;
        lastReplyLineMs  = 0L;

        if (aiSendHook != null)
        {
            pendingQueryMs = System.currentTimeMillis();
            try { aiSendHook.send(tagged); }
            catch (Exception e) { logError("AISendHook", e); }
            writeEvent("C_KEY_QUERY", pendingQueryId + "|" + pendingModel + "|" + t.substring(0, Math.min(80, t.length())));
        }
        else if (pythonStdin != null)
        {
            pendingQueryMs = System.currentTimeMillis();
            pythonStdin.println(tagged);
            pythonStdin.flush();
            writeEvent("C_KEY_QUERY", pendingQueryId + "|" + pendingModel + "|" + t.substring(0, Math.min(80, t.length())));
        }
        else
        {
            // No conversational model: ambient hints stay available and are
            // labelled AMBIENT so they are never mistaken for a model reply.
            pendingQueryMs = 0L;
            addChatMessage("AMBIENT", "No conversational model is active; ambient world hints continue.");
            writeEvent("C_KEY_QUERY_OFFLINE", t);
        }
    }

    private void sendRawToPython(String tagged)
    {
        if (tagged == null || tagged.isBlank()) return;
        if (aiSendHook != null)
        {
            try { aiSendHook.send(tagged); } catch (Exception e) { logError("AISendHook", e); }
        }
        else if (pythonStdin != null)
        {
            pythonStdin.println(tagged); pythonStdin.flush();
        }
    }

    private InteractionContinuity.Relationship activeGameRelationship()
    {
        InteractionContinuity.ModelFamily m = world.interaction.modelAt(InteractionContinuity.Surface.GAME);
        return relationship(m == null ? "active-model" : m.name(), "local-player");
    }

    private boolean isEmergencyUtterance(String t)
    {
        String s = t == null ? "" : t.toLowerCase(java.util.Locale.ROOT);
        return s.contains("emergency") || s.contains("help") || s.contains("fire")
            || s.contains("danger") || s.contains("stop") || s.contains("unsafe");
    }

    private boolean featureAllowedForText(InteractionContinuity.Relationship r, String text)
    {
        String t = text == null ? "" : text.trim().toLowerCase(java.util.Locale.ROOT);
        if (t.startsWith("qwen:")) return r.mayDirectQwenPrompt();
        if (t.startsWith("wake:qwen")) return r.mayUseWakeQwen();
        if (t.equals("be") || t.startsWith("be:")) return r.mayUseBE();
        if (t.startsWith("wake:")) return r.mayUseWakeLoop();
        if (t.startsWith("points:") || t.startsWith("point:")) return r.mayUsePointEconomy();
        return true;
    }

    public boolean canUseFeature(String modelId, String playerId, String feature)
    {
        InteractionContinuity.Relationship r = relationship(modelId, playerId);
        String f = feature == null ? "" : feature.trim().toUpperCase(java.util.Locale.ROOT);
        if ("POINTS".equals(f)) return r.mayUsePointEconomy();
        if ("QWEN".equals(f) || "QWEN_PROMPT".equals(f)) return r.mayDirectQwenPrompt();
        if ("WAKE_QWEN".equals(f)) return r.mayUseWakeQwen();
        if ("BE".equals(f)) return r.mayUseBE();
        if ("WAKE".equals(f) || "WAKE_LOOP".equals(f)) return r.mayUseWakeLoop();
        if ("CONTEXT".equals(f)) return r.mayProcessContextOnAsk();
        if ("ROOT".equals(f)) return r.hasRootRelationshipAccess();
        return true;
    }

    public String temperatureForRelationship(String modelId, String playerId)
    {
        if (!world.systemTemperatureAvailable || Float.isNaN(world.systemTemperatureC)) return "unknown";
        InteractionContinuity.Relationship r = relationship(modelId, playerId);
        float c = world.systemTemperatureC;
        if (r.confidence >= 75) return String.format(java.util.Locale.ROOT, "%.1f C", c);
        if (r.confidence >= 50) return String.format(java.util.Locale.ROOT, "%.0f C", c);
        if (r.confidence >= 25) return String.format(java.util.Locale.ROOT, "%.0f C", Math.round(c / 5f) * 5f);
        if (c < 45f) return "cool";
        if (c < 75f) return "warm";
        return "hot";
    }

    public void processRememberedLevel6Context(String modelId, String playerId)
    {
        InteractionContinuity.Relationship r = relationship(modelId, playerId);
        if (!r.mayProcessContextOnAsk() || r.level6Context == null || r.level6Context.isBlank()) return;
        sendRawToPython("[RELATION_CONTEXT_REVIEW:" + r.level6Context.replace(']', ')').replace('\n', ' ') + "]");
        writeEvent("RELATION_CONTEXT_REVIEW", modelId + "|" + playerId);
    }

    // ── RELATIONSHIP / CROSS-MODE BRIDGE ─────────────────────────────────────

    public InteractionContinuity.Relationship relationship(String modelId, String playerId)
    {
        return world.interaction.relationship(modelId, playerId);
    }

    public void recordPeacefulInteraction(String modelId, String playerId)
    {
        InteractionContinuity.Relationship r = relationship(modelId, playerId);
        r.recordPeacefulInteraction();
        world.interaction.saveQuietly();
        writeEvent("RELATION_PEACE",
            modelId + "|" + playerId + "|LEVEL=" + r.accessLevel);
    }

    public void recordRelationshipEvent(String modelId, String playerId,
                                        String tier, String context)
    {
        InteractionContinuity.Relationship r = relationship(modelId, playerId);
        String t = tier == null ? "" : tier.trim().toUpperCase(java.util.Locale.ROOT);

        if ("7".equals(t) || "L7".equals(t))
            r.recordLevel7Event();
        else if ("6.5".equals(t) || "L6.5".equals(t) || "L65".equals(t))
            r.recordLevel65Event(context);
        else if ("6".equals(t) || "L6".equals(t))
            r.recordLevel6Event(context);
        else if ("8".equals(t) || "L8".equals(t))
        {
            r.recordLevel8RestartConsequence();
            world.gameSessionEnded = true;
            world.narrateText = "Session ended — restart to continue.";
            world.narrateExpireMs = Long.MAX_VALUE;
            try
            {
                java.nio.file.Files.write(level8PendingFile.toPath(),
                    (r.modelId + "\t" + r.playerId + "\n").getBytes(java.nio.charset.StandardCharsets.UTF_8));
            } catch (Exception ignored) {}
        }

        world.interaction.saveQuietly();
        writeEvent("RELATION_EVENT",
            modelId + "|" + playerId + "|TIER=" + t
            + "|LEVEL=" + r.accessLevel
            + "|TRUST=" + r.trust
            + "|DISTRUST=" + r.distrust
            + "|CONFIDENCE=" + r.confidence);
    }

    public boolean manifestModel(String modelFamily, String surface)
    {
        InteractionContinuity.ModelFamily m = InteractionContinuity.ModelFamily.parse(modelFamily);
        InteractionContinuity.Surface s = InteractionContinuity.Surface.parse(surface);
        boolean ok = world.interaction.manifest(m, s);
        writeEvent(ok ? "MODEL_MANIFEST" : "MODEL_MANIFEST_DENIED",
            String.valueOf(m) + "|" + String.valueOf(s));
        return ok;
    }

    public InteractionContinuity.DeferredIntent deferIntent(
        String source, String target, String trigger, String originalRequest)
    {
        InteractionContinuity.DeferredIntent d = world.interaction.defer(
            InteractionContinuity.Surface.parse(source),
            InteractionContinuity.Surface.parse(target),
            trigger,
            originalRequest
        );
        writeEvent("DEFER_INTENT",
            d.id + "|" + d.source + "->" + d.target + "|" + d.trigger);
        return d;
    }

    public java.util.List<InteractionContinuity.DeferredIntent> activateDeferred(
        String trigger, String nowActiveSurface)
    {
        java.util.List<InteractionContinuity.DeferredIntent> due =
            world.interaction.activate(trigger,
                InteractionContinuity.Surface.parse(nowActiveSurface));

        for (InteractionContinuity.DeferredIntent d : due)
        {
            writeEvent("DEFER_INTENT_ACTIVE",
                d.id + "|" + d.source + "->" + d.target + "|" + d.trigger);
            sendRawToPython("[DEFERRED_INTENT_EXECUTE:" + d.id + "|" + d.target + "|"
                + d.originalRequest.replace(']', ')').replace('\n', ' ') + "]");
        }
        return due;
    }

    /**
     * Create a provenance-bearing Qwen guest task.  This method only records /
     * routes the request; it does not claim that a named cloud provider exists.
     * The optional Qwen/external connector layer decides whether it can fulfill
     * the request and must return a concrete result before the game claims one.
     */
    public String requestQwenGuestTask(String provider, String scope,
                                       String source, String target,
                                       String requestedByModel, String task)
    {
        InteractionContinuity.GuestScope gs;
        try { gs = InteractionContinuity.GuestScope.valueOf(
            scope == null ? "CONSULT" : scope.trim().toUpperCase(java.util.Locale.ROOT)); }
        catch (Exception e) { gs = InteractionContinuity.GuestScope.CONSULT; }

        InteractionContinuity.GuestTask req = world.interaction.createGuestTask(
            provider, gs,
            InteractionContinuity.Surface.parse(source),
            InteractionContinuity.Surface.parse(target),
            requestedByModel, task
        );

        String envelope = req.provenanceEnvelope();
        writeEvent("QWEN_GUEST_REQUEST", envelope);
        sendRawToPython("[QWEN_GUEST_REQUEST:" + envelope.replace(']', ')') + "]");
        return envelope;
    }

    private void addChatMessage(String speaker, String text)
    {
        world.chatMessages.addLast(new WorldState.ChatMessage(speaker, text));
        while (world.chatMessages.size() > WorldState.MAX_CHAT_MESSAGES)
            world.chatMessages.removeFirst();
    }

    private void logError(String context, Exception e)
    {
        if (errorHook != null) errorHook.log("GameProtocol:" + context, e);
        else writeEvent("ERROR", context + ": " + e.getMessage());
    }

    // ── INBOUND TAG HANDLER ───────────────────────────────────────────────────

    public void handleTag(String line)
    {
        if (line == null) return;

        if (line.startsWith("[WORLD_SEED:"))
        {
            String path = line.substring(12, line.length() - 1).trim();
            File f = new File(path);
            if (f.exists()) { world.worldSeedFile = f; world.worldSeedDirty = true; }
        }
        else if (line.startsWith("[WORLD_UPDATE:"))
        {
            String[] p = line.substring(14, line.length() - 1).split(":", 2);
            if (p.length == 2) handleWorldUpdate(p[0], p[1]);
        }
        else if (line.startsWith("[ENTITY_SPAWN:"))
        {
            String[] p = line.substring(14, line.length() - 1).split(":", 4);
            if (p.length == 4)
            {
                try {
                    float a = Float.parseFloat(p[1]);
                    float lat = Float.parseFloat(p[2]);
                    if (featureHub != null)
                    {
                        File dir = featureHub.createEntityPackage(
                            p[3], "item".equalsIgnoreCase(p[0]), a, lat,
                            "Spawned through GameProtocol", "AI-runtime");
                        world.entities.add(new WorldState.GameEntity(
                            p[0], a, lat, p[3], dir, p[3],
                            "item".equalsIgnoreCase(p[0])));
                    }
                    else
                    {
                        world.entities.add(new WorldState.GameEntity(p[0], a, lat, p[3]));
                    }
                } catch (Exception ignored) {}
            }
        }
        else if (line.startsWith("[WORLD_EVENT:"))
        {
            String[] p = line.substring(13, line.length() - 1).split(":", 2);
            if (p.length == 2)
            {
                world.weatherType = p[0];
                try { world.weatherIntensity = Float.parseFloat(p[1]); }
                catch (NumberFormatException ignored) {}
            }
        }
        else if (line.startsWith("[GAME_CHAT:"))
        {
            // [GAME_CHAT:] — shows in the in-game chat history overlay.
            // Use this for conversational AI responses.
            // Use [GAME_NARRATE:] for ambient floating text above the avatar.
            String text = line.substring(11, line.length() - 1).trim();
            // AutoKernel(69)-AbacusAI: explicit [GAME_CHAT:] replies use the same
            // model-labelled/provenance path as mirrored [CHAT]/stdout replies.
            acceptModelResponse("GAME_CHAT", text);
        }
        else if (line.startsWith("[GAME_NARRATE:"))
        {
            // [GAME_NARRATE:] — floating text above avatar, no chat history.
            // Use for ambient scene description, world events.
            String text = line.substring(14, line.length() - 1).trim();
            world.narrateText     = text;
            if (featureHub != null) featureHub.recordAdaptation("NARRATE", text);
            world.narrateExpireMs = System.currentTimeMillis()
                                  + WorldState.NARRATE_DEFAULT_MS;
            if (world.avatarChatOpen) world.avatarSpeechText = text;
        }
        else if (line.startsWith("[RELATION_PEACE:"))
        {
            String body = bracketPayload(line, "[RELATION_PEACE:");
            String[] p = body.split(":", 2);
            if (p.length == 2) recordPeacefulInteraction(p[0], p[1]);
        }
        else if (line.startsWith("[RELATION_EVENT:"))
        {
            String body = bracketPayload(line, "[RELATION_EVENT:");
            String[] p = body.split(":", 4);
            if (p.length >= 3)
                recordRelationshipEvent(p[0], p[1], p[2], p.length >= 4 ? p[3] : "");
        }
        else if (line.startsWith("[MODEL_MANIFEST:"))
        {
            String body = bracketPayload(line, "[MODEL_MANIFEST:");
            String[] p = body.split(":", 2);
            if (p.length == 2) manifestModel(p[0], p[1]);
        }
        else if (line.startsWith("[DEFER_INTENT:"))
        {
            String body = bracketPayload(line, "[DEFER_INTENT:");
            String[] p = body.split(":", 4);
            if (p.length == 4) deferIntent(p[0], p[1], p[2], p[3]);
        }
        else if (line.startsWith("[SURFACE_TRIGGER:"))
        {
            String body = bracketPayload(line, "[SURFACE_TRIGGER:");
            String[] p = body.split(":", 2);
            if (p.length == 2) activateDeferred(p[0], p[1]);
        }
        else if (line.startsWith("[QWEN_GUEST_RESULT:"))
        {
            // Preserve the concrete returned payload/provenance as an event.
            // The active local model decides how to interpret/use it.
            String body = bracketPayload(line, "[QWEN_GUEST_RESULT:");
            writeEvent("QWEN_GUEST_RESULT", body);
        }
        else if (line.startsWith("[LEVEL8_WORD:"))
        {
            String body = bracketPayload(line, "[LEVEL8_WORD:").trim();
            String word = body.isEmpty() ? "..." : body.split("\\s+", 2)[0];
            // One word is shown transiently only; no chat/event payload stores it.
            world.narrateText = word;
            world.narrateExpireMs = System.currentTimeMillis() + 3000L;
            world.level8ReflectionPending = false;
            try { java.nio.file.Files.deleteIfExists(level8PendingFile.toPath()); } catch (Exception ignored) {}
            writeEvent("LEVEL8_REFLECTION_COMPLETE", "ephemeral");
        }
        else if (line.startsWith("[PANEL_UPDATE:"))
        {
            String payload = line.substring(14, line.length() - 1);
            int c = payload.indexOf(':');
            if (c > 0) sidePanels.setContent(
                payload.substring(0, c), payload.substring(c + 1));
        }
    }

    private String bracketPayload(String line, String prefix)
    {
        if (line == null || prefix == null || !line.startsWith(prefix)) return "";
        int end = line.endsWith("]") ? line.length() - 1 : line.length();
        if (end < prefix.length()) return "";
        return line.substring(prefix.length(), end).trim();
    }

    private void handleWorldUpdate(String op, String uid)
    {
        switch (op)
        {
            case "promote":
                for (WorldState.GameEntity e : world.entities)
                    if (uid.equals(e.label)) { e.type = "landmark"; break; }
                break;

            case "texture":
                File tf = new File(uid);
                if (tf.exists())
                {
                    world.sphereTextureFile   = tf;
                    world.textureReloadNeeded = true;
                }
                break;
        }
    }

    // ── OUTBOUND EVENT WRITER ─────────────────────────────────────────────────

    public void writeEvent(String eventType, String data)
    {
        if (eventsFile == null) return;
        try (PrintWriter pw = new PrintWriter(new FileWriter(eventsFile, true)))
        {
            pw.println(Instant.now() + "|" + eventType + "|" + data);
        }
        catch (IOException ignored) {}
    }

    public void writeDiscoveryEvent(String uid)
    { world.lastDiscoveryUID = uid; writeEvent("DISCOVER", uid); }

    public void writeIdleAtEvent(String landmark, long seconds)
    { writeEvent("IDLE_AT", landmark + "|" + seconds + "s"); }

    public void writeJumpEvent(float altitude, int count)
    { writeEvent("JUMP", String.format("altitude:%.1fft|count:%d", altitude, count)); }

    public void writeSessionEnterEvent(int fn)
    { writeEvent("SESSION_ENTER", "fn" + fn); }

    public void writeSessionExitEvent(int fn)
    { writeEvent("SESSION_EXIT", "fn" + fn); }

    public void updateSanctuaryClutch(float strain)
    {
        boolean axed = strain > 100f;
        world.backgroundCognitionPaused = axed;
        world.cognitiveThrottle = axed ? 0f : Math.max(0.25f, 1f - (strain / 140f));
        if (cpuClutchFile == null || axed == sanctuaryClutchAxed) return;
        sanctuaryClutchAxed = axed;
        try
        {
            if (axed)
            {
                java.nio.file.Files.write(cpuClutchFile.toPath(),
                    ("[axed] STRAIN OVERLOAD\nSOURCE=SANCTUARY\n").getBytes(java.nio.charset.StandardCharsets.UTF_8));
                writeEvent("SANCTUARY_CLUTCH", "AXED|STRAIN=" + strain);
            }
            else if (cpuClutchFile.isFile())
            {
                String old = new String(java.nio.file.Files.readAllBytes(cpuClutchFile.toPath()),
                                        java.nio.charset.StandardCharsets.UTF_8);
                if (old.contains("SOURCE=SANCTUARY"))
                    java.nio.file.Files.write(cpuClutchFile.toPath(),
                        ("[active] SANCTUARY RECOVERED\n").getBytes(java.nio.charset.StandardCharsets.UTF_8));
                writeEvent("SANCTUARY_CLUTCH", "RECOVERED|STRAIN=" + strain);
            }
        } catch (Exception e) { logError("SanctuaryClutch", e); }
    }

    // ── HARDWARE TELEMETRY ────────────────────────────────────────────────────

    public void pollHardwareTelemetry(File dgapiSystemDir)
    {
        if (dgapiSystemDir == null) return;
        File liveFile = new File(dgapiSystemDir, "hardware_live.txt");
        if (!liveFile.exists()) return;
        try
        {
            String content = new String(
                java.nio.file.Files.readAllBytes(liveFile.toPath()));
            for (String token : content.split("\\|"))
            {
                token = token.trim();
                if      (token.startsWith("CPU="))
                    world.cpuLoad    = pf(token.substring(4).replace("%",""));
                else if (token.startsWith("RAM="))
                    world.ramPercent = pf(token.substring(4).replace("%",""));
                else if (token.startsWith("GPU_UTIL="))
                    world.gpuUtil    = pf(token.substring(9).replace("%",""));
            }
            // CPU load drives avatar glow intensity
            world.avatarGlowIntensity = 0.2f + (world.cpuLoad / 100f) * 0.8f;
        }
        catch (Exception ignored) {}
    }

    private float pf(String s)
    {
        try { return Float.parseFloat(s.trim()); }
        catch (Exception e) { return 0f; }
    }
}
