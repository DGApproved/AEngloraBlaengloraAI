package system;

/*
 * UIWindow.java
 *
 * Main JFrame/window layer for Goddess Matrix.
 *
 * Responsibilities:
 * - frame construction
 * - header/footer/status HUD
 * - matrix panel assembly
 * - drag/drop gateway
 * - session switching coordination
 * - API shutdown delegation
 * - OS script folder resolution
 */

import assets.MatrixConfig;

import javax.swing.*;
import javax.swing.border.LineBorder;
import java.awt.*;
import java.awt.event.MouseAdapter;
import java.awt.dnd.*;
import java.awt.datatransfer.DataFlavor;
import java.awt.datatransfer.Transferable;
import java.io.File;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.List;

public class UIWindow extends JFrame {

    private final MatrixState state;
    private final Keyboard keyboard;
    private final ChatHistory chatHistory;
    private final ImageViewer imageViewer;

    private JPanel headerPanel;
    private JPanel matrixPanel;
    private JPanel footerPanel;

    private JLabel titleLabel;
    private JLabel subtitleLabel;

    // Three-dimensional time aperture. All three temporal channels remain alive;
    // only one clock/timer projection is visible at a time.
    private TemporalHeaderClock temporalHeaderClock;

    private JButton uiOptionBtn;
    private JPopupMenu uiMenu;

    private JComboBox<String> resCombo;
    private JComboBox<String> refreshCombo;

    public UIWindow(
            MatrixState state,
            Keyboard keyboard,
            ChatHistory chatHistory,
            ImageViewer imageViewer
    ) {
        this.state = state;
        this.keyboard = keyboard;
        this.chatHistory = chatHistory;
        this.imageViewer = imageViewer;
        state.uiWindow = this;
    }

    public void initialize() {
        setTitle("Goddess Input Matrix - " + MatrixConfig.VERSION_LABEL);
        setDefaultCloseOperation(JFrame.EXIT_ON_CLOSE);
        getContentPane().setBackground(MatrixConfig.BG_DARK);
        setLayout(new BorderLayout());

        buildHeader();
        buildMatrixPanel();
        buildFooter();

        add(headerPanel, BorderLayout.NORTH);
        add(matrixPanel, BorderLayout.CENTER);
        add(footerPanel, BorderLayout.SOUTH);

        applyWindowSize("720p");

        setLocationRelativeTo(null);
    }

    private void buildHeader() {
        headerPanel = new JPanel(new BorderLayout());
        headerPanel.setBackground(MatrixConfig.BG_DARK);
        headerPanel.setBorder(BorderFactory.createEmptyBorder(10, 27, 10, 27));

        JPanel titleGroup = new JPanel(new GridLayout(2, 1));
        titleGroup.setBackground(MatrixConfig.BG_DARK);

        titleLabel = new JLabel("GODDESS INPUT MATRIX", SwingConstants.CENTER);
        titleLabel.setForeground(Color.WHITE);
        titleLabel.setFont(new Font("Inter", Font.BOLD, 20));

        subtitleLabel = new JLabel(
                "SPHERE-MATRIX SANDBOX • CHROOT MANAGER • MODULAR V14.44",
                SwingConstants.CENTER
        );
        subtitleLabel.setForeground(MatrixConfig.TEXT_COLOR);
        subtitleLabel.setFont(new Font("Monospaced", Font.PLAIN, 10));

        titleGroup.add(titleLabel);
        titleGroup.add(subtitleLabel);

        // Keep the title centered while giving the temporal aperture its own
        // quiet top-right position. The clock is a system HUD element, not a
        // dependency on the optional Game module. Its three clock calculations
        // mirror CelestialClock's STANDARD / HYBRID / AENGLORIA semantics.
        JPanel headerTop = new JPanel(new BorderLayout());
        JPanel leftSpacer = new JPanel();
        headerTop.setOpaque(false);
        leftSpacer.setOpaque(false);
        leftSpacer.setPreferredSize(new Dimension(150, 1));  // Matching clock width balancer.
        headerTop.setBorder(BorderFactory.createEmptyBorder(5, 0, 5, 0)); // tunes the clock's positional alignment
        headerTop.add(titleGroup, BorderLayout.CENTER);

        temporalHeaderClock = new TemporalHeaderClock();
        headerTop.add(temporalHeaderClock, BorderLayout.EAST);

        headerPanel.add(headerTop, BorderLayout.NORTH);
        headerPanel.add(chatHistory.getHistorySurface(), BorderLayout.CENTER);
        headerPanel.add(chatHistory.getTypingBuffer(), BorderLayout.SOUTH);
    }

    private void buildMatrixPanel() {
        matrixPanel = new JPanel(null);
        matrixPanel.setBackground(MatrixConfig.BG_DARK);
        matrixPanel.setBorder(BorderFactory.createEmptyBorder(0, 27, 20, 27));

        state.matrixPanel = matrixPanel;

        keyboard.attachToPanel(matrixPanel);
        imageViewer.attachToPanel(matrixPanel);
    }

    private void buildFooter() {
        footerPanel = new JPanel(new BorderLayout());
        footerPanel.setBackground(MatrixConfig.BG_DARK);
        footerPanel.setBorder(BorderFactory.createEmptyBorder(10, 27, 10, 27));

        JPanel leftFooter = new JPanel(new FlowLayout(FlowLayout.LEFT, 0, 0));
        leftFooter.setBackground(MatrixConfig.BG_DARK);

        state.statusLabel = new JLabel("READY_FOR_INTERRUPT... | ");
        state.statusLabel.setForeground(MatrixConfig.GODDESS_PURPLE);
        state.statusLabel.setFont(new Font("Monospaced", Font.PLAIN, 12));

        state.modifierLabel = new JLabel("BRIDGE: OFFLINE | NAVIGATION: READY");
        state.modifierLabel.setForeground(MatrixConfig.TEXT_COLOR);
        state.modifierLabel.setFont(new Font("Monospaced", Font.PLAIN, 12));

        leftFooter.add(state.statusLabel);
        leftFooter.add(state.modifierLabel);

        JPanel rightFooter = new JPanel(new FlowLayout(FlowLayout.RIGHT, 15, 0));
        rightFooter.setBackground(MatrixConfig.BG_DARK);

        buildUiOptionMenu();

        state.aiStatusLabel = new JLabel(MatrixConfig.API_OFFLINE);
        state.aiStatusLabel.setForeground(MatrixConfig.GODDESS_GOLD);
        state.aiStatusLabel.setFont(new Font("Monospaced", Font.BOLD, 12));

        rightFooter.add(uiOptionBtn);
        rightFooter.add(state.aiStatusLabel);

        footerPanel.add(leftFooter, BorderLayout.WEST);
        footerPanel.add(rightFooter, BorderLayout.EAST);
    }

    private void buildUiOptionMenu() {
        uiMenu = new JPopupMenu();
        uiMenu.setBackground(MatrixConfig.KEY_BG);
        uiMenu.setBorder(new LineBorder(new Color(157, 80, 187, 80), 1));

        // ── RESOLUTION CASCADING MENU ─────────────────────────────────────────
        JMenu resMenu = new JMenu("RESOLUTION ► ");
        resMenu.setForeground(MatrixConfig.GODDESS_GOLD);
        resMenu.setFont(new Font("Monospaced", Font.PLAIN, 11));
        resMenu.getPopupMenu().setBackground(MatrixConfig.KEY_BG);
        resMenu.getPopupMenu().setBorder(new LineBorder(new Color(157, 80, 187, 80), 1));

        String[] resOptions = {"1080p", "720p", "4K"};
        for (String res : resOptions) {
            JMenuItem item = new JMenuItem(res);
            item.setBackground(MatrixConfig.KEY_BG);
            item.setForeground(MatrixConfig.TEXT_COLOR);
            item.setFont(new Font("Monospaced", Font.PLAIN, 11));
            item.addActionListener(e -> {
                applyWindowSize(res);
                if (chatHistory != null) {
                    chatHistory.appendSystem("RESOLUTION_MODE_CHANGED: " + res);
                }
            });
            resMenu.add(item);
        }

        // ── REFRESH RATE CASCADING MENU ───────────────────────────────────────
        JMenu refreshMenu = new JMenu("REFRESH_RATE ► ");
        refreshMenu.setForeground(MatrixConfig.GODDESS_GOLD);
        refreshMenu.setFont(new Font("Monospaced", Font.PLAIN, 11));
        refreshMenu.getPopupMenu().setBackground(MatrixConfig.KEY_BG);
        refreshMenu.getPopupMenu().setBorder(new LineBorder(new Color(157, 80, 187, 80), 1));

        String[] refOptions = {"Auto", "60Hz", "120Hz", "144Hz", "160Hz", "166Hz", "240Hz"};
        for (String ref : refOptions) {
            JMenuItem item = new JMenuItem(ref);
            item.setBackground(MatrixConfig.KEY_BG);
            item.setForeground(MatrixConfig.TEXT_COLOR);
            item.setFont(new Font("Monospaced", Font.PLAIN, 11));
            item.addActionListener(e -> {
                imageViewer.updateRefreshRate(ref);
            });
            refreshMenu.add(item);
        }

        uiMenu.add(resMenu);
        uiMenu.add(refreshMenu);

        // ── TRIGGER BUTTON ────────────────────────────────────────────────────
        uiOptionBtn = new JButton("<ui_option()>");
        uiOptionBtn.setBackground(MatrixConfig.BG_DARK);
        uiOptionBtn.setForeground(MatrixConfig.TEXT_COLOR);
        uiOptionBtn.setFont(new Font("Monospaced", Font.PLAIN, 11));
        uiOptionBtn.setBorder(BorderFactory.createEmptyBorder(0, 0, 0, 0));
        uiOptionBtn.setFocusPainted(false);
        uiOptionBtn.setCursor(new Cursor(Cursor.HAND_CURSOR));

        uiOptionBtn.addActionListener(e -> {
            uiOptionBtn.setForeground(MatrixConfig.GODDESS_GOLD);
            uiMenu.show(uiOptionBtn, 0, -uiMenu.getPreferredSize().height - 5);
        });

        uiMenu.addPopupMenuListener(new javax.swing.event.PopupMenuListener() {
            @Override
            public void popupMenuWillBecomeVisible(javax.swing.event.PopupMenuEvent e) {}
            @Override
            public void popupMenuWillBecomeInvisible(javax.swing.event.PopupMenuEvent e) {
                uiOptionBtn.setForeground(MatrixConfig.TEXT_COLOR);
            }
            @Override
            public void popupMenuCanceled(javax.swing.event.PopupMenuEvent e) {
                uiOptionBtn.setForeground(MatrixConfig.TEXT_COLOR);
            }
        });
    }

    private JComboBox<String> createDarkComboBox(String[] items) {
        JComboBox<String> combo = new JComboBox<>(items);
        combo.setBackground(MatrixConfig.KEY_BG);
        combo.setForeground(MatrixConfig.GODDESS_GOLD);
        combo.setFont(new Font("Monospaced", Font.PLAIN, 10));
        combo.setBorder(new LineBorder(new Color(157, 80, 187, 80), 1));
        combo.setFocusable(false);
        return combo;
    }

    private void applyWindowSize(String mode) {
        float scale = 1.0f;
        switch (mode) {
            case "1080p":
                setSize(1450, 960);
                scale = 1.35f;
                break;

            case "4K":
                setSize(1800, 1100);
                scale = 1.8f;
                break;

            case "720p":
            default:
                setSize(1100, 760);
                scale = 1.0f;
                break;
        }
        // Sets position ui after resize
        setLocationRelativeTo(null);

        // Broadcast the scale factor to all subsystems
        if (keyboard != null) keyboard.applyScale(scale);
        if (chatHistory != null) chatHistory.applyScale(scale);
        if (imageViewer != null) imageViewer.applyScale(scale);

        // Scale the main UIWindow HUD text
        titleLabel.setFont(new Font("Inter", Font.BOLD, (int)(20 * scale)));
        subtitleLabel.setFont(new Font("Monospaced", Font.PLAIN, (int)(10 * scale)));
        state.statusLabel.setFont(new Font("Monospaced", Font.PLAIN, (int)(12 * scale)));
        state.modifierLabel.setFont(new Font("Monospaced", Font.PLAIN, (int)(12 * scale)));
        state.aiStatusLabel.setFont(new Font("Monospaced", Font.BOLD, (int)(12 * scale)));
        uiOptionBtn.setFont(new Font("Monospaced", Font.PLAIN, (int)(11 * scale)));
        if (temporalHeaderClock != null) temporalHeaderClock.applyScale(scale);

        SwingUtilities.invokeLater(() -> {
            if (matrixPanel != null) { matrixPanel.revalidate(); matrixPanel.repaint(); }
            if (headerPanel != null) { headerPanel.revalidate(); headerPanel.repaint(); }
            if (footerPanel != null) { footerPanel.revalidate(); footerPanel.repaint(); }
            revalidate();
            repaint();
        });

        SwingUtilities.invokeLater(() -> 
        {
            if (matrixPanel != null) 
            {
                matrixPanel.revalidate();
                matrixPanel.repaint();
            }

            if (headerPanel != null) 
            {
                headerPanel.revalidate();
                headerPanel.repaint();
            }

            if (footerPanel != null) 
            {
                footerPanel.revalidate();
                footerPanel.repaint();
            }

            revalidate();
            repaint();
        });
    }

    // ─────────────────────────────────────────────────────────────────────────
    // THREE-DIMENSIONAL HEADER CLOCK / TIMER APERTURE
    // ─────────────────────────────────────────────────────────────────────────
    // Lore/UI model:
    //   T1 = STANDARD
    //   T2 = HYBRID
    //   T3 = AENGLORIA
    //
    // All three channels are continuously maintained. Only one card is shown,
    // which makes three-dimensional time appear one-dimensional to the viewer.
    //
    // Interaction:
    //   left-click clock/timer display  -> T1 -> T2 -> T3 -> T1
    //   right-click display             -> start/stop that channel's timer
    //   click thin underline            -> CLOCK <-> TIMER presentation
    //
    // Each timer is independent. Hidden timers continue running.
    private final class TemporalHeaderClock extends JPanel {

        private static final long STD_DAY_MILLIS = 86_400_000L;
        private static final long AENG_SECONDS_DAY = 170_586L;
        private static final long AENG_SECONDS_HOUR = 6_561L; // 81 * 81
        private static final long AENG_SECONDS_MINUTE = 81L;
        private static final double AENG_MS_PER_SECOND =
                (double) STD_DAY_MILLIS / (double) AENG_SECONDS_DAY;
        private static final double HYBRID_MS_PER_SECOND =
                (1000.0 + AENG_MS_PER_SECOND) / 2.0;

        private final CardLayout clockCards = new CardLayout();
        private final JPanel clockDeck = new JPanel(clockCards);
        private final JLabel[] displays = new JLabel[3];
        private final String[] cardNames = {"T1", "T2", "T3"};

        // One timer state per temporal dimension.
        private final boolean[] timerRunning = new boolean[3];
        private final long[] timerStartedNanos = new long[3];
        private final long[] timerAccumulatedNanos = new long[3];

        private final JButton apertureToggle = new JButton();
        private final javax.swing.Timer repaintTimer;

        private int visibleChannel = 0;
        private boolean showTimer = false;
        private float scale = 1.0f;

        TemporalHeaderClock() {
            super(new BorderLayout(0, 0));
            setOpaque(false);
            setBorder(BorderFactory.createEmptyBorder(0, 12, 0, 0));

            clockDeck.setOpaque(false);

            MouseAdapter clockMouse = new MouseAdapter() {
                @Override
                public void mouseClicked(java.awt.event.MouseEvent e) {
                    if (SwingUtilities.isLeftMouseButton(e)) {
                        cycleTemporalChannel();
                    } else if (SwingUtilities.isRightMouseButton(e)) {
                        toggleVisibleTimer();
                    }
                }
            };

            for (int i = 0; i < displays.length; i++) {
                JLabel label = new JLabel("", SwingConstants.RIGHT);
                label.setOpaque(false);
                label.setForeground(MatrixConfig.TEXT_COLOR);
                label.setFont(new Font("Monospaced", Font.BOLD, 11));
                label.setCursor(new Cursor(Cursor.HAND_CURSOR));
                label.setToolTipText(
                        "Left click: cycle T1/T2/T3  |  Right click: start/stop this timer");
                label.addMouseListener(clockMouse);
                displays[i] = label;
                clockDeck.add(label, cardNames[i]);
            }

            // A very slim button: visually an underline beneath the aperture.
            // No label is required; hover is enough to reveal interactivity.
            apertureToggle.setText("");
            apertureToggle.setFocusable(false);
            apertureToggle.setCursor(new Cursor(Cursor.HAND_CURSOR));
            apertureToggle.setOpaque(true);
            apertureToggle.setContentAreaFilled(true);
            apertureToggle.setBackground(MatrixConfig.TEXT_COLOR);
            apertureToggle.setBorder(BorderFactory.createEmptyBorder());
            apertureToggle.setToolTipText("Switch clock / timer display");
            apertureToggle.addActionListener(e -> {
                showTimer = !showTimer;
                refreshTemporalDisplay();
            });
            apertureToggle.addMouseListener(new MouseAdapter() {
                @Override
                public void mouseEntered(java.awt.event.MouseEvent e) {
                    apertureToggle.setBackground(MatrixConfig.GODDESS_GOLD);
                }

                @Override
                public void mouseExited(java.awt.event.MouseEvent e) {
                    apertureToggle.setBackground(MatrixConfig.TEXT_COLOR);
                }
            });

            JPanel underlineHolder = new JPanel(new FlowLayout(FlowLayout.RIGHT, 0, 1));
            underlineHolder.setOpaque(false);
            underlineHolder.add(apertureToggle);

            add(clockDeck, BorderLayout.CENTER);
            add(underlineHolder, BorderLayout.SOUTH);

            // 81ms mirrors the existing game timing cadence closely enough for the
            // header while remaining only a display refresh. Time itself derives
            // from Calendar/System.nanoTime, so UI timer jitter does not accumulate.
            repaintTimer = new javax.swing.Timer(81, e -> refreshTemporalDisplay());
            repaintTimer.setRepeats(true);
            repaintTimer.start();

            applyScale(1.0f);
            refreshTemporalDisplay();
        }

        void applyScale(float newScale) {
            scale = Math.max(0.75f, newScale);
            int fontSize = Math.max(9, (int) (11 * scale));
            int width = Math.max(126, (int) (145 * scale));
            int height = Math.max(22, (int) (25 * scale));
            int lineWidth = Math.max(74, (int) (92 * scale));
            int lineHeight = Math.max(2, (int) (2 * scale));

            for (JLabel display : displays) {
                display.setFont(new Font("Monospaced", Font.BOLD, fontSize));
                display.setPreferredSize(new Dimension(width, height));
            }
            clockDeck.setPreferredSize(new Dimension(width, height));
            apertureToggle.setPreferredSize(new Dimension(lineWidth, lineHeight));
            revalidate();
            repaint();
        }

        private void cycleTemporalChannel() {
            visibleChannel = (visibleChannel + 1) % displays.length;
            clockCards.show(clockDeck, cardNames[visibleChannel]);
            refreshTemporalDisplay();
        }

        private void toggleVisibleTimer() {
            int i = visibleChannel;
            long now = System.nanoTime();

            if (timerRunning[i]) {
                timerAccumulatedNanos[i] += now - timerStartedNanos[i];
                timerRunning[i] = false;
            } else {
                timerStartedNanos[i] = now;
                timerRunning[i] = true;
            }
            refreshTemporalDisplay();
        }

        private long elapsedNanos(int channel) {
            long elapsed = timerAccumulatedNanos[channel];
            if (timerRunning[channel]) {
                elapsed += System.nanoTime() - timerStartedNanos[channel];
            }
            return Math.max(0L, elapsed);
        }

        private void refreshTemporalDisplay() {
            if (!SwingUtilities.isEventDispatchThread()) {
                SwingUtilities.invokeLater(this::refreshTemporalDisplay);
                return;
            }

            updateClockTexts();
            String text = showTimer
                    ? timerText(visibleChannel)
                    : clockText(visibleChannel);

            displays[visibleChannel].setText(text);
            displays[visibleChannel].setForeground(
                    timerRunning[visibleChannel]
                            ? MatrixConfig.GODDESS_GOLD
                            : MatrixConfig.TEXT_COLOR);
            clockCards.show(clockDeck, cardNames[visibleChannel]);
        }

        // Maintain all three clock labels every refresh even while two are hidden.
        private void updateClockTexts() {
            for (int i = 0; i < displays.length; i++) {
                displays[i].setText(showTimer && i == visibleChannel
                        ? timerText(i)
                        : clockText(i));
                displays[i].setForeground(timerRunning[i]
                        ? MatrixConfig.GODDESS_GOLD
                        : MatrixConfig.TEXT_COLOR);
            }
        }

        private String clockText(int channel) {
            java.util.Calendar cal = java.util.Calendar.getInstance();
            long hour24 = cal.get(java.util.Calendar.HOUR_OF_DAY);
            long minute = cal.get(java.util.Calendar.MINUTE);
            long second = cal.get(java.util.Calendar.SECOND);
            long milli = cal.get(java.util.Calendar.MILLISECOND);

            if (channel == 0) {
                long hour12 = hour24 % 12;
                if (hour12 == 0) hour12 = 12;
                return String.format("T1 %02d:%02d:%02d %s",
                        hour12, minute, second, hour24 >= 12 ? "PM" : "AM");
            }

            long stdMsec = hour24 * 3_600_000L
                    + minute * 60_000L
                    + second * 1_000L
                    + milli;
            long aengMsec = (stdMsec * AENG_SECONDS_DAY) / 86_400L;
            long aengSecTotal = aengMsec / 1000L;
            long aengHour = aengSecTotal / AENG_SECONDS_HOUR;
            long aengMinute = (aengSecTotal % AENG_SECONDS_HOUR) / AENG_SECONDS_MINUTE;
            long aengSecond = aengSecTotal % AENG_SECONDS_MINUTE;

            if (channel == 1) {
                long hybridHour = hour24 % 13;
                if (hybridHour == 0) hybridHour = 13;
                String sec = aengSecond >= 60
                        ? String.format("[%02d]", aengSecond)
                        : String.format("%02d", aengSecond);
                return String.format("T2 %02d:%02d:%s %s",
                        hybridHour, minute, sec, hour24 >= 13 ? "PM" : "AM");
            }

            long dispHour;
            boolean pm;
            if (aengHour == 0) {
                dispHour = 13;
                pm = false;
            } else if (aengHour < 13) {
                dispHour = aengHour;
                pm = false;
            } else if (aengHour == 13) {
                dispHour = 13;
                pm = true;
            } else {
                dispHour = aengHour - 13;
                pm = true;
            }

            return String.format("T3 %02d:%02d:%02d %s",
                    dispHour, aengMinute, aengSecond, pm ? "PM" : "AM");
        }

        private String timerText(int channel) {
            double elapsedMs = elapsedNanos(channel) / 1_000_000.0;
            double unitMs;
            long secondsPerMinute;
            long minutesPerHour;

            if (channel == 2) {
                // T3 measures duration directly in Aengloria 81/81 units.
                unitMs = AENG_MS_PER_SECOND;
                secondsPerMinute = 81L;
                minutesPerHour = 81L;
            } else if (channel == 1) {
                // T2 uses the same midpoint temporal metric exposed by the game's
                // HYBRID physics mode, but keeps a familiar 60/60 timer face.
                unitMs = HYBRID_MS_PER_SECOND;
                secondsPerMinute = 60L;
                minutesPerHour = 60L;
            } else {
                unitMs = 1000.0;
                secondsPerMinute = 60L;
                minutesPerHour = 60L;
            }

            long totalUnits = (long) Math.floor(elapsedMs / unitMs);
            long sec = totalUnits % secondsPerMinute;
            long totalMinutes = totalUnits / secondsPerMinute;
            long min = totalMinutes % minutesPerHour;
            long hour = totalMinutes / minutesPerHour;

            return String.format("T%d %02d:%02d:%02d%s",
                    channel + 1, hour, min, sec,
                    timerRunning[channel] ? " ▶" : " ■");
        }
    }

    public void installHardwareBridge() {
        keyboard.installHardwareBridge();
    }

    public void installDragAndDrop() {
        new DropTarget(this, new DropTargetAdapter() {
            @Override
            @SuppressWarnings("unchecked")
            public void drop(DropTargetDropEvent dtde) {
                try {
                    dtde.acceptDrop(DnDConstants.ACTION_COPY);

                    Transferable transferable = dtde.getTransferable();

                    if (!transferable.isDataFlavorSupported(DataFlavor.javaFileListFlavor)) {
                        return;
                    }

                    List<File> files = (List<File>) transferable.getTransferData(DataFlavor.javaFileListFlavor);

                    for (File file : files) {
                        handleDroppedFile(file);
                    }

                } catch (Exception ex) {
                    chatHistory.appendError("DND_IO_ERROR: " + ex.getMessage());

                    if (state.statusLabel != null) {
                        state.statusLabel.setText("SYS_DND: FAILED");
                    }
                }
            }
        });
    }

    private void handleDroppedFile(File file) {
        String name = file.getName().toLowerCase();

        if (name.endsWith(".html")) {
            importHtmlFile(file);
            return;
        }

        if (state.isScriptModeActive && (name.endsWith(".sh") || name.endsWith(".bat"))) {
            importScriptFile(file);
        }
    }

    private void importHtmlFile(File file) {
        try {
            state.htmlDirectory.mkdirs();

            File targetFile = new File(state.htmlDirectory, file.getName());

            Files.copy(
                    file.toPath(),
                    targetFile.toPath(),
                    StandardCopyOption.REPLACE_EXISTING
            );

            targetFile.setReadable(true, false);

            chatHistory.appendSystem(
                    "DND_GATEWAY: IMPORTED [" + file.getName() + "] TO /HTML/ [WEB_PERMISSIONS_GRANTED]"
            );

            if (state.statusLabel != null) {
                state.statusLabel.setText("SYS_DND: HTML_SUCCESS");
            }

        } catch (Exception e) {
            chatHistory.appendError("HTML_IMPORT_FAILED: " + e.getMessage());

            if (state.statusLabel != null) {
                state.statusLabel.setText("SYS_DND: FAILED");
            }
        }
    }

    private void importScriptFile(File file) {
        try {
            File scriptDir = getOSScriptFolderFile();
            scriptDir.mkdirs();

            File targetFile = new File(scriptDir, file.getName());

            Files.copy(
                    file.toPath(),
                    targetFile.toPath(),
                    StandardCopyOption.REPLACE_EXISTING
            );

            if (!state.isWindows && file.getName().toLowerCase().endsWith(".sh")) {
                targetFile.setExecutable(true);
            }

            chatHistory.appendSystem(
                    "DND_GATEWAY: SCRIPT [" + file.getName() + "] ADDED TO " + scriptDir.getAbsolutePath()
            );

            if (state.statusLabel != null) {
                state.statusLabel.setText("SYS_DND: SCRIPT_READY");
            }

        } catch (Exception e) {
            chatHistory.appendError("SCRIPT_IMPORT_FAILED: " + e.getMessage());

            if (state.statusLabel != null) {
                state.statusLabel.setText("SYS_DND: FAILED");
            }
        }
    }

    public File getOSScriptFolderFile() {
        String subDir = "Linux";

        if (state.isWindows) {
            subDir = "Windows";
        } else if (state.isMac) {
            subDir = "MacOSY";
        }

        return new File(state.scriptRootDirectory, subDir);
    }

    public void loadInitialSession() {
        loadSession(state.currentSession);
        imageViewer.updateRefreshRate("Auto");
    }

    public void loadSession(int sessionId) {
        chatHistory.loadSession(sessionId);
        imageViewer.loadSession(sessionId);
        keyboard.updateModifierVisuals();

        if (state.statusLabel != null) {
            state.statusLabel.setText("LINK_ESTABLISHED: SECTOR_FN" + sessionId);
        }

        if (state.aiStatusLabel != null) {
            state.aiStatusLabel.setText(
                    state.apiStatusMap.getOrDefault(sessionId, MatrixConfig.API_OFFLINE)
            );
        }
    }

    public void saveSession() {
        chatHistory.saveSession();
    }

    public void stopGoddessAPI(int sessionId) {
        Process process = state.apiProcessMap.get(sessionId);
        java.io.PrintWriter stdin = state.apiStdinMap.get(sessionId);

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
            }).start();
        }

        state.apiProcessMap.remove(sessionId);
        state.apiStdinMap.remove(sessionId);
        state.apiStatusMap.put(sessionId, MatrixConfig.API_OFFLINE);

        if (state.currentSession == sessionId && state.aiStatusLabel != null) {
            state.aiStatusLabel.setText(MatrixConfig.API_OFFLINE);
        }

        if (state.isVideoStreamActive) {
            imageViewer.stopVideoStream();
        }

        imageViewer.stopAIRenderer();
    }

    public JPanel getMatrixPanel() {
        return matrixPanel;
    }

    public void showWindow() {
        setVisible(true);
    }
}
