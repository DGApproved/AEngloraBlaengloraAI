package assets;

/*
 * TerminalRunner.java
 *
 * Handles OS-level execution for Goddess Matrix.
 *
 * Responsibilities:
 * - launch external terminal (NTR key)
 * - execute shell commands (EXEC mode)
 * - execute scripts (SCRIPT mode)
 * - support FN+NTR sandbox targeting
 *
 * Design:
 * - no dependency on modular/*
 * - minimal assumptions about environment
 */

import system.MatrixState;

import java.io.File;
import java.io.IOException;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.io.PrintWriter;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import javax.swing.SwingUtilities;

public class TerminalRunner {

    private final MatrixState state;

    public TerminalRunner(MatrixState state) {
        this.state = state;
    }

    // ─────────────────────────────────────────────
    // EXTERNAL TERMINAL LAUNCH (NTR)
    // ─────────────────────────────────────────────
    public void launchExternalTerminal(boolean asChroot) {
        try {
            ProcessBuilder pb;

            if (asChroot) {
                // 1. Resolve script directory via state OS flags
                File scriptDir = state.uiWindow != null
                        ? state.uiWindow.getOSScriptFolderFile()
                        : new File(state.scriptRootDirectory,
                            state.isWindows ? "Windows" : (state.isMac ? "MacOSY" : "Linux"));
                scriptDir.mkdirs();

                File chrootScript = new File(scriptDir, "chroot_env.sh");

                // 2. Generate chroot script dynamically if missing
                if (!chrootScript.exists() && state.osDevDir != null) {
                    String scriptContent =
                            "#!/bin/bash\n" +
                            "CHROOT_DIR=\"" + state.osDevDir.getAbsolutePath() + "\"\n" +
                            "echo 'SYSTEM> MOUNTING CHROOT VOLUMES...'\n" +
                            "sudo mount -t proc /proc \"$CHROOT_DIR/proc\"\n" +
                            "sudo mount -t sysfs /sys \"$CHROOT_DIR/sys\"\n" +
                            "sudo mount -o bind /dev \"$CHROOT_DIR/dev\"\n" +
                            "sudo mount -o bind /dev/pts \"$CHROOT_DIR/dev/pts\"\n" +
                            "echo 'SYSTEM> ENTERING CHROOT ENVIRONMENT...'\n" +
                            "sudo chroot \"$CHROOT_DIR\" /bin/bash\n" +
                            "echo 'SYSTEM> CHROOT EXITED. UNMOUNTING VOLUMES...'\n" +
                            "sudo umount \"$CHROOT_DIR/dev/pts\"\n" +
                            "sudo umount \"$CHROOT_DIR/dev\"\n" +
                            "sudo umount \"$CHROOT_DIR/sys\"\n" +
                            "sudo umount \"$CHROOT_DIR/proc\"\n" +
                            "echo 'SYSTEM> CLEANUP COMPLETE. CLOSING TERMINAL.'\n" +
                            "sleep 2\n";
                    java.nio.file.Files.write(chrootScript.toPath(), scriptContent.getBytes());
                    chrootScript.setExecutable(true);
                }

                // 3. Launch via state OS flags — no inline os.name needed
                if (state.isWindows) {
                    pb = new ProcessBuilder("cmd.exe", "/c", "start", "wsl.exe",
                            "--exec", "bash", chrootScript.getAbsolutePath());
                    if (state.chatHistory != null)
                        state.chatHistory.appendSystem("LAUNCHING WSL CHROOT BRIDGE...");
                } else if (state.isMac) {
                    pb = new ProcessBuilder("open", "-a", "Terminal",
                            chrootScript.getAbsolutePath());
                } else {
                    pb = new ProcessBuilder("x-terminal-emulator", "-e",
                            chrootScript.getAbsolutePath());
                    if (state.chatHistory != null)
                        state.chatHistory.appendSystem("LAUNCHING EXTERNAL CHROOT TERMINAL...");
                }
            } else {
                // Standard terminal — use state OS flags
                if (state.isWindows) {
                    pb = new ProcessBuilder("cmd.exe", "/c", "start", "cmd.exe");
                } else if (state.isMac) {
                    pb = new ProcessBuilder("open", "-a", "Terminal");
                } else {
                    pb = new ProcessBuilder("x-terminal-emulator");
                }
            }
            
            // 4. Safely pull the working directory from the MatrixState
            pb.directory(state.currentWorkingDirectory);
            pb.start();
            
            // 5. Use the local setStatus helper
            setStatus(asChroot ? "SYS_EXEC: CHROOT_TERMINAL_OPEN" : "SYS_EXEC: TERMINAL_OPENED");
            
        } catch (Exception e) {
            setStatus("SYS_EXEC: FAILED");
            if (state.chatHistory != null) {
                state.chatHistory.appendError("TERMINAL_LAUNCH_FAILED: " + e.getMessage());
            }
        }
    }

    private File resolveTargetDirectory(boolean asChroot, File baseDir) {
        if (asChroot && state.osDevDir != null) {
            return state.osDevDir;
        }
        return baseDir != null ? baseDir : state.currentWorkingDirectory;
    }

    // ─────────────────────────────────────────────
    // EXEC MODE COMMAND
    // ─────────────────────────────────────────────
    public void executeShellCommand(String command) {
        if (command == null || command.isBlank()) return;

        // Game-originated commands are never allowed to modify AutoKernel.sh.
        // Reading/inspecting the file remains possible; the guard targets
        // write/delete/rename/permission-changing shell forms only.
        if (blockedGameWriteToAutoKernel(command)) {
            if (state.chatHistory != null)
                state.chatHistory.appendError(
                    "GAME_GUARD: AutoKernel.sh is read-only to in-game commands/plugins.");
            setStatus("SYS_EXEC: GAME_GUARD_BLOCKED");
            return;
        }

        // Preserve the historical stateful cd behavior instead of spawning a
        // disposable shell whose directory change would be lost immediately.
        if (command.equals("cd") || command.startsWith("cd ")) {
            String target = command.equals("cd")
                    ? state.aiHomeDirectory.getAbsolutePath()
                    : command.substring(3).trim();
            if (target.startsWith("~"))
                target = state.aiHomeDirectory.getAbsolutePath() + target.substring(1);
            File next = new File(target);
            if (!next.isAbsolute()) next = new File(state.currentWorkingDirectory, target);
            try {
                next = next.getCanonicalFile();
                if (next.isDirectory()) {
                    state.currentWorkingDirectory = next;
                    state.sessionDirectories.put(state.currentSession, next);
                    if (state.chatHistory != null)
                        state.chatHistory.appendSystem("DIRECTORY CHANGED TO: " + next.getAbsolutePath());
                    setStatus("SYS_EXEC: DIRECTORY_CHANGED");
                } else if (state.chatHistory != null) {
                    state.chatHistory.appendError("cd: " + target + ": No such directory");
                }
            } catch (IOException e) {
                if (state.chatHistory != null) state.chatHistory.appendError("cd: " + e.getMessage());
            }
            return;
        }

        final int sessionId = state.currentSession;
        final File cwd = state.currentWorkingDirectory != null
                ? state.currentWorkingDirectory : state.aiHomeDirectory;

        if (state.chatHistory != null) {
            state.chatHistory.appendRaw("USER>" + state.shellName + "[" + cwd.getName() + "]> " + command + "\n");
            state.chatHistory.writeToSessionLog(sessionId, false,
                    "USER>" + state.shellName + "[" + cwd.getName() + "]> " + command + "\n");
        }

        new Thread(() -> {
            try {
                List<String> cmd = new ArrayList<>();
                if (state.isWindows) {
                    cmd.add("cmd.exe"); cmd.add("/c"); cmd.add(command);
                } else {
                    if (state.isSudoEnabled) {
                        cmd.add("sudo"); cmd.add("-S"); cmd.add("-E");
                    }
                    cmd.add("bash"); cmd.add("-c"); cmd.add(command);
                }

                ProcessBuilder pb = new ProcessBuilder(cmd);
                pb.directory(cwd);
                Map<String,String> env = pb.environment();
                if (state.osDevHome != null) env.put("HOME", state.osDevHome.getAbsolutePath());
                if (state.osDevBin != null)
                    env.put("PATH", state.osDevBin.getAbsolutePath() + File.pathSeparator
                            + env.getOrDefault("PATH", ""));
                pb.redirectErrorStream(true);

                system.SessionProcess sp = new system.SessionProcess();
                sp.isScript = false;
                sp.process = pb.start();
                sp.stdin = new PrintWriter(new OutputStreamWriter(sp.process.getOutputStream()), true);
                state.processMap.put(sessionId, sp);

                if (state.isSudoEnabled && state.cachedSudoPassword != null && !state.isWindows)
                    sp.stdin.println(state.cachedSudoPassword);

                setStatus("SYS_EXEC: RUNNING");
                try (BufferedReader reader = new BufferedReader(new InputStreamReader(sp.process.getInputStream()))) {
                    String line;
                    while ((line = reader.readLine()) != null) {
                        final String out = "SYSTEM> " + line + "\n";
                        if (state.chatHistory != null)
                            state.chatHistory.writeToSessionLog(sessionId, false, out);
                        if (state.currentSession == sessionId && state.chatHistory != null)
                            SwingUtilities.invokeLater(() -> state.chatHistory.appendRaw(out));
                    }
                }
                int rc = sp.process.waitFor();
                state.processMap.remove(sessionId);
                setStatus("SYS_EXEC: TERMINATED(" + rc + ")");
            } catch (Exception e) {
                state.processMap.remove(sessionId);
                if (state.chatHistory != null)
                    SwingUtilities.invokeLater(() -> state.chatHistory.appendError("EXEC_FAILED: " + e.getMessage()));
                setStatus("SYS_EXEC: CMD_FAIL");
            }
        }, "GoddessMatrix-EXEC-FN" + sessionId).start();
    }

    // ─────────────────────────────────────────────
    // SCRIPT MODE EXECUTION
    // ─────────────────────────────────────────────
    public void executeDirectScript(String command) {
        try {
            ProcessBuilder pb;

            if (state.isWindows) {
                pb = new ProcessBuilder("cmd.exe", "/c", command);
            } else {
                pb = new ProcessBuilder("bash", command);
            }

            pb.directory(state.currentWorkingDirectory);
            pb.start();

            setStatus("SYS_SCRIPT: EXECUTED");

        } catch (IOException e) {
            setStatus("SYS_SCRIPT: FAIL");
        }
    }

    // ─────────────────────────────────────────────
    // MODULAR SCRIPT LAUNCH (for buttons)
    // ─────────────────────────────────────────────
    public void launchScript(String scriptName) {
        try {
            File scriptDir = state.uiWindow != null
                    ? state.uiWindow.getOSScriptFolderFile()
                    : state.scriptRootDirectory;

            File scriptFile = new File(scriptDir, scriptName);

            if (!scriptFile.exists()) {
                setStatus("SYS_SCRIPT: NOT_FOUND");
                return;
            }

            ProcessBuilder pb;

            if (state.isWindows) {
                pb = new ProcessBuilder("cmd.exe", "/c", scriptFile.getAbsolutePath());
            } else {
                pb = new ProcessBuilder("bash", scriptFile.getAbsolutePath());
            }

            pb.directory(scriptDir);
            pb.start();

            setStatus("SYS_SCRIPT: LAUNCHED");

        } catch (Exception e) {
            setStatus("SYS_SCRIPT: FAIL");
        }
    }

    private boolean blockedGameWriteToAutoKernel(String command)
    {
        if (!MatrixState.FOCUS_GAME.equalsIgnoreCase(state.foregroundFocus)) return false;
        String protectedPath = System.getenv("AUTOKERNEL_PATH");
        if (protectedPath == null || protectedPath.isBlank()) return false;

        String c = command.toLowerCase(java.util.Locale.ROOT);
        String path = protectedPath.toLowerCase(java.util.Locale.ROOT);
        String name = new File(protectedPath).getName().toLowerCase(java.util.Locale.ROOT);
        boolean mentions = c.contains(path) || c.contains(name);
        if (!mentions) return false;

        // Shell redirection and common mutating utilities. This is a guardrail
        // for commands routed through GoddessMatrix, not an OS security sandbox.
        return c.contains(">")
            || c.matches(".*\\b(rm|mv|cp|install|truncate|tee|chmod|chown)\\b.*")
            || c.matches(".*\\b(sed|perl)\\b.*\\s-[a-z]*i[a-z]*\\b.*")
            || c.matches(".*\\b(python|python3|ruby|node)\\b.*(write|unlink|rename|remove).*");
    }

    // ─────────────────────────────────────────────
    // STATUS HELPER
    // ─────────────────────────────────────────────
    private void setStatus(String msg) {
        if (state.statusLabel != null) {
            state.statusLabel.setText(msg);
        }
    }
}
