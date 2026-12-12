package system;

import assets.MatrixConfig;

/*
 * ChatHistory.java
 *
 * Chat + logging subsystem for Goddess Matrix.
 *
 * Responsibilities:
 * - HTML-based chat display (JEditorPane)
 * - inline raw data expansion via Hyperlinks and DOM manipulation
 * - typing buffer (JTextField)
 * - session log read/write
 * - cloud-mode (non-persistent) handling
 * - manifest image tracking
 *
 * Cloud Mode Behavior:
 * - NO writes to disk
 * - NO session persistence
 * - in-memory only
 */

import javax.swing.*;
import javax.swing.border.LineBorder;
import javax.swing.event.HyperlinkEvent;
import javax.swing.text.html.HTMLDocument;
import javax.swing.text.html.HTMLEditorKit;
import javax.swing.text.html.StyleSheet;
import javax.swing.plaf.basic.BasicTabbedPaneUI;
import java.awt.*;
import java.io.*;
import java.nio.file.Files;
import java.nio.file.StandardOpenOption;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

public class ChatHistory 
{
    private final MatrixState state;

    private JEditorPane chatHistory;
    private JTextPane typingBuffer;
    private JScrollPane scrollPane;

    // Tabbed observation layer. The CHAT tab contains the original scrollPane
    // unchanged; the additional tabs only observe live/shared subsystem state.
    private JTabbedPane historyTabs;
    private JPanel historySurface;
    private JPanel runtimeContentHost;
    private CardLayout runtimeContentLayout;
    private JPanel sideRuntimeRail;
    private final Map<String, java.awt.Component> sideRuntimeComponents = new LinkedHashMap<>();
    private final Map<String, RotatedRuntimeTab> sideRuntimeTabs = new LinkedHashMap<>();
    private String activeSideRuntime = null;
    private final Map<String, JTextArea> observationViews = new HashMap<>();
    private Timer observationRefreshTimer;
    private float currentScale = 1.0f;

    // ── SHY THIRTEENTH TAB ───────────────────────────────────────────────────
    // UPDATE is structurally part of the same tab system as CHAT + observations.
    // It is never inserted/removed at runtime. Instead, it remains the thirteenth
    // tab and visually blends into the tab strip until modular.Update reveals it.
    // This keeps one authoritative tab model and prevents competing tab systems
    // from cancelling each other back to the standard CHAT surface.
    private JTextArea updateView;
    private JScrollPane updatePane;
    private boolean updateTabRevealed = false;

    private final List<String> pendingLogs = new ArrayList<>();
    
    // ── RAW DATA CACHE ──
    private final Map<String, String> rawDataCache = new HashMap<>();
    private final Map<String, Boolean> expandedState = new HashMap<>();
    private final Map<String, String> tagLabelCache = new HashMap<>();
    private int rawDataCounter = 0;

    public ChatHistory(MatrixState state) 
    {
        this.state = state;
    }

    public void initialize() 
    {
        chatHistory = new JEditorPane();
        chatHistory.setContentType("text/html");
        chatHistory.setEditable(false);
        chatHistory.setBackground(Color.BLACK);
        chatHistory.putClientProperty(JEditorPane.HONOR_DISPLAY_PROPERTIES, Boolean.TRUE);
        chatHistory.setFont(new Font("Monospaced", Font.PLAIN, 13));
        
        HTMLEditorKit kit = new HTMLEditorKit();
        StyleSheet styleSheet = kit.getStyleSheet();
        styleSheet.addRule("body { color: white; font-family: monospace; background-color: black; margin: 4px; }");
        styleSheet.addRule("a { color: #facd68; text-decoration: none; }");
        chatHistory.setEditorKit(kit);
        chatHistory.setDocument(kit.createDefaultDocument());

        chatHistory.addHyperlinkListener(e -> {
            if (e.getEventType() == HyperlinkEvent.EventType.ACTIVATED) {
                String target = e.getDescription();

                if (target.startsWith("rawdat:")) {
                    String id = target.substring(7);
                    toggleRawData(id);
                } 
                else if (target.startsWith("image:")) {
                    String imagePath = target.substring(6);
                    if (state.imageViewer != null) {
                        state.imageViewer.renderStoredImage(imagePath);
                    }
                } 
                else if (target.startsWith("http:") || target.startsWith("https:")) {
                    try {
                        java.awt.Desktop.getDesktop().browse(new java.net.URI(target));
                    } catch (Exception ex) {
                        appendError("FAILED TO LAUNCH BROWSER: " + ex.getMessage());
                    }
                }
            }
        });

        scrollPane = new JScrollPane(chatHistory);
        scrollPane.setBorder(new LineBorder(Color.DARK_GRAY, 1));
        scrollPane.setPreferredSize(new Dimension(800, 375));
        scrollPane.getViewport().setBackground(Color.BLACK);

        buildHistoryTabs();

        typingBuffer = new JTextPane();
        typingBuffer.setBackground(Color.BLACK);
        typingBuffer.setForeground(Color.YELLOW);
        typingBuffer.setCaretColor(Color.WHITE);
        typingBuffer.setFont(new Font("Monospaced", Font.PLAIN, 14));

        // JTextPane requires a default attribute set for its text
        javax.swing.text.SimpleAttributeSet defaultAttr = new javax.swing.text.SimpleAttributeSet();
        javax.swing.text.StyleConstants.setForeground(defaultAttr, Color.WHITE); // Pure bone-white by default
        javax.swing.text.StyleConstants.setFontFamily(defaultAttr, "Monospaced");
        javax.swing.text.StyleConstants.setFontSize(defaultAttr, 14);
        typingBuffer.setCharacterAttributes(defaultAttr, true);

        // ── THE PHANTOM REFLEX SILENCER ──
        typingBuffer.addKeyListener(new java.awt.event.KeyAdapter() {
            @Override
            public void keyTyped(java.awt.event.KeyEvent e) {
                // Consume the native OS event. 
                // The text box is no longer allowed to type on its own.
                // It must wait for Keyboard.java to call insertAtCaret().
                e.consume();
            }
        });
        // ─────────────────────────────────

        state.chatTextArea = chatHistory;
        state.typingBuffer = typingBuffer;
        state.chatHistory = this;
    }
    
    /**
     * Safely transitions the rich text view to display the contents of a specific log file.
     * The original file data remains safely stored on the disk.
     */
     public void loadLogFile(File logFile) {
        if (logFile == null || !logFile.exists()) {
            appendSystem("[System] Log file not found or empty: " + (logFile != null ? logFile.getName() : "null"));
            return;
        }

        // Read the file off the main thread to prevent UI freezing
        new Thread(() -> {
            try {
                // Read the entire file safely into memory
                String content = Files.readString(logFile.toPath());

                // Transition the UI on the Event Dispatch Thread
                SwingUtilities.invokeLater(() -> {
                    // Safely clear the visual canvas using your built-in method
                    clearChat(); 
                
                    // Inject the newly read content.
                    // Using appendRaw ensures < > and & are safely escaped, and \n becomes <br>
                    appendRaw(content);
                });

            } catch (Exception e) {
                SwingUtilities.invokeLater(() -> 
                    appendError("[System Error] Could not read log file: " + e.getMessage())
                );
            }
        }).start();
    }

    public void applyScale(float scale) {
        currentScale = scale;
        int scaledChatSize = Math.max(10, (int)(13 * scale));
        int scaledTypeSize = Math.max(10, (int)(14 * scale));
        int scaledTabSize  = Math.max(9,  (int)(11 * scale));

        chatHistory.setFont(new Font("Monospaced", Font.PLAIN, scaledChatSize));
        typingBuffer.setFont(new Font("Monospaced", Font.PLAIN, scaledTypeSize));

        for (JTextArea area : observationViews.values()) {
            area.setFont(new Font("Monospaced", Font.PLAIN, scaledChatSize));
        }
        if (historyTabs != null) {
            historyTabs.setFont(new Font("Monospaced", Font.BOLD, scaledTabSize));
            historyTabs.revalidate();
            historyTabs.repaint();
            if (updateView != null) {
                updateView.setFont(new Font("Monospaced", Font.PLAIN, scaledChatSize));
            }
        }
        
        // Update the typing buffer attributes so new keystrokes match the scale
        javax.swing.text.SimpleAttributeSet attr = new javax.swing.text.SimpleAttributeSet();
        javax.swing.text.StyleConstants.setForeground(attr, Color.WHITE);
        javax.swing.text.StyleConstants.setFontFamily(attr, "Monospaced");
        javax.swing.text.StyleConstants.setFontSize(attr, scaledTypeSize);
        typingBuffer.setCharacterAttributes(attr, true);
    }

    /**
     * Returns the complete chat/telemetry tab surface used by UIWindow.
     * The original scrollPane remains the CHAT tab and is still available
     * through getScrollPane() for compatibility.
     */
    public JTabbedPane getHistoryTabs()
    {
        return historyTabs;
    }

    public JScrollPane getScrollPane() 
    {
        return scrollPane;
    }

    public JTextPane getTypingBuffer() 
    {
        return typingBuffer;
    }

    public JEditorPane getTextArea() 
    {
        return chatHistory;
    }

    public java.awt.Component getHistorySurface()
    {
        return historySurface != null ? historySurface : historyTabs;
    }

    public void focusTypingBuffer()
    {
        if (typingBuffer != null) typingBuffer.requestFocusInWindow();
    }

    /**
     * Select or install a persistent runtime surface such as the embedded
     * orchestrator terminal. Runtime tabs are not destroyed when focus moves to
     * another Matrix surface; selecting the button again simply returns here.
     */
    public void showRuntimeTab(String title, java.awt.Component component)
    {
        if (title == null || component == null) return;
        if (!SwingUtilities.isEventDispatchThread()) {
            SwingUtilities.invokeLater(() -> showRuntimeTab(title, component));
            return;
        }

        String key = title.trim().toUpperCase();
        if ("EXEC".equals(key) || "SCRPT".equals(key)) {
            showSideRuntimeTab(key, component);
            return;
        }

        if (historyTabs == null) return;
        showHistoryCenter();
        int existing = historyTabs.indexOfComponent(component);
        if (existing < 0)
            historyTabs.addTab(title, component);

        historyTabs.setSelectedComponent(component);
        updateTabColors();
        historyTabs.revalidate();
        historyTabs.repaint();
        focusTypingBuffer();
    }

    public void showSideRuntimeTab(String title, java.awt.Component component)
    {
        if (title == null || component == null) return;
        if (!SwingUtilities.isEventDispatchThread()) {
            SwingUtilities.invokeLater(() -> showSideRuntimeTab(title, component));
            return;
        }
        if (runtimeContentHost == null || sideRuntimeRail == null) return;

        String key = title.trim().toUpperCase();
        java.awt.Component previous = sideRuntimeComponents.put(key, component);
        if (previous == null) {
            runtimeContentHost.add(component, "RUNTIME_" + key);
        } else if (previous != component) {
            runtimeContentHost.remove(previous);
            runtimeContentHost.add(component, "RUNTIME_" + key);
        }

        RotatedRuntimeTab tab = sideRuntimeTabs.get(key);
        if (tab == null) {
            tab = new RotatedRuntimeTab(key);
            final String selectedKey = key;
            tab.addMouseListener(new java.awt.event.MouseAdapter() {
                @Override public void mouseClicked(java.awt.event.MouseEvent e) {
                    selectSideRuntime(selectedKey);
                }
            });
            sideRuntimeTabs.put(key, tab);
            sideRuntimeRail.add(tab);
        }

        tab.setVisible(true);
        activeSideRuntime = key;
        runtimeContentLayout.show(runtimeContentHost, "RUNTIME_" + key);
        refreshSideRuntimeTabs();
        sideRuntimeRail.revalidate();
        sideRuntimeRail.repaint();
        focusTypingBuffer();
    }

    public void hideSideRuntimeTab(String title)
    {
        if (title == null) return;
        if (!SwingUtilities.isEventDispatchThread()) {
            SwingUtilities.invokeLater(() -> hideSideRuntimeTab(title));
            return;
        }
        String key = title.trim().toUpperCase();
        RotatedRuntimeTab tab = sideRuntimeTabs.get(key);
        if (tab != null) tab.setVisible(false);
        if (key.equals(activeSideRuntime)) {
            activeSideRuntime = null;
            showHistoryCenter();
        }
        refreshSideRuntimeTabs();
        if (sideRuntimeRail != null) {
            sideRuntimeRail.revalidate();
            sideRuntimeRail.repaint();
        }
        focusTypingBuffer();
    }

    private void selectSideRuntime(String key)
    {
        if (key == null || runtimeContentHost == null) return;
        java.awt.Component c = sideRuntimeComponents.get(key);
        RotatedRuntimeTab tab = sideRuntimeTabs.get(key);
        if (c == null || tab == null || !tab.isVisible()) return;
        activeSideRuntime = key;
        runtimeContentLayout.show(runtimeContentHost, "RUNTIME_" + key);
        if ("EXEC".equals(key)) state.setForegroundFocus("EXEC");
        else if ("SCRPT".equals(key)) state.setForegroundFocus(MatrixState.FOCUS_SCRIPT);
        refreshSideRuntimeTabs();
        focusTypingBuffer();
    }

    private void showHistoryCenter()
    {
        if (runtimeContentLayout != null && runtimeContentHost != null)
            runtimeContentLayout.show(runtimeContentHost, "HISTORY");
        activeSideRuntime = null;
        refreshSideRuntimeTabs();
    }

    private void refreshSideRuntimeTabs()
    {
        for (Map.Entry<String, RotatedRuntimeTab> e : sideRuntimeTabs.entrySet())
            e.getValue().setSelected(e.getKey().equals(activeSideRuntime));
    }

    public void showChatTab()
    {
        if (!SwingUtilities.isEventDispatchThread()) {
            SwingUtilities.invokeLater(this::showChatTab);
            return;
        }
        showHistoryCenter();
        if (historyTabs != null && historyTabs.getTabCount() > 0)
            historyTabs.setSelectedIndex(0);
        updateTabColors();
        focusTypingBuffer();
    }

    // ─────────────────────────────────────────────
    // SHY THIRTEENTH UPDATE TAB
    // ─────────────────────────────────────────────

    /**
     * "Visible" means visually revealed, not structurally present.
     * UPDATE always remains registered as tab 13.
     */
    public boolean isUpdateTabVisible()
    {
        return updateTabRevealed;
    }

    private void buildUpdateSurface()
    {
        if (updateView != null && updatePane != null) return;

        updateView = new JTextArea();
        updateView.setEditable(false);
        updateView.setLineWrap(true);
        updateView.setWrapStyleWord(true);
        updateView.setBackground(Color.BLACK);
        updateView.setForeground(MatrixConfig.TEXT_COLOR);
        updateView.setCaretColor(MatrixConfig.GODDESS_GOLD);
        updateView.setFont(new Font("Monospaced", Font.PLAIN,
                Math.max(10, (int)(13 * currentScale))));
        updateView.setMargin(new Insets(8, 10, 8, 10));

        updatePane = new JScrollPane(updateView);
        updatePane.setBorder(new LineBorder(new Color(
                MatrixConfig.GODDESS_PURPLE.getRed(),
                MatrixConfig.GODDESS_PURPLE.getGreen(),
                MatrixConfig.GODDESS_PURPLE.getBlue(), 70), 1));
        updatePane.getViewport().setBackground(Color.BLACK);
        updatePane.getVerticalScrollBar().setUnitIncrement(14);
    }

    /**
     * Called by a left-click of [Update]. The tab already exists; this only
     * reveals its paint, selects it, and returns keyboard focus to the shared
     * typing buffer. modular.Update remains responsible for update-mode routing.
     */
    public void showUpdateTab()
    {
        if (!SwingUtilities.isEventDispatchThread()) {
            SwingUtilities.invokeLater(this::showUpdateTab);
            return;
        }
        if (historyTabs == null) return;

        buildUpdateSurface();
        updateTabRevealed = true;

        if (historyTabs.indexOfComponent(updatePane) >= 0) {
            historyTabs.setSelectedComponent(updatePane);
        }

        updateTabColors();
        historyTabs.revalidate();
        historyTabs.repaint();
        if (typingBuffer != null) typingBuffer.requestFocusInWindow();
    }

    /**
     * Hides UPDATE cosmetically but does not remove it from the tab registry.
     * Returning to CHAT preserves the historical close behavior while avoiding
     * the insert/remove race that previously competed with the 12-tab system.
     */
    public void hideUpdateTab()
    {
        if (!SwingUtilities.isEventDispatchThread()) {
            SwingUtilities.invokeLater(this::hideUpdateTab);
            return;
        }

        updateTabRevealed = false;
        if (historyTabs != null && historyTabs.getTabCount() > 0) {
            historyTabs.setSelectedIndex(0);
            updateTabColors();
            historyTabs.revalidate();
            historyTabs.repaint();
        }
        if (typingBuffer != null) typingBuffer.requestFocusInWindow();
    }

    public void clearUpdateView()
    {
        if (!SwingUtilities.isEventDispatchThread()) {
            SwingUtilities.invokeLater(this::clearUpdateView);
            return;
        }
        if (updateView != null) updateView.setText("");
    }

    public void appendUpdate(String text)
    {
        if (text == null) return;
        if (!SwingUtilities.isEventDispatchThread()) {
            SwingUtilities.invokeLater(() -> appendUpdate(text));
            return;
        }
        buildUpdateSurface();
        updateView.append(text);
        if (!text.endsWith("\n")) updateView.append("\n");
        updateView.setCaretPosition(updateView.getDocument().getLength());
    }

    // ─────────────────────────────────────────────
    // TABBED CHAT / SHARED OBSERVATION SURFACE
    // ─────────────────────────────────────────────

    // AutoKernel(69)-AbacusAI: roadmap item 2. Overlays a small gear (⚙) in the
    // upper-right corner of the history surface without changing the tab layout.
    // OverlayLayout + isOptimizedDrawingEnabled()=false is the standard Swing way to
    // paint overlapping children (JDK javax.swing.OverlayLayout documentation).
    private JComponent wrapWithLearningGear(JComponent content)
    {
        JButton gear = new JButton("\u2699");
        gear.setMargin(new Insets(0, 4, 0, 4));
        gear.setFocusable(false);
        gear.setFont(new Font("Dialog", Font.PLAIN, 12));
        gear.setForeground(MatrixConfig.TEXT_COLOR);
        gear.setBackground(MatrixConfig.BG_DARK);
        gear.setToolTipText("Learning Configuration (training weights, root protection, provenance, Default (1) model)");
        gear.addActionListener(e -> LearningConfiguration.showDialog(gear,
                state.aiHomeDirectory != null ? state.aiHomeDirectory : new File(System.getProperty("user.dir"))));

        JPanel gearRow = new JPanel(new FlowLayout(FlowLayout.RIGHT, 2, 2));
        gearRow.setOpaque(false);
        gearRow.add(gear);
        gearRow.setAlignmentX(1f);
        gearRow.setAlignmentY(0f);
        gearRow.setMaximumSize(new Dimension(Integer.MAX_VALUE, gear.getPreferredSize().height + 4));
        content.setAlignmentX(1f);
        content.setAlignmentY(0f);

        JPanel host = new JPanel() {
            @Override public boolean isOptimizedDrawingEnabled() { return false; }
        };
        host.setLayout(new OverlayLayout(host));
        host.setOpaque(false);
        host.add(gearRow);   // first child paints on top
        host.add(content);
        return host;
    }

    private void buildHistoryTabs()
    {
        historyTabs = new JTabbedPane(JTabbedPane.TOP, JTabbedPane.SCROLL_TAB_LAYOUT);
        historyTabs.setOpaque(true);
        historyTabs.setBackground(MatrixConfig.BG_DARK);
        historyTabs.setForeground(MatrixConfig.TEXT_COLOR);
        historyTabs.setFont(new Font("Monospaced", Font.BOLD, 11));
        historyTabs.setBorder(BorderFactory.createEmptyBorder());
        historyTabs.setFocusable(false);
        historyTabs.setUI(new MatrixTabbedPaneUI());

        // V14.44: EXEC and SCRPT use a dedicated WEST rail outside ChatHistory.
        // Their visual language is the normal Matrix tab rotated 90° counterclockwise.
        // The word therefore reads bottom-to-top, while the tab body remains wholly
        // outside the history viewport and never overlays chat text.
        runtimeContentLayout = new CardLayout();
        runtimeContentHost = new JPanel(runtimeContentLayout);
        runtimeContentHost.setBackground(MatrixConfig.BG_DARK);
        // AutoKernel(69)-AbacusAI: roadmap item 2 — small Learning Configuration gear
        // overlaid in the upper-right of ChatHistory. The tabs themselves are unchanged.
        runtimeContentHost.add(wrapWithLearningGear(historyTabs), "HISTORY");

        sideRuntimeRail = new JPanel();
        sideRuntimeRail.setLayout(new BoxLayout(sideRuntimeRail, BoxLayout.Y_AXIS));
        sideRuntimeRail.setOpaque(false);
        sideRuntimeRail.setBorder(BorderFactory.createEmptyBorder(3, 0, 0, 2));

        historySurface = new JPanel(new BorderLayout());
        historySurface.setOpaque(true);
        historySurface.setBackground(MatrixConfig.BG_DARK);
        historySurface.add(sideRuntimeRail, BorderLayout.WEST);
        historySurface.add(runtimeContentHost, BorderLayout.CENTER);

        historyTabs.setPreferredSize(new Dimension(800, 375)); // - set initial size to match scrollPane

        // Existing chat surface: no renderer, listener, persistence, or scroll behavior is replaced.
        historyTabs.addTab("CHAT", scrollPane);

        addObservationTab("OVERVIEW", "manager");
        addObservationTab("AItech", "aitech");
        addObservationTab("BUILD", "build");
        addObservationTab("GAME", "engine");
        addObservationTab("KERNEL", "kernel");
        addObservationTab("PROJECT", "project");
        addObservationTab("SYSTEM", "system");
        addObservationTab("LOGS", "logs");
        addObservationTab("PERSPECTIVE", "perspective");
        addObservationTab("RELATIONS", "relationships");
        addObservationTab("INTEGRATION", "integration");

        // Tab 13: UPDATE is always structurally present. It starts "shy": the
        // custom tab painter blends it into the strip until [Update] reveals it.
        buildUpdateSurface();
        historyTabs.addTab("UPDATE", null, updatePane,
                "Plugin update inbox / URL downloader");

        updateTabColors();
        historyTabs.addChangeListener(e -> {
            updateTabColors();
            refreshObservationViews();
        });

        // Low-frequency observer only. It never rewrites the chat document or typing buffer.
        observationRefreshTimer = new Timer(2000, e -> refreshObservationViews());
        observationRefreshTimer.setRepeats(true);
        observationRefreshTimer.start();
        refreshObservationViews();
    }

    private void addObservationTab(String title, String key)
    {
        JTextArea area = new JTextArea();
        area.setEditable(false);
        area.setLineWrap(false);
        area.setWrapStyleWord(false);
        area.setBackground(Color.BLACK);
        area.setForeground(MatrixConfig.TEXT_COLOR);
        area.setCaretColor(MatrixConfig.GODDESS_GOLD);
        area.setFont(new Font("Monospaced", Font.PLAIN, 13));
        area.setMargin(new Insets(8, 10, 8, 10));

        JScrollPane pane = new JScrollPane(area);
        pane.setBorder(new LineBorder(new Color(
                MatrixConfig.GODDESS_PURPLE.getRed(),
                MatrixConfig.GODDESS_PURPLE.getGreen(),
                MatrixConfig.GODDESS_PURPLE.getBlue(), 70), 1));
        pane.getViewport().setBackground(Color.BLACK);
        pane.getVerticalScrollBar().setUnitIncrement(14);

        observationViews.put(key, area);
        historyTabs.addTab(title, pane);
    }

    private void updateTabColors()
    {
        if (historyTabs == null) return;
        int selected = historyTabs.getSelectedIndex();
        for (int i = 0; i < historyTabs.getTabCount(); i++) {
            boolean isUpdate = updatePane != null
                    && historyTabs.getComponentAt(i) == updatePane;

            // The thirteenth tab remains real and clickable while dormant, but
            // its colors blend into the surrounding tab area. MatrixTabbedPaneUI
            // also suppresses its title/border so it does not announce itself.
            if (isUpdate && !updateTabRevealed) {
                historyTabs.setBackgroundAt(i, MatrixConfig.BG_DARK);
                historyTabs.setForegroundAt(i, MatrixConfig.BG_DARK);
                continue;
            }

            boolean active = (i == selected);
            historyTabs.setBackgroundAt(i, active ? MatrixConfig.GODDESS_PURPLE : MatrixConfig.KEY_BG);
            historyTabs.setForegroundAt(i, active ? MatrixConfig.GODDESS_GOLD : MatrixConfig.TEXT_COLOR);
        }
        historyTabs.repaint();
    }

    private boolean isDormantUpdateTab(int tabIndex)
    {
        return historyTabs != null
                && updatePane != null
                && tabIndex >= 0
                && tabIndex < historyTabs.getTabCount()
                && historyTabs.getComponentAt(tabIndex) == updatePane
                && !updateTabRevealed;
    }

    private void refreshObservationViews()
    {
        if (historyTabs == null || observationViews.isEmpty()) return;

        // Keep the work light when CHAT is selected: shared files are still small, but
        // telemetry refresh must never interfere with the chat document/caret pipeline.
        setObservationText("manager", buildOverviewText());
        setObservationText("aitech", buildAItechText());
        setObservationText("build", readSharedState("build"));
        setObservationText("engine", buildGameText());
        setObservationText("kernel", readSharedState("kernel"));
        setObservationText("project", buildProjectText());
        setObservationText("system", buildSystemText());
        setObservationText("logs", readSharedState("logs"));
        setObservationText("perspective", buildPerspectiveText());
        setObservationText("relationships", readSharedState("relationships"));
        setObservationText("integration", buildIntegrationText());
    }

    private void setObservationText(String key, String text)
    {
        JTextArea area = observationViews.get(key);
        if (area == null) return;

        String normalized = text == null ? "" : text;
        if (!normalized.equals(area.getText())) {
            int oldCaret = area.getCaretPosition();
            area.setText(normalized);
            area.setCaretPosition(Math.min(oldCaret, area.getDocument().getLength()));
        }
    }

    private String buildOverviewText()
    {
        StringBuilder sb = new StringBuilder();
        sb.append("GODDESS MATRIX / AUTOKERNEL OVERVIEW\n");
        sb.append("===================================\n\n");
        sb.append("Session           : FN").append(state.currentSession).append('\n');
        sb.append("Mode              : ").append(currentModeName()).append('\n');
        sb.append("Working directory : ").append(pathOf(state.currentWorkingDirectory)).append('\n');
        sb.append("API               : ").append(state.apiStatusMap.getOrDefault(state.currentSession, MatrixConfig.API_OFFLINE)).append('\n');
        sb.append("AI processing     : ").append(state.isAIProcessing).append('\n');
        sb.append("Game active       : ").append(state.isGameModeActive).append('\n');
        sb.append("Terminal process  : ").append(isSessionProcessAlive()).append('\n');
        sb.append("Manifest mode     : ").append(state.manifestViewMode).append('\n');
        sb.append("Cloud mode        : ").append(state.isCloudModeActive).append('\n');
        sb.append("\n--- Option 41 shared manager state ---\n");
        sb.append(readSharedState("manager"));
        return sb.toString();
    }

    private String buildAItechText()
    {
        StringBuilder sb = new StringBuilder();
        sb.append("AITECH / GODDESS API STATE\n");
        sb.append("==========================\n\n");
        sb.append("Session           : FN").append(state.currentSession).append('\n');
        sb.append("AI mode           : ").append(state.isAIModeActive).append('\n');
        sb.append("Cloud LLM mode    : ").append(state.isCloudModeActive).append('\n');
        sb.append("API process alive : ").append(isApiAlive()).append('\n');
        sb.append("API HUD           : ").append(state.apiStatusMap.getOrDefault(state.currentSession, MatrixConfig.API_OFFLINE)).append('\n');
        sb.append("Current AI status : ").append(state.currentAIStatus).append('\n');
        sb.append("Queries           : ").append(state.aiQueryCount).append('\n');
        sb.append("Processing        : ").append(state.isAIProcessing).append('\n');
        sb.append("Visual mode       : ").append(state.fnAIVisualMode).append('\n');
        sb.append("\n--- Published AItech state ---\n");
        sb.append(readSharedState("aitech"));
        return sb.toString();
    }

    private String buildGameText()
    {
        StringBuilder sb = new StringBuilder();
        sb.append("GAME ENGINE / GUI STATE\n");
        sb.append("=======================\n\n");
        sb.append("Game mode active  : ").append(state.isGameModeActive).append('\n');
        sb.append("Sandbox instance  : ").append(state.sandboxInstance != null ? "ATTACHED" : "NONE").append('\n');
        sb.append("Game protocol     : ").append(state.gameProtocol != null ? "ATTACHED" : "NONE").append('\n');
        sb.append("Manifest view     : ").append(state.manifestViewMode).append('\n');
        sb.append("Manifest expanded : ").append(state.imageViewerMaximized).append('\n');
        sb.append("\n--- Option 41 engine state ---\n");
        sb.append(readSharedState("engine"));
        return sb.toString();
    }

    private String buildProjectText()
    {
        StringBuilder sb = new StringBuilder();
        sb.append("PROJECT STATE\n");
        sb.append("=============\n\n");
        sb.append("Matrix home       : ").append(pathOf(state.aiHomeDirectory)).append('\n');
        sb.append("Working directory : ").append(pathOf(state.currentWorkingDirectory)).append('\n');
        sb.append("Session directory : ").append(pathOf(state.sessionDirectories.get(state.currentSession))).append('\n');
        sb.append("Script root       : ").append(pathOf(state.scriptRootDirectory)).append('\n');
        sb.append("osDev             : ").append(pathOf(state.osDevDir)).append('\n');
        sb.append("\n--- Option 41 project state ---\n");
        sb.append(readSharedState("project"));
        return sb.toString();
    }

    private String buildSystemText()
    {
        Runtime rt = Runtime.getRuntime();
        long mib = 1024L * 1024L;
        StringBuilder sb = new StringBuilder();
        sb.append("SYSTEM STATE\n");
        sb.append("============\n\n");
        sb.append("OS                : ").append(state.osName).append('\n');
        sb.append("Shell             : ").append(state.shellName).append('\n');
        sb.append("Java              : ").append(System.getProperty("java.version", "unknown")).append('\n');
        sb.append("Processors        : ").append(rt.availableProcessors()).append('\n');
        sb.append("JVM used MiB      : ").append((rt.totalMemory() - rt.freeMemory()) / mib).append('\n');
        sb.append("JVM committed MiB : ").append(rt.totalMemory() / mib).append('\n');
        sb.append("JVM max MiB       : ").append(rt.maxMemory() / mib).append('\n');
        sb.append("Display refresh   : ").append(state.displayRefreshRate).append(" Hz\n");
        sb.append("\n--- Option 41 system state ---\n");
        sb.append(readSharedState("system"));
        return sb.toString();
    }

    private String buildPerspectiveText()
    {
        StringBuilder sb = new StringBuilder();
        sb.append("GODDESSMATRIX AI PERSPECTIVE ROUTING\n");
        sb.append("===================================\n\n");
        sb.append("DIRECT  : AItech direct / verification-oriented\n");
        sb.append("MATRIX  : GoddessMatrix chat / balanced factual + contextual\n");
        sb.append("GAME    : Game chat / creative, world-relative exploration\n\n");
        sb.append("Runtime hooks\n");
        sb.append("-------------\n");
        sb.append("direct AI hook : ").append(state.directAISendHook != null ? "WIRED" : "NONE").append('\n');
        sb.append("matrix AI hook : ").append(state.matrixAISendHook != null ? "WIRED" : "NONE").append('\n');
        sb.append("game AI hook   : ").append(state.gameAISendHook != null ? "WIRED" : "NONE").append('\n');
        sb.append("game active    : ").append(state.isGameModeActive).append("\n\n");
        sb.append("AutoKernel / Option 41 preferences\n");
        sb.append("----------------------------------\n");
        sb.append(readSharedState("perspective"));
        return sb.toString();
    }

    private String buildIntegrationText()
    {
        StringBuilder sb = new StringBuilder();
        sb.append("INTEGRATION SURFACE\n");
        sb.append("===================\n\n");
        sb.append("CHAT remains the original HTML ChatHistory surface.\n");
        sb.append("Observation tabs do not own subsystem state.\n");
        sb.append("Option 41 may publish shared *.state files consumed here.\n\n");
        sb.append("Shared state root : ").append(resolveSharedStateDirectory().getAbsolutePath()).append('\n');
        sb.append("Chat hook         : ").append(state.chatSystemHook != null ? "WIRED" : "NONE").append('\n');
        sb.append("AI send hook      : ").append(state.aiSendHook != null ? "WIRED" : "NONE").append('\n');
        sb.append("AI response hook  : ").append(state.aiResponseHook != null ? "WIRED" : "NONE").append('\n');
        sb.append("Shell hook        : ").append(state.shellHook != null ? "WIRED" : "NONE").append('\n');
        sb.append("Manifest hook     : ").append(state.manifestRenderHook != null ? "WIRED" : "NONE").append('\n');
        sb.append("Session hook      : ").append(state.sessionInfoHook != null ? "WIRED" : "NONE").append('\n');
        return sb.toString();
    }

    private String readSharedState(String name)
    {
        File dir = resolveSharedStateDirectory();
        File file = new File(dir, name + ".state");
        if (!file.isFile()) {
            return "No state published yet: " + file.getAbsolutePath() + "\n";
        }
        try {
            return Files.readString(file.toPath());
        } catch (IOException e) {
            return "Unable to read " + file.getAbsolutePath() + "\n" + e.getMessage() + "\n";
        }
    }

    private File resolveSharedStateDirectory()
    {
        String env = System.getenv("GODDESS_HOME");
        if (env != null && !env.trim().isEmpty()) {
            File candidate = new File(env, "session.noq/shared");
            if (candidate.isDirectory()) return candidate;
        }

        if (state.aiHomeDirectory != null) {
            File candidate = new File(state.aiHomeDirectory, "session.noq/shared");
            if (candidate.isDirectory()) return candidate;
        }

        return new File(state.aiHomeDirectory != null ? state.aiHomeDirectory : new File("."),
                "session.noq/shared");
    }

    private boolean isApiAlive()
    {
        Process p = state.apiProcessMap.get(state.currentSession);
        return p != null && p.isAlive();
    }

    private boolean isSessionProcessAlive()
    {
        SessionProcess sp = state.processMap.get(state.currentSession);
        return sp != null && sp.isAlive();
    }

    private String currentModeName()
    {
        int mode = state.sessionModes.getOrDefault(state.currentSession, 0);
        switch (mode) {
            case 1: return "EXEC";
            case 2: return "AI";
            case 3: return "SCRIPT";
            case 4: return "CLOUD";
            default: return "CHAT";
        }
    }

    private String pathOf(File f)
    {
        return f == null ? "[not set]" : f.getAbsolutePath();
    }

    /**
     * Side runtime tab: same Matrix tab palette, rotated 90 degrees CCW.
     * Drawing normal left-to-right text into a -PI/2 transformed graphics
     * context makes EXEC/SCRPT read bottom-to-top as requested.
     */
    private class RotatedRuntimeTab extends JComponent
    {
        private final String title;
        private boolean selected;

        RotatedRuntimeTab(String title)
        {
            this.title = title;
            setFont(new Font("Monospaced", Font.BOLD, 11));
            setCursor(Cursor.getPredefinedCursor(Cursor.HAND_CURSOR));
            setToolTipText(title + " runtime");
            setPreferredSize(new Dimension(27, Math.max(54, 18 + title.length() * 8)));
            setMinimumSize(getPreferredSize());
            setMaximumSize(new Dimension(27, 120));
            setVisible(false);
        }

        void setSelected(boolean value)
        {
            selected = value;
            repaint();
        }

        @Override protected void paintComponent(Graphics g)
        {
            Graphics2D g2 = (Graphics2D) g.create();
            try {
                g2.setColor(selected ? MatrixConfig.GODDESS_PURPLE : MatrixConfig.KEY_BG);
                g2.fillRect(0, 0, getWidth(), getHeight());
                g2.setColor(new Color(255, 255, 255, 28));
                g2.drawRect(0, 0, Math.max(0, getWidth()-1), Math.max(0, getHeight()-1));

                g2.rotate(-Math.PI / 2.0);
                FontMetrics fm = g2.getFontMetrics(getFont());
                int textWidth = fm.stringWidth(title);
                int x = -getHeight() + Math.max(0, (getHeight() - textWidth) / 2);
                int y = (getWidth() + fm.getAscent() - fm.getDescent()) / 2;
                g2.setFont(getFont());
                g2.setColor(selected ? MatrixConfig.GODDESS_GOLD : MatrixConfig.TEXT_COLOR);
                g2.drawString(title, x, y);
            } finally {
                g2.dispose();
            }
        }
    }

    /**
     * Per-component tab painting avoids global UIManager changes, so other Swing
     * components keep their existing look and feel.
     */
    private class MatrixTabbedPaneUI extends BasicTabbedPaneUI
    {
        @Override
        protected void installDefaults()
        {
            super.installDefaults();
            tabAreaInsets = new Insets(3, 4, 0, 4);
            selectedTabPadInsets = new Insets(1, 2, 1, 2);
            contentBorderInsets = new Insets(1, 1, 1, 1);
        }

        @Override
        protected void paintTabBackground(Graphics g, int tabPlacement, int tabIndex,
                                          int x, int y, int w, int h, boolean isSelected)
        {
            if (isDormantUpdateTab(tabIndex)) {
                g.setColor(MatrixConfig.BG_DARK);
            } else {
                g.setColor(isSelected ? MatrixConfig.GODDESS_PURPLE : MatrixConfig.KEY_BG);
            }
            g.fillRect(x, y, w, h);
        }

        @Override
        protected void paintText(Graphics g, int tabPlacement, Font font, FontMetrics metrics,
                                 int tabIndex, String title, Rectangle textRect, boolean isSelected)
        {
            if (isDormantUpdateTab(tabIndex)) {
                return; // Osiris is shy. The hit area remains; the label does not advertise itself.
            }
            super.paintText(g, tabPlacement, font, metrics, tabIndex, title, textRect, isSelected);
        }

        @Override
        protected void paintTabBorder(Graphics g, int tabPlacement, int tabIndex,
                                      int x, int y, int w, int h, boolean isSelected)
        {
            if (isDormantUpdateTab(tabIndex)) {
                return;
            }
            super.paintTabBorder(g, tabPlacement, tabIndex, x, y, w, h, isSelected);
        }

        @Override
        protected void paintFocusIndicator(Graphics g, int tabPlacement, Rectangle[] rects,
                                           int tabIndex, Rectangle iconRect, Rectangle textRect,
                                           boolean isSelected)
        {
            // Deliberately no dotted focus rectangle; keyboard input belongs to Matrix controls.
        }

        @Override
        protected void paintContentBorder(Graphics g, int tabPlacement, int selectedIndex)
        {
            int w = tabPane.getWidth();
            int h = tabPane.getHeight();
            Insets insets = tabPane.getInsets();
            int tabAreaHeight = calculateTabAreaHeight(tabPlacement, runCount, maxTabHeight);
            int y = insets.top + tabAreaHeight;

            g.setColor(MatrixConfig.BG_DARK);
            g.fillRect(insets.left, y, w - insets.left - insets.right,
                    h - y - insets.bottom);
            g.setColor(MatrixConfig.GODDESS_PURPLE.darker());
            g.drawRect(insets.left, y,
                    Math.max(0, w - insets.left - insets.right - 1),
                    Math.max(0, h - y - insets.bottom - 1));
        }
    }

    // ─────────────────────────────────────────────
    // DISPLAY HELPERS
    // ─────────────────────────────────────────────

    public void appendHtml(String html) 
    {
        if (chatHistory == null || html == null) return;

        try {
            HTMLDocument doc = (HTMLDocument) chatHistory.getDocument();
            HTMLEditorKit kit = (HTMLEditorKit) chatHistory.getEditorKit();
            kit.insertHTML(doc, doc.getLength(), html, 0, 0, null);
            chatHistory.setCaretPosition(doc.getLength());
        } catch (Exception ignored) {}
    }

    public void appendRaw(String text) 
    {
        if (text == null) return;
        String safeText = text.replace("&", "&amp;")
                              .replace("<", "&lt;")
                              .replace(">", "&gt;")
                              .replace("\n", "<br>");
        appendHtml(safeText);
    }

    public void appendSystem(String text) 
    {
        appendRaw("SYSTEM> " + text + "\n");
        cacheChatData("SYSTEM> " + text);
    }

    public void appendError(String text) 
    {
        appendHtml("<span style='color: #ef4444;'>ERROR&gt; " + text + "</span><br>");
        cacheChatData("ERROR> " + text);
    }

    // ── MODULAR CRASH HANDLER ─────────────────────────────────────────────────
    public void logModularCrash(String moduleName, Exception e) {
        String header = "MODULE_CRASH: " + moduleName;
        appendError(header);

        // Convert the Java stack trace into a string
        java.io.StringWriter sw = new java.io.StringWriter();
        e.printStackTrace(new java.io.PrintWriter(sw));
        String stackTrace = sw.toString();

        // Inject the stack trace into the [rawdat] memory cache
        int id = rawDataCounter++;
        rawDataCache.put(String.valueOf(id), stackTrace);
        tagLabelCache.put(String.valueOf(id), "[rawdat_crash_log]");
        
        // Print the clickable link to the UI
        appendHtml("<div id='raw_" + id + "'><a href='rawdat:" + id + "'>[rawdat_crash_log]</a></div>");

        // Ensure it gets saved to the persistent session log
        if (!state.isCloudModeActive) {
            pendingLogs.add("ERROR> " + header + "\n" + stackTrace + "\n");
        }
    }

    public void appendChat(String speaker, String text) 
    {
        appendRaw(speaker + "> " + text + "\n");
        cacheChatData(speaker + "> " + text);
    }

    public void clearChat() 
    {
        if (chatHistory != null) {
            chatHistory.setText("");
        }
    }

    public void clearTypingBuffer() 
    {
        if (typingBuffer != null) typingBuffer.setText("");
    }
    
    private void toggleRawData(String id) 
    {
        try {
            HTMLDocument doc = (HTMLDocument) chatHistory.getDocument();
            javax.swing.text.Element elem = doc.getElement("raw_" + id);
            
            if (elem != null) {
                boolean isExpanded = expandedState.getOrDefault(id, false);
                String tagLabel = tagLabelCache.getOrDefault(id, "[rawdat]");
                
                if (isExpanded) {
                    doc.setInnerHTML(elem, "<a href='rawdat:" + id + "'>" + tagLabel + "</a>");
                    expandedState.put(id, false);
                } else {
                    String safeData = rawDataCache.get(id)
                                        .replace("&", "&amp;")
                                        .replace("<", "&lt;")
                                        .replace(">", "&gt;")
                                        .replace("\n", "<br>");
                                        
                    String expandedHtml = "<a href='rawdat:" + id + "'>[-rawdat]</a><br>" +
                                          "<span style='color: #9d50bb; border-left: 2px solid #9d50bb; margin-left: 10px; padding-left: 5px; display: block;'>" + 
                                          safeData + "</span>";
                    doc.setInnerHTML(elem, expandedHtml);
                    expandedState.put(id, true);
                }
            }
        } catch (Exception ex) {
            // Safely ignore DOM errors
        }
    }

    // ─────────────────────────────────────────────
    // INPUT HELPERS
    // ─────────────────────────────────────────────

    public String getTypingText() 
    {
        if (typingBuffer == null) return "";
        try {
            // JTextPane can inject phantom \r characters. This safely extracts pure text.
            return typingBuffer.getDocument().getText(0, typingBuffer.getDocument().getLength());
        } catch (Exception e) {
            return "";
        }
    }

    public void insertAtCaret(String str) 
    {
        if (typingBuffer == null || str == null) return;
        try {
            javax.swing.text.StyledDocument doc = typingBuffer.getStyledDocument();
            int p = typingBuffer.getCaretPosition();

            // Set the incoming text to pure white
            javax.swing.text.SimpleAttributeSet attr = new javax.swing.text.SimpleAttributeSet();
            javax.swing.text.StyleConstants.setForeground(attr, Color.WHITE);
            javax.swing.text.StyleConstants.setFontFamily(attr, "Monospaced");
            javax.swing.text.StyleConstants.setFontSize(attr, 14);

            doc.insertString(p, str, attr);
        } catch (Exception ignored) {}
    }

    public void deleteAtCaret() 
    {
        if (typingBuffer == null) return;
        try {
            int p = typingBuffer.getCaretPosition();
            if (p > 0) {
                typingBuffer.getStyledDocument().remove(p - 1, 1);
            }
        } catch (Exception ignored) {}
    }

    // ── THE COLOR-SHIFTING PAINTBRUSH ──
    public void applyHardwareTint(Color color) 
    {
        if (typingBuffer == null) return;
        try {
            javax.swing.text.StyledDocument doc = typingBuffer.getStyledDocument();
            int length = doc.getLength();
            
            if (length > 0) {
                javax.swing.text.SimpleAttributeSet attr = new javax.swing.text.SimpleAttributeSet();
                javax.swing.text.StyleConstants.setForeground(attr, color);
                
                // Target the very last character only, leaving the rest of the string untouched
                doc.setCharacterAttributes(length - 1, 1, attr, false);
            }
        } catch (Exception ignored) {}
    }

    // ─────────────────────────────────────────────
    // LOGGING (WITH CLOUD MODE CONTROL)
    // ─────────────────────────────────────────────

    public void cacheChatData(String text) 
    {
        if (text == null || text.isEmpty()) return;

        if (state.isCloudModeActive) return;

        pendingLogs.add(text + "\n");
    }

    public void saveSession() 
    {
        if (state.isCloudModeActive) 
        {
            pendingLogs.clear();
            return;
        }

        if (pendingLogs.isEmpty()) return;

        File logFile = getSessionLogFile(state.currentSession);

        try {
            logFile.getParentFile().mkdirs();

            for (String entry : pendingLogs) 
            {
                Files.write(
                        logFile.toPath(),
                        entry.getBytes(),
                        StandardOpenOption.CREATE,
                        StandardOpenOption.APPEND
                );
            }

            pendingLogs.clear();

        } 
        catch (IOException e) 
        {
            appendError("SESSION SAVE FAILED: " + e.getMessage());
        }
    }

    public void loadSession(int sessionId) 
    {
        saveSession();

        state.currentSession = sessionId;

        if (state.isCloudModeActive) 
        {
            state.isCloudModeActive = false;
            clearChat();
        }

        File logFile = getSessionLogFile(sessionId);

        if (!logFile.exists()) 
        {
            clearChat();
            appendSystem("SESSION INIT: FN" + sessionId);
            return;
        }

        try 
        {
            List<String> lines = Files.readAllLines(logFile.toPath());
            clearChat();
            
            StringBuilder sb = new StringBuilder();
            for (String line : lines) {
                sb.append(line.replace("&", "&amp;")
                              .replace("<", "&lt;")
                              .replace(">", "&gt;"))
                  .append("<br>");
            }
            appendHtml(sb.toString());

        } 
        catch (IOException e) 
        {
            appendError("LOAD FAILED");
        }
    }

    public File getSessionLogFile(int sessionId) 
    {
        File sessionDir = state.sessionDirectories.get(sessionId);

        if (sessionDir == null) 
        {
            sessionDir = new File(state.fnBaseDirectory, "fn" + sessionId);
        }

        return new File(sessionDir, "convodata.txt");
    }

    public void flushPendingLogsIfNeeded() 
    {
        if (!state.isCloudModeActive && !pendingLogs.isEmpty()) 
        {
            saveSession();
        }
    }

    // ─────────────────────────────────────────────
    // IMAGE MANIFEST SUPPORT
    // ─────────────────────────────────────────────

    public void logManifestImage(String fileName) 
    {
        if (fileName == null) return;

        state.sessionImagePaths.add(fileName);

        appendHtml("MANIFEST_IMAGE: <a href='image:" + fileName + "'>[" + fileName + "]</a><br>");

        if (!state.isCloudModeActive) 
        {
            pendingLogs.add("MANIFEST_IMAGE: " + fileName + "\n");
        }
    }

    // ─────────────────────────────────────────────
    // SESSION LOGGING
    // ─────────────────────────────────────────────

    public void writeToSessionLog(int sessionId, boolean isScript, String text) 
    {
        if (state.isCloudModeActive || text == null) return;

        File logFile = getSessionLogFile(sessionId);

        try 
        {
            logFile.getParentFile().mkdirs();
            Files.write(
                logFile.toPath(),
                text.getBytes(),
                StandardOpenOption.CREATE,
                StandardOpenOption.APPEND
            );
        } 
        catch (IOException ignored) {}
    }

    public void logUserAiInput(String text) 
    {
        String logStr = state.aiSetup
                ? "#AI> USER> " + text + "\n"
                : text + "\n";
        appendRaw(logStr);
        writeToSessionLog(state.currentSession, false, logStr);
    }

    public void logProcessInput(SessionProcess sp, String text) 
    {
        String displayStr = state.isSudoEnabled && text.equals(state.cachedSudoPassword)
                ? "********"
                : text;

        String logStr = "> " + displayStr + "\n";
        appendRaw(logStr);
        writeToSessionLog(state.currentSession, sp != null && sp.isScript, logStr);
    }

    public void logApiChat(int sessionId, String chat) 
    {
        String line = "GODDESS> " + chat + "\n";

        if (state.currentSession == sessionId) 
        {
            appendRaw(line);
        }

        writeToSessionLog(sessionId, false, line);
    }

    public void logApiStdout(int sessionId, String line) 
    {
        String out = "API_STDOUT> " + line + "\n";

        if (state.currentSession == sessionId) 
        {
            int id = rawDataCounter++;
            rawDataCache.put(String.valueOf(id), line);
            tagLabelCache.put(String.valueOf(id), "[rawdat]");
            appendHtml("<div id='raw_" + id + "'><a href='rawdat:" + id + "'>[rawdat]</a></div>");
        }

        writeToSessionLog(sessionId, false, out);
    }

    public void logUnknownApiTag(int sessionId, String line) 
    {
        String out = "API_TAG_UNKNOWN> " + line + "\n";

        if (state.currentSession == sessionId) 
        {
            int id = rawDataCounter++;
            rawDataCache.put(String.valueOf(id), line);
            tagLabelCache.put(String.valueOf(id), "[rawdat_unknown]");
            appendHtml("<div id='raw_" + id + "'><a href='rawdat:" + id + "'>[rawdat_unknown]</a></div>");
        }

        writeToSessionLog(sessionId, false, out);
    }
}
