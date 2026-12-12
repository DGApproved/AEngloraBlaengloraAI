package system;

/*
 * LearningConfiguration.java
 *
 * ChatHistory Learning Configuration (gear in the upper-right of ChatHistory).
 *
 * AutoKernel(69)-AbacusAI / GoddessMatrix v14.46-AbacusAI:
 *   Implements roadmap item 2 ("Implement the Learning Configuration gear in
 *   ChatHistory").  Source of requirements: the user's "To Do List.txt"
 *   roadmap, item 2.  No external code was copied; Swing/Properties/SHA-256
 *   usage follows the standard JDK API documentation
 *   (https://docs.oracle.com/en/java/javase/17/docs/api/).
 *
 * What this file does:
 *   - Holds the learning settings listed in roadmap item 2, each with a
 *     state-aware tooltip describing what its CURRENT value means.
 *   - Separates TRAINING-changing settings (alter what Train/ReTrain produces)
 *     from ROUTING-only settings (alter storage/attribution/routing, applied
 *     immediately without retraining).
 *   - Fingerprints only the training-changing settings (SHA-256) and stores the
 *     fingerprint recorded for every registered model when it was (re)trained.
 *   - Shows which models currently match the configuration, marks models that
 *     were trained under an older/different configuration, and lets the user
 *     choose the Default (1) model.  Several models may share one configuration.
 *   - Persists everything in <GoddessMatrix root>/learning/learning_configuration.properties
 *     so it survives restarts.
 *
 * What this file does NOT do (left for later revisions, see changelog):
 *   - It does not itself run Train/ReTrain or change model weights.  "Record
 *     Train/ReTrain" only records that the user retrained a model under the
 *     current configuration.  The AItech training scripts do not yet read
 *     these settings.
 *     AutoKernel(70)-AbacusAI / v14.47-AbacusAI: the AItech Llama trainer now
 *     reads this file and writes model.<checkpoint folder>.hash/.trained after
 *     each run; the optional key root.tolerance (no GUI control yet) sets its
 *     ROOT validation tolerance.  The GPT21 knowledge-engine trainer does not.
 *     AutoKernel(71)-AbacusAI / v14.48-AbacusAI: root.tolerance is now a gear
 *     control, joined by self.knowledge, weight.scale, mode.nested, book.depth
 *     and book.max_depth (Darek: open design questions become user toggles).
 *     Both AItech trainers (Llama and GPT21) read them.  Adding these
 *     training settings changes the fingerprint, so models trained before
 *     v14.48 show "[older/different config]" until retrained.
 */

import javax.swing.*;
import java.awt.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import java.util.List;

public final class LearningConfiguration
{
    // key, label, training-changing?, default value, values...
    private static final String[][] SETTINGS = {
        {"root.preserve",        "Preserve architectural-root semantics", "T", "On", "On", "Off"},
        {"root.strength",        "Root reinforcement strength",           "T", "Medium", "Off", "Low", "Medium", "High"},
        {"root.validation",      "Root regression validation",            "T", "Warn", "Off", "Warn", "Rollback"},
        {"weight.semantic",      "Semantic-learning weight",              "T", "50", "0", "25", "50", "75", "100"},
        {"weight.expression",    "Expression-learning weight",            "T", "25", "0", "25", "50", "75", "100"},
        {"weight.experience",    "Game/experience-learning weight",       "T", "25", "0", "25", "50", "75", "100"},
        {"weight.reference",     "Reference-learning weight",             "T", "25", "0", "25", "50", "75", "100"},
        {"mode.book",            "Book/document interpretation mode",     "T", "Derived maps", "Off", "Reference only", "Derived maps", "Full text"},
        {"mode.project",         "External-project interpretation mode",  "T", "Reference only", "Off", "Reference only", "Derived maps"},
        {"mode.external_ai",     "External-AI learning mode",             "T", "Accepted Results", "Off", "Accepted Results", "Successful Experiences", "All Consultations"},
        // AutoKernel(71)-AbacusAI: Darek's answers to the v70 questions — open
        // design choices become user toggles ("add it to a configuration file so
        // the user can toggle either mode as they see fit").  Defaults keep the
        // v70 trainer behaviour except self.knowledge, which Darek asked for.
        {"self.knowledge",       "Self-knowledge: train AutoKernel.sh first (ROOT)", "T", "On", "On", "Off"},
        {"root.tolerance",       "Root regression tolerance (relative loss rise)",   "T", "0.10", "0.05", "0.10", "0.20", "0.50"},
        {"weight.scale",         "Weight scale (percent per training repetition)",   "T", "25", "10", "25", "50", "100"},
        {"mode.nested",          "Nested projects (.git/LICENSE/Makefile folders)",  "T", "Reference only", "Off", "Reference only", "Own code"},
        {"book.depth",           "Book map depth",                                   "T", "Grow on retrain", "Fixed", "Grow on retrain"},
        {"book.max_depth",       "Book map maximum depth",                           "T", "5", "1", "2", "3", "4", "5"},
        {"keep.provenance",      "Provenance preservation",               "R", "Full", "Full", "Compact"},
        {"keep.prompts",         "Prompt preservation",                   "R", "Keep", "Keep", "Hash only", "Off"},
        {"attribution",          "Attribution behavior",                  "R", "When required", "Always", "When required", "On request"},
    };

    private final File file;
    private final Properties props = new Properties();

    public LearningConfiguration(File rootDir)
    {
        File base = rootDir != null ? rootDir : new File(System.getProperty("user.dir"));
        this.file = new File(new File(base, "learning"), "learning_configuration.properties");
        load();
    }

    // ── persistence ───────────────────────────────────────────────────────────
    private void load()
    {
        for (String[] s : SETTINGS) props.setProperty(s[0], s[3]);
        if (!file.isFile()) return;
        try (Reader r = new InputStreamReader(new FileInputStream(file), StandardCharsets.UTF_8)) {
            props.load(r);
        } catch (IOException ignored) {}
    }

    public synchronized void save()
    {
        try {
            File dir = file.getParentFile();
            if (dir != null) dir.mkdirs();
            try (Writer w = new OutputStreamWriter(new FileOutputStream(file), StandardCharsets.UTF_8)) {
                props.store(w, "GoddessMatrix Learning Configuration (AutoKernel(69)-AbacusAI)");
            }
        } catch (IOException ignored) {}
    }

    public String get(String key) { return props.getProperty(key, ""); }

    public void set(String key, String value) { props.setProperty(key, value == null ? "" : value); }

    // ── fingerprint: training-changing settings only ──────────────────────────
    public String fingerprint()
    {
        StringBuilder sb = new StringBuilder();
        for (String[] s : SETTINGS) if ("T".equals(s[2])) sb.append(s[0]).append('=').append(get(s[0])).append('\n');
        try {
            byte[] d = MessageDigest.getInstance("SHA-256").digest(sb.toString().getBytes(StandardCharsets.UTF_8));
            StringBuilder hex = new StringBuilder();
            for (int i = 0; i < 8; i++) hex.append(String.format("%02x", d[i]));
            return hex.toString();
        } catch (Exception e) {
            return Integer.toHexString(sb.toString().hashCode());
        }
    }

    // ── model registry ────────────────────────────────────────────────────────
    public List<String> models()
    {
        List<String> out = new ArrayList<>();
        for (String m : get("models").split("\\|")) if (!m.isBlank()) out.add(m.trim());
        return out;
    }

    public void registerModel(String name)
    {
        if (name == null || name.isBlank()) return;
        String n = name.trim().replace('|', '/');
        List<String> m = models();
        if (!m.contains(n)) { m.add(n); set("models", String.join("|", m)); }
        if (get("default.model").isBlank()) set("default.model", n);
    }

    public String defaultModel() { return get("default.model"); }

    public void setDefaultModel(String name) { if (name != null) set("default.model", name); }

    public String modelHash(String model) { return get("model." + model + ".hash"); }

    /** Records that the model was trained/retrained under the current configuration. */
    public void recordTraining(String model)
    {
        if (model == null || model.isBlank()) return;
        registerModel(model);
        set("model." + model + ".hash", fingerprint());
        set("model." + model + ".trained", String.valueOf(System.currentTimeMillis()));
    }

    public boolean usesCurrent(String model) { return fingerprint().equals(modelHash(model)); }

    /** True when the Default (1) model (or, without one, any model) was trained under another configuration. */
    public boolean changesDetected()
    {
        String d = defaultModel();
        if (!d.isBlank()) return !usesCurrent(d);
        for (String m : models()) if (!usesCurrent(m)) return true;
        return false;
    }

    /** Label used by Game/ChatHistory to show which model produced a response. */
    public static String defaultModelLabel(File rootDir)
    {
        try {
            String d = new LearningConfiguration(rootDir).defaultModel();
            return d.isBlank() ? "" : d;
        } catch (Exception e) {
            return "";
        }
    }

    // ── state-aware descriptions ──────────────────────────────────────────────
    public static String describe(String key, String v)
    {
        switch (key) {
            case "root.preserve":
                return "On".equals(v) ? "Protected ROOT architectural meanings cannot be silently redefined by peripheral/reference data."
                                      : "ROOT meanings are trained like any other data and may drift.";
            case "root.strength":
                return "Off".equals(v) ? "No ROOT examples are mixed back into peripheral training runs."
                     : v + " amount of ROOT examples are mixed into peripheral training to reduce drift.";
            case "root.validation":
                return "Off".equals(v) ? "No ROOT regression check is run around training."
                     : "Warn".equals(v) ? "ROOT validation runs before/after training and warns when it regresses."
                     : "ROOT validation runs before/after training; regression beyond tolerance offers rollback to the checkpoint.";
            case "weight.semantic":   return "Semantic pass (input -> intent/state/relationships) weight: " + v + "%.";
            case "weight.expression": return "Expression pass (verified state -> language) weight: " + v + "%.";
            case "weight.experience": return "Game/simulation/user-grounded EXPERIENCE weight: " + v + "%.";
            case "weight.reference":  return "REFERENCE material (books, projects, external AIs, docs) weight: " + v + "%.";
            case "mode.book":
                return "Off".equals(v) ? "Books/documents are ignored for training."
                     : "Reference only".equals(v) ? "Books/documents may be consulted but never trained."
                     : "Derived maps".equals(v) ? "Only derived maps/relationships from books are trained, with provenance."
                     : "Full text of permitted books is trained (license/permission still checked).";
            case "mode.project":
                return "Off".equals(v) ? "External projects are ignored."
                     : "Reference only".equals(v) ? "External projects stay REFERENCE_ONLY / no-copy advisory context."
                     : "Derived symbol/relationship maps from external projects are trained, with provenance.";
            case "mode.external_ai":
                return "Off".equals(v) ? "External-AI consultations are never learned from (provenance is still kept)."
                     : "Accepted Results".equals(v) ? "Only consultation results the user accepted become learning material (recommended)."
                     : "Successful Experiences".equals(v) ? "Consultation results that produced successful experiences become learning material."
                     : "Every consultation becomes learning material.";
            // AutoKernel(71)-AbacusAI: descriptions for the new toggles.
            case "self.knowledge":
                return "On".equals(v) ? "AutoKernel.sh (the system's own source and comments) is trained first, as ROOT, so the model knows itself first."
                                      : "AutoKernel.sh is not added to training; only session.noq material is used.";
            case "root.tolerance":
                return "ROOT validation accepts up to " + v + " relative rise in ROOT loss before warning/rollback.";
            case "weight.scale":
                return "Each " + v + "% of a layer weight adds one training repetition (0% withholds the layer).";
            case "mode.nested":
                return "Off".equals(v) ? "Nested projects are skipped entirely (no structural record either)."
                     : "Reference only".equals(v) ? "Nested projects are REFERENCE: bodies withheld, structure recorded (mode.project applies)."
                     : "Nested projects are treated as your own code and trained as EXPERIENCE content.";
            case "book.depth":
                return "Fixed".equals(v) ? "Book/txt maps stay at depth 1 (outline + key terms)."
                     : "Each Train/ReTrain (or new interaction mentioning a book's terms) deepens its derived maps by one level, up to the maximum depth.";
            case "book.max_depth":
                return "Derived maps grow up to depth " + v + " (1 outline/terms, 2 term relations, 3 definitions, 4 cross-source links, 5 interaction links).";
            case "keep.provenance":
                return "Full".equals(v) ? "Full provenance chains are stored for every artifact."
                                        : "Compact provenance (IDs/creator/provider/license) is stored; provenance is never erased.";
            case "keep.prompts":
                return "Keep".equals(v) ? "Prompts are stored alongside provenance."
                     : "Hash only".equals(v) ? "Only prompt hashes/IDs are stored." : "Prompts are not stored; fresh prompts are used each time.";
            case "attribution":
                return "Always".equals(v) ? "Creator/provider attribution is always shown."
                     : "When required".equals(v) ? "Attribution is shown when a license or provider requires it."
                     : "Attribution is shown when the user asks (show sources / show derivation).";
            default: return v;
        }
    }

    public String summary()
    {
        StringBuilder sb = new StringBuilder();
        sb.append("ROOT is ").append("On".equals(get("root.preserve")) ? "protected" : "NOT protected")
          .append(", reinforcement ").append(get("root.strength").toLowerCase(Locale.ROOT))
          .append(", validation ").append(get("root.validation").toLowerCase(Locale.ROOT)).append(". ");
        sb.append("Weights: semantic ").append(get("weight.semantic")).append("%, expression ").append(get("weight.expression"))
          .append("%, experience ").append(get("weight.experience")).append("%, reference ").append(get("weight.reference")).append("%. ");
        sb.append("Books: ").append(get("mode.book")).append("; projects: ").append(get("mode.project"))
          .append("; external AI: ").append(get("mode.external_ai")).append(". ");
        // AutoKernel(71)-AbacusAI: new toggles in the summary.
        sb.append("Self-knowledge ").append(get("self.knowledge")).append("; ROOT tolerance ").append(get("root.tolerance"))
          .append("; weight scale ").append(get("weight.scale")).append("% per repetition; nested projects: ")
          .append(get("mode.nested")).append("; book maps: ").append(get("book.depth")).append(" (max depth ")
          .append(get("book.max_depth")).append("). ");
        sb.append("Routing-only (no retrain needed): provenance ").append(get("keep.provenance"))
          .append(", prompts ").append(get("keep.prompts")).append(", attribution ").append(get("attribution")).append('.');
        return sb.toString();
    }

    // ── dialog opened from the ChatHistory gear ───────────────────────────────
    public static void showDialog(Component parent, File rootDir)
    {
        LearningConfiguration cfg = new LearningConfiguration(rootDir);
        Window owner = parent == null ? null : SwingUtilities.getWindowAncestor(parent);
        JDialog d = new JDialog(owner, "Learning Configuration", Dialog.ModalityType.MODELESS);
        JPanel grid = new JPanel(new GridBagLayout());
        GridBagConstraints c = new GridBagConstraints();
        c.insets = new Insets(2, 4, 2, 4); c.anchor = GridBagConstraints.WEST; c.fill = GridBagConstraints.HORIZONTAL;

        JTextArea summary = new JTextArea(4, 48);
        summary.setEditable(false); summary.setLineWrap(true); summary.setWrapStyleWord(true);
        JLabel status = new JLabel(" ");            // non-clickable status
        JLabel fp = new JLabel(" ");
        JLabel using = new JLabel(" ");
        JComboBox<String> modelBox = new JComboBox<>();

        Runnable refresh = () -> {
            summary.setText(cfg.summary());
            fp.setText("Configuration fingerprint: " + cfg.fingerprint());
            status.setText(cfg.changesDetected()
                ? "Changes detected — Train/ReTrain required to implement changes."
                : "Models match the current training configuration.");
            List<String> cur = new ArrayList<>();
            for (String m : cfg.models()) if (cfg.usesCurrent(m)) cur.add(m);
            using.setText("Models using this configuration: " + (cur.isEmpty() ? "none" : String.join(", ", cur)));
            Object sel = modelBox.getSelectedItem();
            modelBox.removeAllItems();
            for (String m : cfg.models()) {
                String tag = (m.equals(cfg.defaultModel()) ? "Default (1) " : "")
                           + (cfg.modelHash(m).isBlank() ? "[untrained here]" : cfg.usesCurrent(m) ? "" : "[older/different config]");
                modelBox.addItem(m + (tag.isBlank() ? "" : "  — " + tag.trim()));
            }
            if (sel != null) for (int i = 0; i < modelBox.getItemCount(); i++)
                if (modelBox.getItemAt(i).startsWith(String.valueOf(sel).split("  — ")[0])) modelBox.setSelectedIndex(i);
        };

        int row = 0;
        for (String[] s : SETTINGS) {
            String key = s[0];
            JComboBox<String> box = new JComboBox<>(Arrays.copyOfRange(s, 4, s.length));
            box.setSelectedItem(cfg.get(key));
            box.setToolTipText(describe(key, cfg.get(key)));
            JLabel lbl = new JLabel(s[1] + ("T".equals(s[2]) ? "  [training]" : "  [routing]"));
            lbl.setToolTipText("T".equals(s[2]) ? "Training-changing: takes effect after Train/ReTrain."
                                                : "Routing-only: takes effect immediately; no retraining needed.");
            box.addActionListener(e -> {
                String v = String.valueOf(box.getSelectedItem());
                cfg.set(key, v); cfg.save();
                box.setToolTipText(describe(key, v));
                refresh.run();
            });
            c.gridx = 0; c.gridy = row; c.weightx = 0; grid.add(lbl, c);
            c.gridx = 1; c.weightx = 1; grid.add(box, c);
            row++;
        }

        JButton add = new JButton("Register model…");
        add.addActionListener(e -> {
            String n = JOptionPane.showInputDialog(d, "Model name (as shown by AItech):");
            if (n != null && !n.isBlank()) { cfg.registerModel(n); cfg.save(); refresh.run(); }
        });
        JButton def = new JButton("Set Default (1)");
        def.addActionListener(e -> {
            Object sel = modelBox.getSelectedItem();
            if (sel != null) { cfg.setDefaultModel(String.valueOf(sel).split("  — ")[0]); cfg.save(); refresh.run(); }
        });
        JButton trained = new JButton("Record Train/ReTrain");
        trained.setToolTipText("Records that the selected model was trained/retrained under the current configuration.");
        trained.addActionListener(e -> {
            Object sel = modelBox.getSelectedItem();
            if (sel != null) { cfg.recordTraining(String.valueOf(sel).split("  — ")[0]); cfg.save(); refresh.run(); }
        });
        JPanel models = new JPanel(new FlowLayout(FlowLayout.LEFT));
        models.add(new JLabel("Model:")); models.add(modelBox); models.add(def); models.add(trained); models.add(add);

        JPanel south = new JPanel();
        south.setLayout(new BoxLayout(south, BoxLayout.Y_AXIS));
        south.add(models); south.add(using); south.add(fp); south.add(status);
        south.add(new JScrollPane(summary));

        d.getContentPane().setLayout(new BorderLayout());
        d.getContentPane().add(new JScrollPane(grid), BorderLayout.CENTER);
        d.getContentPane().add(south, BorderLayout.SOUTH);
        refresh.run();
        d.pack();
        d.setLocationRelativeTo(parent);
        d.setVisible(true);
    }
}
