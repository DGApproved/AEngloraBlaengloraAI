package assets;

/*
 * ApiBridge.java
 *
 * Handles GoddessAPI launch, stdin routing, stdout protocol parsing,
 * per-session API isolation, telemetry HUD state, and visual renderer hooks.
 */

import system.MatrixState;
import system.SessionProcess;

import java.io.*;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import javax.swing.SwingUtilities;

public class ApiBridge {

    private final MatrixState state;

    public ApiBridge(MatrixState state) {
        this.state = state;
    }

    public void startGoddessAPI(boolean useDeepAILocalization) {
        final int sessionId = state.currentSession;

        Process existing = state.apiProcessMap.get(sessionId);
        if (existing != null && existing.isAlive()) {
            String hud = state.apiStatusMap.getOrDefault(sessionId, "[API_LINK_ESTABLISHED: FN" + sessionId + "]");
            if (state.currentSession == sessionId && state.aiStatusLabel != null) {
                state.aiStatusLabel.setText(hud);
            }
            return;
        }

        state.apiStatusMap.put(sessionId, "API_BOOTING...");

        if (state.aiStatusLabel != null) {
            state.aiStatusLabel.setText("API_BOOTING...");
        }

        if (state.chatHistory != null) {
            state.chatHistory.appendSystem("INITIALIZING GODDESS_API HOOK FOR FN" + sessionId);
        }

        new Thread(() -> runApiProcess(sessionId, useDeepAILocalization), "GoddessAPI-FN" + sessionId).start();
    }

    private void runApiProcess(int sessionId, boolean useDeepAILocalization) {
        try {
            File apiFile = resolveAPIBinary(useDeepAILocalization);
            List<String> cmd = buildLaunchCommand(apiFile, useDeepAILocalization);

            ProcessBuilder pb = new ProcessBuilder(cmd);
            pb.directory(state.sessionDirectories.getOrDefault(sessionId, state.aiHomeDirectory));

            Map<String, String> env = pb.environment();
            env.put("HOME", state.osDevHome.getAbsolutePath());
            String currentPath = env.getOrDefault("PATH", "");
            env.put("PATH", state.osDevBin.getAbsolutePath() + File.pathSeparator + currentPath);

            pb.redirectErrorStream(true);

            Process process = pb.start();
            PrintWriter stdin = new PrintWriter(new OutputStreamWriter(process.getOutputStream()), true);

            synchronized (state.apiProcessMap) {
                state.apiProcessMap.put(sessionId, process);
                state.apiStdinMap.put(sessionId, stdin);
            }

            // AutoKernel(71)-AbacusAI: roadmap item 1 — a model number typed as
            // AI/<n> in Game chat before the AI was running is answered to the
            // AItech model selector as soon as stdin exists.  Python input()
            // reads it from the pipe when the selector asks.
            String queuedModel = state.pendingModelSelection.remove(sessionId);
            if (queuedModel != null) { stdin.println(queuedModel); stdin.flush(); }

            String linked = "[API_LINK_ESTABLISHED: FN" + sessionId + "]";
            state.apiStatusMap.put(sessionId, linked);

            SwingUtilities.invokeLater(() -> {
                if (state.imageViewer != null) {
                    state.imageViewer.startAIRenderer(sessionId);
                }
                if (state.currentSession == sessionId && state.aiStatusLabel != null) {
                    state.aiStatusLabel.setText(linked);
                }
            });

            try (BufferedReader reader = new BufferedReader(new InputStreamReader(process.getInputStream()))) {
                String line;
                while ((line = reader.readLine()) != null) {
                    parseAPIOutput(line, sessionId);
                }
                process.waitFor();
            }

        } catch (Exception e) {
            state.apiStatusMap.put(sessionId, "[API_ERROR]");

            SwingUtilities.invokeLater(() -> {
                if (state.currentSession == sessionId && state.aiStatusLabel != null) {
                    state.aiStatusLabel.setText("[API_ERROR]");
                }
                if (state.chatHistory != null) {
                    state.chatHistory.appendError("API_HOOK_FAILED: " + e.getMessage());
                }
            });

        } finally {
            synchronized (state.apiProcessMap) {
                state.apiProcessMap.remove(sessionId);
                state.apiStdinMap.remove(sessionId);
            }
            state.activeModelMap.remove(sessionId); // AutoKernel(71)-AbacusAI: process gone, no active model

            state.apiStatusMap.put(sessionId, MatrixConfig.API_OFFLINE);

            SwingUtilities.invokeLater(() -> {
                if (state.currentSession == sessionId && state.aiStatusLabel != null) {
                    state.aiStatusLabel.setText(MatrixConfig.API_OFFLINE);
                }

                if (state.imageViewer != null) {
                    if (state.isVideoStreamActive) {
                        state.imageViewer.stopVideoStream();
                    }
                    state.imageViewer.stopAIRenderer();
                }

                if (state.currentSession == sessionId && state.isAIModeActive) {
                    state.isAIModeActive = false;
                    state.sessionModes.put(sessionId, 0);
                    if (state.keyboard != null) {
                        state.keyboard.updateModifierVisuals();
                    }
                }
            });
        }
    }

    private File resolveAPIBinary(boolean useDeepAILocalization) {
        File osFolder = getOSScriptFolderFile();

        if (useDeepAILocalization) {
            // FN+AI: Python path.
            // Priority: osDev sandbox → OS-specific GoddessAPI.py in scripts/<OS>/
            //           → shared GoddessAPI.py at AI home root.
            // The OS-specific .py uses platform hardware APIs (sysctl/WMI/proc).
            File deep = new File(state.osDevAIBin, "GoddessAPI.py");
            if (deep.exists()) return deep;

            File osSpecific = new File(osFolder, "GoddessAPI.py");
            if (osSpecific.exists()) return osSpecific;

            File root = new File(state.aiHomeDirectory, "GoddessAPI.py");
            if (root.exists()) return root;

            return null;
        }

        // AI button (not FN+AI): native shell for this OS.
        String scriptName = state.isWindows ? "GoddessAPI.bat" : "GoddessAPI.sh";

        File standard = new File(osFolder, scriptName);
        if (standard.exists()) return standard;

        File local = new File(state.aiHomeDirectory, scriptName);
        if (local.exists()) return local;

        return null;
    }

    private List<String> buildLaunchCommand(File apiFile, boolean useDeepAILocalization) {
        List<String> cmd = new ArrayList<>();

        if (useDeepAILocalization) {
            cmd.add(state.isWindows ? "python" : "python3");
            cmd.add(apiFile != null ? apiFile.getAbsolutePath() : new File(getOSScriptFolderFile(), "GoddessAPI.py").getAbsolutePath());
            return cmd;
        }

        if (state.isWindows) {
            cmd.add("cmd.exe");
            cmd.add("/c");
            cmd.add(apiFile != null ? apiFile.getAbsolutePath() : new File(getOSScriptFolderFile(), "GoddessAPI.bat").getAbsolutePath());
        } else {
            cmd.add("bash");
            cmd.add(apiFile != null ? apiFile.getAbsolutePath() : new File(getOSScriptFolderFile(), "GoddessAPI.sh").getAbsolutePath());
        }

        return cmd;
    }

    public void stopGoddessAPI(int sessionId) {
        Process process;
        PrintWriter stdin;

        synchronized (state.apiProcessMap) {
            process = state.apiProcessMap.get(sessionId);
            stdin = state.apiStdinMap.get(sessionId);
        }

        if (process != null && process.isAlive()) {
            if (stdin != null) {
                stdin.println("exit");
                stdin.flush();
            }

            final Process finalProcess = process;

            new Thread(() -> {
                try {
                    Thread.sleep(1000);
                    if (finalProcess.isAlive()) {
                        finalProcess.destroyForcibly();
                    }
                } catch (InterruptedException ignored) {
                }
            }, "GoddessAPI-Stop-FN" + sessionId).start();
        }

        state.apiStatusMap.put(sessionId, MatrixConfig.API_OFFLINE);

        if (state.currentSession == sessionId && state.aiStatusLabel != null) {
            state.aiStatusLabel.setText(MatrixConfig.API_OFFLINE);
        }

        if (state.imageViewer != null) {
            if (state.isVideoStreamActive) {
                state.imageViewer.stopVideoStream();
            }
            state.imageViewer.stopAIRenderer();
        }
    }

    // AutoKernel(71)-AbacusAI: roadmap item 1. Remembers which model the AItech
    // selector loaded for this session so Game chat can use and label it.  The
    // selector prints "  [Model] Selected: <name> (<size>)" or one of the BLANK
    // start lines (llama_chat+display+train_b-m-e.py _select_model_interactive).
    private void captureActiveModel(String line, int sessionId) {
        String t = line == null ? "" : line.trim();
        String name = null;
        if (t.startsWith("[Model] Selected:")) {
            name = t.substring("[Model] Selected:".length()).trim();
            int paren = name.lastIndexOf(" (");
            if (paren > 0) name = name.substring(0, paren).trim();
        } else if (t.startsWith("[Model] Starting named BLANK model:")) {
            name = t.substring("[Model] Starting named BLANK model:".length()).trim();
        } else if (t.startsWith("[Model] Starting BLANK model slate")) {
            name = "hf_base_model";
        }
        if (name != null && !name.isEmpty()) state.activeModelMap.put(sessionId, name);
    }

    /**
     * AutoKernel(71)-AbacusAI: roadmap item 1. Game chat "AI/<n>" handler.
     * Starts model number n (the same numbering the AItech selector shows after
     * the AI button) on the current session.  Returns a short status line for
     * the Game chat.  An already selected model is kept; switching models is
     * done by stopping the AI session and starting it again.
     */
    public String startModelFromGame(int number) {
        final int sessionId = state.currentSession;
        Process existing = state.apiProcessMap.get(sessionId);
        String active = state.activeModelMap.get(sessionId);
        if (existing != null && existing.isAlive()) {
            if (active != null) {
                return "Model " + active + " is already active on FN" + sessionId
                     + " (activated with the AI button). Stop the AI session to switch models.";
            }
            // AI is running but the selector has not reported a model yet: answer it.
            PrintWriter stdin = state.apiStdinMap.get(sessionId);
            if (stdin != null) { stdin.println(Integer.toString(number)); stdin.flush(); }
            return "Selecting model " + number + " on FN" + sessionId + "...";
        }
        state.pendingModelSelection.put(sessionId, Integer.toString(number));
        startGoddessAPI(false); // same launch path as the AI button (AI alone)
        return "Starting AI on FN" + sessionId + " with model " + number + "...";
    }

    private void parseAPIOutput(String line, int sessionId) {
        captureActiveModel(line, sessionId); // AutoKernel(71)-AbacusAI: item 1
        SwingUtilities.invokeLater(() -> {
            if (line.startsWith("[STATUS]")) {
                String status = line.substring(8).trim();
                state.apiStatusMap.put(sessionId, status);
                state.currentAIStatus = status;
                state.isAIProcessing = false;

                if (state.currentSession == sessionId && state.aiStatusLabel != null) {
                    state.aiStatusLabel.setText(status);
                }

            } else if (line.startsWith("[PROCESSING]")) {
                state.isAIProcessing = true;
                state.currentAIStatus = "GENERATING";

            } else if (line.startsWith("[IMAGE]")) {
                String imgPath = line.substring(7).trim();

                if (state.chatHistory != null) {
                    state.chatHistory.logManifestImage("[API_OVERRIDE] " + imgPath);
                }

                if (state.currentSession == sessionId && state.imageViewer != null) {
                    state.imageViewer.renderStoredImage(imgPath);
                }

            } else if (line.startsWith("[STREAM_START]")) {
                try {
                    int port = Integer.parseInt(line.substring(14).trim());
                    if (state.currentSession == sessionId && state.imageViewer != null) {
                        state.imageViewer.startVideoStream(port);
                    }
                } catch (NumberFormatException e) {
                    if (state.chatHistory != null) {
                        state.chatHistory.appendError("INVALID STREAM PORT");
                    }
                }

            } else if (line.startsWith("[STREAM_STOP]")) {
                if (state.currentSession == sessionId && state.imageViewer != null) {
                    state.imageViewer.stopVideoStream();
                }

            } else if (line.startsWith("[TYPE]")) {
                String typeContent = line.substring(6).trim();

                if (state.currentSession == sessionId && state.keyboard != null) {
                    if (state.chatHistory != null) {
                        state.chatHistory.appendRaw("GODDESS_API> KINETIC_OVERRIDE_ENGAGED\n");
                    }
                    simulateTyping(typeContent + "\n");
                } else {
                    SessionProcess sp = state.processMap.get(sessionId);
                    if (sp != null && sp.isAlive()) {
                        sp.sendLine(typeContent);
                        if (state.chatHistory != null) {
                            state.chatHistory.writeToSessionLog(sessionId, sp.isScript, "> " + typeContent + "\n");
                        }
                    }
                }

            } else if (line.startsWith("[CHAT]")) {
                String chat = line.substring(6).trim();
                if (state.chatHistory != null) {
                    state.chatHistory.logApiChat(sessionId, chat);
                }
                // AutoKernel(69)-AbacusAI: roadmap item 1 — return the model reply to Game chat.
                mirrorToGameChat(sessionId, "CHAT", chat);

            } else if (line.startsWith("[ACTION]")) {
                state.avatarAction = line.substring(8).trim().toUpperCase();

            } else if (line.startsWith("[WORLD_") || line.startsWith("[GAME_") ||
                    line.startsWith("[ENTITY_") || line.startsWith("[PANEL_")) {
                // Also call aiResponseHook if a modular feature has registered one
                boolean hookRouted = false;
                if (state.aiResponseHook != null) {
                    try { state.aiResponseHook.onLine(line); hookRouted = true; }
                    catch (Exception ignored) {}
                }
                // ── GAME PROTOCOL DISPATCH ────────────────────────────────────
                // Routes game tags to the active IceSandbox GameProtocol instance.
                // state.gameProtocol is set by modular.Game on launch, null otherwise.
                // Safe to call when game is not running — instanceof check guards it.
                // AutoKernel(69)-AbacusAI: modular.Game registers aiResponseHook as
                // proto.handleTag, so dispatching again here added every [GAME_CHAT:]
                // twice. Direct dispatch is now the fallback when no hook routed it.
                if (!hookRouted && state.gameProtocol instanceof modular.game.GameProtocol) {
                    ((modular.game.GameProtocol) state.gameProtocol).handleTag(line);
                }

            } else if (line.startsWith("[")) {
                if (state.chatHistory != null) {
                    state.chatHistory.logUnknownApiTag(sessionId, line);
                }

            } else {
                if (state.chatHistory != null) {
                    state.chatHistory.logApiStdout(sessionId, line);
                }
                // AutoKernel(69)-AbacusAI: AItech normally answers on plain stdout.
                mirrorToGameChat(sessionId, "STDOUT", line);
            }
        });
    }

    // AutoKernel(69)-AbacusAI: roadmap item 1. Mirrors a reply line into the Game
    // chat history only while the Game is running on this session AND a Game query
    // is pending, so ordinary GoddessMatrix chat/log output is not copied into Game.
    private void mirrorToGameChat(int sessionId, String source, String text) {
        if (sessionId != state.currentSession) return;
        if (!(state.gameProtocol instanceof modular.game.GameProtocol)) return;
        modular.game.GameProtocol proto = (modular.game.GameProtocol) state.gameProtocol;
        if (!proto.isAwaitingModelResponse()) return;
        try { proto.acceptModelResponse(source, text); }
        catch (Exception e) {
            if (state.errorHook != null) state.errorHook.log("ApiBridge.mirrorToGameChat", e);
        }
    }

    private void simulateTyping(String content) {
        new Thread(() -> {
            for (char c : content.toCharArray()) {
                int index = state.keyboard != null ? state.keyboard.mapCharToIndex(c) : -1;

                SwingUtilities.invokeLater(() -> {
                    if (index != -1 && state.buttons != null && state.keyboard != null) {
                        state.keyboard.handleMatrixEvent(index, state.buttons.get(index), false);
                    } else if (state.chatHistory != null) {
                        state.chatHistory.insertAtCaret(String.valueOf(c));
                    }
                });

                try {
                    Thread.sleep(30);
                } catch (InterruptedException ignored) {
                }
            }
        }, "GoddessAPI-KineticTyping").start();
    }

    private File getOSScriptFolderFile() {
        if (state.uiWindow != null) {
            return state.uiWindow.getOSScriptFolderFile();
        }

        String subDir = "Linux";
        if (state.isWindows) subDir = "Windows";
        else if (state.isMac) subDir = "MacOSY";

        return new File(state.scriptRootDirectory, subDir);
    }
}
