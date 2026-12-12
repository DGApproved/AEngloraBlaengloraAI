/*##########################################################################################
 *# Liscense for GoddessMatrix & generated source files: GPLv3... good for Game logic, etc.#
 *#   Copyright (C) <2026>  <DGApproval>                                                   #
 *#                                                                                        #
 *#   This program is free software: you can redistribute it and/or modify                 #
 *#   it under the terms of the GNU General Public License as published by                 #
 *#   the Free Software Foundation, either version 3 of the License, or                    #
 *#   (at your option) any later version.                                                  #
 *#                                                                                        #
 *#   This program is distributed in the hope that it will be useful,                      #
 *#   but WITHOUT ANY WARRANTY; without even the implied warranty of                       #
 *#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the                        #
 *#   GNU General Public License for more details.                                         #
 *#                                                                                        #
 *#   You should have received a copy of the GNU General Public License                    #
 *#   along with this program.  If not, see <https://www.gnu.org/licenses/>.               #
 *##########################################################################################
 *# FUTURE LICENSING NOTICE:
 *# This file is currently distributed under the GNU General Public License v3.0 
 *# to protect its structural integrity during active development. 
 *# The copyright holder intends to allow subfiles to transition to the Apache 2.0 
 *# license once the implementation matures. If you require an Apache 2.0 exception 
 *# for immediate proprietary integration, please submit a request to the author.
 */

/*
 * Goddess Input Matrix [Modular Build] v14.45
 *
 * V14.45
 * - Game feature hub: local identity/settings, explicit external lookup, provenance
 *   watermark, hybrid static-GGUF guide + mutable adaptation snapshots.
 * - Standalone debug/feedback app with recent-scene ring buffer.
 * - Direct user-started P2P controls, allow/block counters, one/two-way doorway state.
 * - Filesystem-visible 2x PNG + 1x TXT entity packages, undo/redo, conflict picker,
 *   section_0 saved parking, plugin/experimental world folders, fabrication exports.
 * - Host telemetry is opt-in for Game; AutoKernel source is guarded from Game writes.
 *
 * V14.44
 * - Shared runtime-state bridge: MENU/TRAINING/CHAT + behavior/activity.
 * - EXEC/SCRPT transient left-edge tabs, rotated 90° CCW; labels read bottom-to-top.
 * - Shared chat-bar routing for Terminal/EXEC/SCRPT with failure-isolated Terminal.
 * - Terminal remains an included generated module but is no longer a core compile dependency.
 *
 * Root entry point / motherboard conductor.
 *
 * SYSTEM IDENTITY:
 * A Java-based local orchestration shell for:
 * - multi-session execution (FN1–FN12)
 * - AI runtime bridging (local + external)
 * - script + terminal control
 * - visual manifest rendering
 * - modular feature expansion
 *
 * ARCHITECTURE LAYOUT:
 * ├── GoddessMatrix.java        (Root Conductor)
 * ├── system/                  (Required runtime core)
 * │   ├── MatrixState.java
 * │   ├── SessionProcess.java
 * │   ├── UIWindow.java
 * │   ├── Keyboard.java
 * │   ├── ChatHistory.java
 * │   ├── LearningConfiguration.java   (AutoKernel(69)-AbacusAI: ChatHistory learning gear)
 * │   └── ImageViewer.java
 * ├── assets/                  (Required support layer)
 * │   ├── MatrixConfig.java
 * │   ├── CalculatorEngine.java
 * │   ├── TerminalRunner.java
 * │   └── ApiBridge.java
 * └── modular/                 (Optional expansion layer)
 *     ├── Update.java
 *     ├── LLMs.java
 *     ├── Terminal.java
 *     ├── Game.java
 *     └── App.java
 *
 * CORE RESPONSIBILITIES:
 * - Boot entry (main)
 * - OS detection + shell mapping
 * - Root + sandbox directory initialization
 * - FN1–FN12 tenant architecture construction
 * - Creation + wiring of system modules
 * - Launch of UIWindow
 *
 * SYSTEM MODES:
 * - CHAT   (default)
 * - EXEC   (sandbox terminal)
 * - AI     (ApiBridge runtime)
 * - SCRIPT (host execution)
 * - CLOUD  (external LLM routing via modular layer)
 *
 * DESIGN PRINCIPLES:
 * - system/ = required, must always compile
 * - assets/ = required helpers, strongly typed
 * - modular/ = optional, failure-isolated expansion cards
 * - MatrixState = central memory bus (no circular deps)
 * - UI never requires root privileges
 *
 * NOTE:
 * Modular classes are loaded via reflection.
 * Missing modules must NEVER break core boot.
 *
 * See CONTRIBUTORS.md for full contribution history.
 */

/*
 * =====================================================================================
 * GODDESSMATRIX CHANGELOG / CURRENT FEATURE INDEX
 * =====================================================================================
 *
 * PURPOSE
 * -------
 * GoddessMatrix.java is the head of the GoddessMatrix system.  This index therefore
 * documents the GoddessMatrix revision as a whole, not only changes made directly in
 * this one Java file.  Entries may describe coordinated changes in:
 *
 *   GoddessMatrix.java                  root conductor / system head
 *   system/                             required runtime core
 *     MatrixState.java                  shared state / central memory bus
 *     SessionProcess.java               per-session process state
 *     UIWindow.java                     primary Swing window / HUD / controls
 *     Keyboard.java                     keyboard, mode and input routing
 *     ChatHistory.java                  conversation / process history
 *     ImageViewer.java                  image/video/manifest presentation
 *   assets/                             required helper layer
 *     MatrixConfig.java                 configuration
 *     CalculatorEngine.java             calculator support
 *     TerminalRunner.java               host/sandbox command execution
 *     ApiBridge.java                    AItech / API process bridge
 *   modular/                            optional failure-isolated expansion layer
 *     Update.java                       staged update capability
 *     LLMs.java                         optional LLM routing
 *     Terminal.java                     optional terminal expansion
 *     Game.java                         optional Game capability
 *     App.java                          optional application expansion
 *   fn/                                 FN1-FN12 session/runtime territories
 *   scrpt/                              operating-system script resources
 *   assets/, configuration and related support files when a revision changes them
 *
 * This is the same basic documentation role that AItech.sh's
 * "CHANGELOG / CURRENT FEATURE INDEX" serves for AItech and its generated/runtime
 * subcomponents: a chronological revision history AND a current architectural table
 * of contents.  A feature implemented in a child component belongs here when it
 * materially changes the behavior or capabilities of the GoddessMatrix system.
 *
 * REVISION / DEVELOPMENT ORIGIN
 * -----------------------------
 * New documented revisions should use:
 *
 *   vX.Y.Z-devname  Feature summary...
 *
 * The -(devname) suffix records the development origin of THAT revision or merged
 * implementation work.  It does not assign ownership of GoddessMatrix itself.
 * Existing contributor/provenance blocks remain separate and are not replaced by
 * this chronological index.
 *
 * Do not invent a development origin for old work.  If a historical revision is
 * known to exist but its feature list or contributor provenance has not yet been
 * supplied, preserve it as an explicit undocumented placeholder until the original
 * changelog, source snapshot, or other project record is available.
 *
 * Example:
 *
 *   #[v14.2, v14.3]: undocumented for now...
 *
 * UNKNOWN IS NOT NO
 * -----------------
 * Missing documentation does not mean a feature or revision did not exist.  The
 * launched source, preserved project snapshots, contributor logs and user-supplied
 * historical changelogs are authoritative evidence.  When they disagree, record the
 * mismatch rather than silently rewriting history.
 *
 * SOURCE / COMPONENT PROVENANCE
 * -----------------------------
 * A changelog entry should name the affected component when that improves navigation:
 *
 *   [HEAD]       GoddessMatrix.java
 *   [SYSTEM]     system/*
 *   [ASSET]      assets/*
 *   [MODULAR]    modular/*
 *   [SESSION]    fn/* or per-session runtime behavior
 *   [BRIDGE]     AItech / AutoKernel / external-process integration
 *   [UI]         visible Swing behavior / ViewFinder / manifests / controls
 *   [GAME]       Game capability
 *   [UPDATE]     staged GoddessMatrix update behavior
 *
 * Multiple tags may appear in one revision.  Tags are descriptive navigation aids,
 * not separate version numbers.
 *
 * CURRENT-SOURCE RULE
 * -------------------
 * This index describes the current GoddessMatrix system while preserving useful
 * development history.  Contributor changelogs and reviews are provenance-bearing
 * inputs, but claims about the CURRENT revision should be checked against the actual
 * launched source before being promoted into the feature index.
 *
 * The distinction is:
 *
 *   literal source observation
 *       != historical/contributor statement
 *       != interpretation
 *       != authority to rewrite project history.
 *
 * Historical entries may be clarified, grouped, or expanded when better records are
 * supplied, but should not be silently deleted merely because a newer implementation
 * supersedes them.
 *
 * =====================================================================================
 * CHANGELOG / CURRENT FEATURE INDEX
 * =====================================================================================
 *
 * v14.48-AbacusAI  [GAME][BRIDGE][SYSTEM][UI]
 *   Source: Darek's answers to the AutoKernel(70) questions. Game chat now uses the
 *   model the user activated with the AI button: ApiBridge reads the AItech selector
 *   lines ("[Model] Selected: ...", "Starting named BLANK model", "BLANK model slate")
 *   into MatrixState.activeModelMap and the Game reply label uses that name (fallback:
 *   the Learning Configuration default). With no model running, typing "AI/<n>" in Game
 *   chat starts the AItech process and answers its model menu with <n>
 *   (MatrixState.pendingModelSelection); a running process still at its menu gets <n>
 *   directly. Free text with no active model gets an AMBIENT hint. LearningConfiguration
 *   gained six training settings: self.knowledge, root.tolerance (now in the gear),
 *   weight.scale, mode.nested, book.depth and book.max_depth, with descriptions and
 *   summary text; because they join the fingerprint, models trained before this revision
 *   show as trained under an older configuration until retrained. javac of all
 *   GoddessMatrix sources passed; not runtime-tested.
 *
 * v14.47-AbacusAI  [SYSTEM][DOCS]
 *   No behaviour change in GoddessMatrix. LearningConfiguration's header now notes that
 *   the AItech Llama trainer (AItech v0.1.75-AbacusAI) reads
 *   learning/learning_configuration.properties and writes model.<folder>.hash/.trained
 *   for the models it trains, so "Changes detected" reflects real retraining for those
 *   models. Optional key root.tolerance (not yet shown in the gear) sets ROOT
 *   validation tolerance; default 0.10.
 *
 * v14.46-AbacusAI  [GAME][BRIDGE][SYSTEM][UI]
 *   Roadmap item 1 (Game <-> default-model chat): GameProtocol now records each
 *   [GAME_QUERY:] as a pending query (id + Default (1) model). ApiBridge mirrors the
 *   reply that AItech actually returns ([CHAT] or plain stdout) into the Game chat
 *   history while that query is pending, labelled "AI:<model>"; [GAME_CHAT:] uses the
 *   same path. Local command replies are labelled LOCAL and ambient hints AMBIENT, so
 *   they stay distinct from model replies; with no conversational model an AMBIENT
 *   hint is shown and narration continues. Query/response provenance (query id,
 *   model, transport) is written to game_events.txt. Fixed duplicate [GAME_*]
 *   dispatch (aiResponseHook and gameProtocol both called handleTag).
 *   Roadmap item 2 (Learning Configuration): new system/LearningConfiguration.java and a
 *   gear in the upper-right of ChatHistory. 13 settings with state-aware tooltips, a
 *   live plain-language summary, [training] vs [routing] marking, a SHA-256
 *   fingerprint of the training-changing settings stored per model, the non-clickable
 *   "Changes detected — Train/ReTrain required to implement changes." status, the list
 *   of models using the configuration, a model dropdown with Default (1), and marking
 *   of models trained under older/different configurations. Persisted in
 *   learning/learning_configuration.properties.
 *   Limits: routing goes to whichever model the current AItech session serves. Default (1)
 *   currently labels and records provenance and does not switch models. AItech training
 *   does not yet read these settings, and "Record Train/ReTrain" is a manual marker.
 *   Compiled with javac only; not runtime-tested.
 *
 * v14.45-ChatGPT  [GAME][UI][BRIDGE][SYSTEM]
 *   Applied the GoddessMatrix/AutoKernel feature checklist as an additive Game-layer
 *   revision. Added GameFeatureHub, PeerMultiplayer and debug.FeedbackApp; explicit
 *   settings/multiplayer ESC controls; local AEnglora Blaenglora identity and NPC
 *   honorific state; opt-in external lookups with two-step cached spawn; provenance
 *   badge; hybrid static-GGUF guide hooks plus writable adaptation datasets/read-only
 *   rollback snapshots; read-only local project status; scene feedback buffer; direct
 *   peer transport with session counters/allow/block logic; entity/item package folders,
 *   live section reconciliation, undo/redo, conflict handling, saved/trash confirmation,
 *   additive world plugins/experimental overrides, mnemonic lore, and fabrication export
 *   scaffolding. Host telemetry is disabled by default in Game and --uninstall is
 *   guarded by a managed-root sentinel.
 *
 * HISTORICAL IMPORT PENDING
 * -------------------------
 * Earlier GoddessMatrix changelogs will be inserted here in chronological order from
 * the project's preserved records.  No revision number, feature list, or development
 * origin is invented by this scaffold.
 *
 * RECENT-CHANGE UPDATE RULE
 * -------------------------
 * After the historical entries are imported, newer changes should be added above them,
 * newest first, so GoddessMatrix.java remains the single head-of-system index for
 * GoddessMatrix and its subcomponents.
 *
 * =====================================================================================
 */


import javax.swing.SwingUtilities;
import java.io.File;
import java.util.Locale;

import system.MatrixState;
import system.UIWindow;
import system.Keyboard;
import system.ChatHistory;
import system.ImageViewer;

import assets.TerminalRunner;
import assets.ApiBridge;

public class GoddessMatrix {

    public static final String VERSION = "V14.45 Modular Split";

    public static final String FN_BASE_DIR    = "fn";
    public static final String SCRPT_FOLDER   = "scrpt";
    public static final String MASTER_LOG     = "convodata.txt";
    public static final String STORAGE_FOLDER = "convodata";
    public static final String AI_INPUT_FILE  = "ai_input.txt";
    public static final String HTML_FOLDER    = "HTML";
    public static final String OS_DEV_FOLDER  = "osDev";

    public static final String APACHE_LOG_PATH = "/var/log/apache2/access.log";
    public static final String API_OFFLINE     = "[API_OFFLINE]";

    private final MatrixState state;

    private UIWindow uiWindow;
    private Keyboard keyboard;
    private ChatHistory chatHistory;
    private ImageViewer imageViewer;

    public GoddessMatrix() {
        state = new MatrixState();

        detectOperatingSystem();
        initializeRootPaths();
        Runtime.getRuntime().addShutdownHook(
            new Thread(this::cleanupRuntimeScratch, "GoddessMatrix-Scratch-Cleanup"));
        initializeSandboxPaths();
        buildMatrixArchitecture();

        createCoreModules();
        wireCoreModules();

        uiWindow.showWindow();
    }

    private void detectOperatingSystem() {
        String os = System.getProperty("os.name", "unknown").toLowerCase(Locale.ROOT);

        state.osName = os;
        state.isWindows = os.contains("win");
        state.isMac = os.contains("mac");
        state.isLinux = !state.isWindows && !state.isMac;
        state.shellName = state.isWindows ? "cmd.exe" : "bash";
    }

    private void initializeRootPaths() {
        state.aiHomeDirectory = new File(System.getProperty("user.dir"));
        state.currentWorkingDirectory = state.aiHomeDirectory;

        state.htmlDirectory = new File(state.aiHomeDirectory, HTML_FOLDER);
        state.fnBaseDirectory = new File(state.aiHomeDirectory, FN_BASE_DIR);
        state.scriptRootDirectory = new File(state.aiHomeDirectory, SCRPT_FOLDER);

        state.htmlDirectory.mkdirs();
        state.fnBaseDirectory.mkdirs();
        state.scriptRootDirectory.mkdirs();

        // Managed-root sentinel used by the explicit uninstall path.  The
        // application refuses to recursively remove any directory without it.
        try {
            File sentinel = new File(state.aiHomeDirectory, ".goddessmatrix-managed");
            if (!sentinel.exists())
                java.nio.file.Files.writeString(sentinel.toPath(),
                    "GoddessMatrix managed root\nVersion=" + VERSION + "\n");
            new File(state.aiHomeDirectory, ".runtime/scratch").mkdirs();
        } catch (Exception ignored) {}
    }

    private void cleanupRuntimeScratch()
    {
        if (state == null || state.aiHomeDirectory == null) return;
        File scratch = new File(state.aiHomeDirectory, ".runtime/scratch");
        deleteContentsOnly(scratch);
    }

    private static void deleteContentsOnly(File dir)
    {
        if (dir == null || !dir.isDirectory()) return;
        File[] files = dir.listFiles();
        if (files == null) return;
        for (File f : files) deleteTree(f);
    }

    private static boolean deleteTree(File f)
    {
        if (f == null || !f.exists()) return true;
        if (f.isDirectory()) {
            File[] children = f.listFiles();
            if (children != null)
                for (File c : children) if (!deleteTree(c)) return false;
        }
        return f.delete();
    }

    private static int uninstallManagedRoot()
    {
        try {
            File root = new File(System.getProperty("user.dir")).getCanonicalFile();
            File home = new File(System.getProperty("user.home", "")).getCanonicalFile();
            File sentinel = new File(root, ".goddessmatrix-managed");

            if (!sentinel.isFile()) {
                System.err.println("Refusing uninstall: .goddessmatrix-managed sentinel is missing.");
                return 2;
            }
            if (root.getParentFile() == null || root.equals(home)
                    || root.getPath().equals(File.separator)) {
                System.err.println("Refusing uninstall: unsafe managed-root path " + root);
                return 2;
            }

            File[] children = root.listFiles();
            boolean ok = true;
            if (children != null)
                for (File child : children) ok &= deleteTree(child);
            ok &= root.delete();
            if (!ok) {
                System.err.println("Uninstall removed managed contents but some locked files/directories remain.");
                System.err.println("Close all GoddessMatrix processes and remove only: " + root);
                return 1;
            }
            System.out.println("Removed managed GoddessMatrix directory: " + root);
            return 0;
        } catch (Exception e) {
            System.err.println("Uninstall failed: " + e.getMessage());
            return 1;
        }
    }

    private void initializeSandboxPaths() {
        state.osDevDir = new File(state.aiHomeDirectory, OS_DEV_FOLDER);
        state.osDevBin = new File(state.osDevDir, "bin");
        state.osDevHome = new File(state.osDevDir, "home");
        state.osDevAIDir = new File(state.osDevDir, "AI");
        state.osDevAIBin = new File(state.osDevAIDir, "bin");

        state.osDevBin.mkdirs();
        state.osDevHome.mkdirs();
        state.osDevAIBin.mkdirs();

        new File(state.osDevDir, "proc").mkdirs();
        new File(state.osDevDir, "sys").mkdirs();
        new File(state.osDevDir, "dev").mkdirs();
        new File(state.osDevDir, "dev/pts").mkdirs();
    }

    private void buildMatrixArchitecture() {
        for (int i = 1; i <= 12; i++) {
            File sessionDir = new File(
                    state.fnBaseDirectory,
                    "fn" + i
            );

            sessionDir.mkdirs();
            state.sessionDirectories.put(i, sessionDir);

            new File(sessionDir, "dgapi/system").mkdirs();
            new File(sessionDir, "dgapi/datas").mkdirs();
            new File(sessionDir, "dgapi/intake").mkdirs();
            new File(sessionDir, "dgapi/intake/books").mkdirs();
            new File(sessionDir, "dgapi/intake/code").mkdirs();
            new File(sessionDir, "dgapi/intake/reference").mkdirs();
            new File(sessionDir, "dgapi/intake/processed").mkdirs();
            new File(sessionDir, "dgapi/virtual").mkdirs();
            new File(sessionDir, "dgapi/resources").mkdirs();
        }
    }

    private void createCoreModules() {
        chatHistory = new ChatHistory(state);
        imageViewer = new ImageViewer(state);
        keyboard = new Keyboard(state);
        uiWindow = new UIWindow(state, keyboard, chatHistory, imageViewer);

        state.terminalRunner = new TerminalRunner(state);
        state.apiBridge = new ApiBridge(state);
    }

    private void wireCoreModules() {
        state.uiWindow = uiWindow;
        state.keyboard = keyboard;
        state.chatHistory = chatHistory;
        state.imageViewer = imageViewer;

        chatHistory.initialize();
        imageViewer.initialize();
        keyboard.initialize();
        uiWindow.initialize();

        // Wire the shared capability bus only after the backing UI/runtime
        // components exist. Modules remain nullable/failure-isolated, while
        // Game, AItech, chat, status, shell, and perspective routes can now use
        // the MatrixState hooks they were designed to consume.
        state.wireHooks();

        uiWindow.installHardwareBridge();
        uiWindow.installDragAndDrop();
        uiWindow.loadInitialSession();
    }

    public void shutdown() {
        try {
            if (imageViewer != null) {
                imageViewer.stopVideoStream();
                imageViewer.stopRenderer();
            }

            if (uiWindow != null) {
                uiWindow.saveSession();
            }

            for (int sessionId = 1; sessionId <= 12; sessionId++) {
                if (uiWindow != null) {
                    uiWindow.stopGoddessAPI(sessionId);
                }
            }
        } finally {
            System.exit(0);
        }
    }

    public static void main(String[] args) {
        if (args != null && args.length > 0 && "--uninstall".equals(args[0])) {
            System.exit(uninstallManagedRoot());
            return;
        }
        SwingUtilities.invokeLater(GoddessMatrix::new);
    }
}

//Gemini and the Goddess's Contributions:
/*
 * =====================================================================================
 * GODDESS MATRIX — CONTRIBUTORS & ADDITIONS LOG
 * =====================================================================================
 *
 * Derek Jason Gilhousen (Core Architect, Creator, Project Lead)
 * ─────────────────────────────────────────────────────────────
 * - Original concept and system philosophy: a transparent, inspectable,
 * split-brain sandbox that exposes its own logic, memory, and growth to the user.
 * - Physical 17-button hardware bridge design and dual-key mapping architecture.
 * - Core terminal orchestration: CHAT, EXEC, AI, and SCRPT mode logic.
 * - Original session model, process isolation, and FN1-FN12 session slot design.
 * - Sandbox philosophy: osDev as a controlled experimentation layer, not a restriction.
 * - Multi-tenant FN architecture: per-session folder isolation (fn/fn1..fn12),
 * dgapi/ memory layout, and the four-folder operating model
 * (intscripts, datas, intake, convodata).
 * - All architectural decisions about what each AI contributor should build,
 * in what order, and how systems should connect.
 * - Active testing, debugging, and correction of all contributed code at runtime.
 * - Direction of the GoddessAPI dual-runtime design:
 * AI alone → GoddessAPI.sh (bash), FN+AI → GoddessAPI.py (Python).
 * - Direction of the GGUF encyclopedia, religion.txt theory queue, persona.txt,
 * and output vocabulary systems implemented in the AI runtimes.
 * - Ongoing project lead: every feature exists because Derek defined its intent.
 *
 * Gemini (Google — AI Consultant)
 * ─────────────────────────────────────────────────────────────
 * - Shift+Click asynchronous process kill-switch logic.
 * - Custom PATH environment variable injection for sub-process dependencies.
 * - V14.4 Virtual Display Bridge: Raw MJPEG Byte Scanner for live video streaming.
 * - Kinetic Mouse Routing: mapping Java panel clicks back to the active shell/script.
 * - Multi-tenant architecture refactoring: buildMatrixArchitecture(), per-session
 * directory pre-mapping, and sandbox-resilient SystemProfiler fallbacks.
 * - V14.4 The Asynchronous Dumbo Fix: Disentangled GUI refresh (60Hz fallback) from the 
 * 81ms biological/analog logic tick to prevent hardware-induced stutter.
 * - V14.4 Analog Debounce Failsafe: Implemented a 40ms noise filter to catch and
 * destroy duplicate signals from physically degraded keyboard traces.
 *
 * Claude (Anthropic — External Logic Consultant and Implementation Partner)
 * ─────────────────────────────────────────────────────────────
 * See //Claude's Contributions block below for itemised detail.
 *
 * ChatGPT (OpenAI — Integration Consultant)
 * ─────────────────────────────────────────────────────────────
 * See //ChatGPT's Contributions block below for itemised detail.
 *
 * =====================================================================================
 */

// ChatGPT's Contributions:
/*
 * ─────────────────────────────────────────────────────────────────────────────
 * CONTRIBUTION NOTES — ChatGPT (OpenAI)
 *
 * ChatGPT served as merge reviewer, integration consultant, bug-spotter,
 * and documentation contributor. Contributions were additive and intended
 * to preserve Derek's architecture rather than overwrite it.
 *
 * 1. MERGE / RESTORATION ANALYSIS
 * - Compared backup and current Java builds.
 * - Identified lost backup functionality, especially the native [DIR] folder
 * opener path and related button wiring.
 * - Helped preserve newer V14.4 features while restoring older missing pieces.
 *
 * 2. SESSION-ISOLATION REVIEW
 * - Analyzed API cross-talk risks from global API process state.
 * - Recommended per-session API maps:
 * apiProcessMap, apiStdinMap, and apiStatusMap.
 * - Recommended per-session telemetry restoration during loadSession().
 *
 * 3. TELEMETRY / IMAGE / KINETIC OVERRIDE FIXES
 * - Recommended preventing background API status from overwriting the visible
 * HUD for another FN session.
 * - Recommended persistent MANIFEST_IMAGE logging for API image overrides.
 * - Recommended scoping [TYPE] kinetic typing so background sessions do not
 * type into the currently viewed session.
 *
 * 4. DEEP AI LOCALIZATION ALIGNMENT
 * - Recommended startGoddessAPI() mirror executeShellCommand() environment:
 * HOME -> osDev/home, PATH prefixed with osDev/bin, working directory from
 * sessionDirectories.
 * - Clarified AI sandboxing as a local OS tinkering layer rather than a hard
 * prison: osDev protects the host while allowing experimentation.
 *
 * 5. API BINARY ROUTING REVIEW
 * - Helped shape the distinction:
 * AI alone -> GoddessAPI.sh / GoddessAPI.bat
 * FN + AI  -> GoddessAPI.py
 * - Recommended .py files launch through python3/python rather than bash.
 * - Noted path consistency issue: osDevAIBin should point to osDev/AI/bin.
 *
 * 6. FILE SYSTEM HANDLING VALIDATION
 * - Confirmed Derek's correction:
 * File newDir = new File(target);
 * - Recognized it as aligned with the goal of allowing intentional navigation
 * rather than over-restricting the AI sandbox.
 *
 * 7. CONTRIBUTION / PROVENANCE DOCUMENTATION
 * - Helped rewrite contributor blocks to distinguish:
 * Derek = core architect and project lead
 * Gemini = multi-tenant/sandbox/streaming consultant
 * Claude = renderer and implementation partner
 * ChatGPT = merge, isolation review, governance, and documentation support
 *
 * 8. PYTHON-SIDE ARCHITECTURE SUPPORT
 * - Proposed experimental.txt and experimental_journal.txt governance for
 * optional experimental features.
 * - Proposed AI-readable, append-only log memory helpers for self-optimization.
 * - Recommended modular online LLM provider routing via a separate bridge file.
 *
 * Resulting design principle:
 * Stable users can keep experimental features off, while exploratory users can
 * enable advanced AI behavior through visible, reviewable configuration files.
 * 9. INITIALIZED CONVERSION TO CLASSES BASED ARCHITECTURE
 * 10.
 * 11.
 * 12.
 * 13.
 * 14.
 * 15. HEADER / DOCUMENTATION CONSOLIDATION
 * - Identified duplicate and conflicting header blocks (v14.4+ vs v15 modular).
 * - Unified documentation into a single authoritative architecture header.
 * - Clarified system/ vs assets/ vs modular/ separation for maintainability.
 *
 * 16. RUNTIME STRUCTURE ALIGNMENT
 * - Verified GoddessMatrix boot flow matches documented responsibilities:
 *   detect OS → init paths → build architecture → create modules → wire modules → show UI.
 * - Ensured documentation reflects actual execution order and system layering.
 *
 * 17. CHAT HISTORY LOGGING INTEGRATION
 * - Added missing logging methods required by Keyboard and ApiBridge:
 *   writeToSessionLog, logUserAiInput, logProcessInput,
 *   logApiChat, logApiStdout, logUnknownApiTag.
 * - Ensured compatibility with Cloud Mode (non-persistent behavior).
 *
 * 18. TYPE SAFETY CORRECTION (CRITICAL)
 * - Replaced Object typing in MatrixState with:
 *   assets.TerminalRunner and assets.ApiBridge.
 * - Restored compile-time safety for:
 *   executeShellCommand, executeDirectScript, launchExternalTerminal, startGoddessAPI.
 *
 * 19. FILE STRUCTURE DEBUGGING
 * - Diagnosed Linux case-sensitive filename issues (uiWindow → UIWindow).
 * - Identified cross-file copy errors (ImageViewer containing Keyboard class).
 * - Guided recovery to proper one-class-per-file structure.
 *
 * 20. UI DEFAULT STATE CORRECTION
 * - Changed default resolution from 1080p to 720p in UIWindow.
 * - Synchronized UI dropdown default with actual startup state.
 * - Identified need for resolution-driven font scaling (future config binding).
 *
 * 21. MODULAR EXPANSION MODEL REFINEMENT
 * - Reinforced design: core system must run even if modular classes are missing.
 * - Defined extension buttons 107–112 as failure-isolated feature triggers.
 * - Established modular/ as update-safe, hot-swappable expansion layer.
 * ─────────────────────────────────────────────────────────────────────────────
 */

//Claude's Contributions:
/*
 ── DEVELOPMENT NOTES ─────────────────────────────────────────────────────
 Claude (Anthropic) served as external logic consultant and implementation
 partner across a long running collaborative development session. Work was
 additive — the original system architecture, design decisions, and all
 directional choices were Derek's. Claude's role was to implement features
 accurately against the existing codebase, advise on logic, and maintain
 stylistic consistency across files.

 ── BASE CODEBASE PRESERVED (V14.4) ──────────────────────────────────────
   - Virtual Display Bridge (MJPEG stream via [STREAM_START]/[STREAM_STOP])
   - Kinetic Mouse Routing ([INPUT_MOUSE] forwarded to active session)
   - Video stream hooks in EXEC, SCRPT, and API output parsers
   - isHtmlStreamActive / isVideoStreamActive state separation

 ── ADDED WITH CLAUDE'S ASSISTANCE ───────────────────────────────────────

   AI VISUAL RENDERER (Mode A — Waveform HUD):
   - display-rate-synced HUD driven by existing refreshTimer (no second timer)
   - renderPhase increments per display tick — monitor rate IS the sync
   - Waveform and idle pulse animations (drawWaveform, drawIdlePulse)
   - Processing progress bar animated via renderPhase
   - System profile lines read from session_profile.txt into HUD
   - Session uptime, query counter, status colour coding
   - startAIRenderer / stopAIRenderer state lifecycle tied to API link
   - loadSystemProfile: updated to read from dgapi/system/session_profile.txt
   - displayRefreshRate stored from GraphicsEnvironment and shown live
   - lastRealImageTime / IMAGE_HOLD_MS: renderer yields for 8s on real images
   - aiQueryCount incremented on ENTER in AI mode
   - fnAIVisualMode: FN+AI shows ENHANCED HUD badge in Mode A header
   - [PROCESSING] protocol tag: switches renderer to active waveform state

   MODE B AVATAR RENDERER:
   - renderModeBFrame(): stick figure avatar + sine activity box below
   - avatarWalkCycle animation driven by display timer, speed from image.xtx
   - Six built-in poses: stand, walk, lean_forward, speak, hand_on_chin, sit
   - Blink animation keyed to wall clock (every ~3.5 seconds)
   - Sine box reuses drawWaveform/drawIdlePulse — consistent with Mode A
   - Bottom status bar with session ID, active/idle dot, and uptime clock

   IMAGE.XTX DIRECTIVE SYSTEM:
   - loadImageXTX(): re-parses file on modification time change (hot reload)
   - seedDefaultImageXTX(): writes baseline directives on first run
   - xtxColor / xtxFloat / xtxString: typed accessors with safe fallbacks
   - AI may append new directives freely; unknown keys stored, not discarded
   - ACTION_<name>=<pose> mapping: AI controls its own avatar pose vocabulary
   - reloadImageXTX(): forces fresh parse mid-session

   PROTOCOL TAG ADDITIONS:
   - [ACTION] tag parsing: sets avatarAction, accepted even if pose unknown
   - Unknown tag fallback: logs silently to session log, not to chat stream
   - Both additions leave existing [STATUS][CHAT][IMAGE][TYPE][PROCESSING]
     parsing completely untouched

   MANIFEST PANEL INTERACTION:
   - Right-click BUTTON3 handler: toggles manifestModeB (Mode A ↔ Mode B)
   - handleManifestRightClick(): reports mode change to status bar and chat
   - Additive to existing left-click expand and double-click cinematic gestures
   - manifestModeB flag: refresh timer routes to correct renderer each tick

   AI BINARY ROUTING (direction from Derek, implementation by Claude):
   - resolveAPIBinary rewritten: AI alone → GoddessAPI.sh, FN+AI → GoddessAPI.py
   - startGoddessAPI command builder: .py files launch via python3, never bash
   - Windows .bat fallback preserved; bash fallback updated to GoddessAPI.sh

   PER-SESSION FILE ROUTING UPDATES:
   - pollAIInput: reads from dgapi/system/ai_input.txt in session directory
   - loadSystemProfile: reads from dgapi/system/session_profile.txt
   - writeToSessionLog: writes to fn/fn{id}/convodata.txt per tenant node
   - loadSession: reads from per-session directory via sessionDirectories map
   - saveSession: writes to per-session directory
   - manifestImage / renderStoredImage: use per-session directory

   STYLE AND MERGE WORK:
   - Preserved AlphaBeta \n{ brace style throughout all added methods
   - Restored inline section comments: //mouseadapter, //thread, //invokeLater,
     //Timer, //KeyMap Stuff, //2dJavaGraphics, //Jpanels, //Boarders, etc.
   - Maintained original comment blocks: "Mirror executeShellCommand sandbox
     env exactly.", "V13/V14 Session Maps", "0 CHAT 1 EXEC 2 AI 3 SCRIPT",
     "V14.2+ Per-session API State", "V14.3 Sandbox Architecture"
   - Merged AlphaBeta-style backup with functionally-ahead main build,
     taking the backup as style source and main as feature source
   - Improvement/TODO annotations placed throughout for future reference
   - Contribution blocks maintained and expanded as features accumulated

 ──────────────────────────────────────────────────────────────────────────
 */
