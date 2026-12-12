package debug;

/*
 * FeedbackApp.java
 *
 * Standalone, local-only GoddessMatrix debug/feedback utility.
 *
 * It reads debug/recent-scenes.tsv, lets the user choose a recent scene, mark
 * it as a bug or feature idea, review/edit notes and optional attachment paths,
 * and writes a report under debug/reports/.  It does not transmit anything.
 */

import javax.swing.*;
import java.awt.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.time.Instant;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.*;
import java.util.List;

public class FeedbackApp
{
    private static final DateTimeFormatter STAMP =
        DateTimeFormatter.ofPattern("yyyyMMdd-HHmmss").withZone(ZoneOffset.UTC);

    public static void main(String[] args)
    {
        File root = args.length > 0 ? new File(args[0]) : new File(System.getProperty("user.dir"));
        launch(root);
    }

    public static void launch(File goddessRoot)
    {
        SwingUtilities.invokeLater(() -> new FeedbackApp().show(goddessRoot));
    }

    private void show(File root)
    {
        File debugDir = new File(root, "debug");
        debugDir.mkdirs();
        File ring = new File(debugDir, "recent-scenes.tsv");
        File reports = new File(debugDir, "reports");
        reports.mkdirs();

        JFrame frame = new JFrame("GoddessMatrix Debug / Feedback");
        frame.setDefaultCloseOperation(WindowConstants.DISPOSE_ON_CLOSE);
        frame.setSize(760, 520);
        frame.setLocationRelativeTo(null);

        DefaultListModel<String> model = new DefaultListModel<>();
        List<String> raw = readLines(ring);
        for (int i = raw.size() - 1; i >= 0; i--)
            model.addElement(describe(raw.get(i)));

        JList<String> scenes = new JList<>(model);
        scenes.setSelectionMode(ListSelectionModel.SINGLE_SELECTION);
        if (!model.isEmpty()) scenes.setSelectedIndex(0);

        JComboBox<String> kind = new JComboBox<>(new String[]{"bug", "feature idea"});
        JTextArea notes = new JTextArea(10, 50);
        notes.setLineWrap(true);
        notes.setWrapStyleWord(true);
        JTextArea attachments = new JTextArea(4, 50);
        attachments.setLineWrap(true);
        attachments.setWrapStyleWord(true);

        JButton addAttachment = new JButton("Add attachment path");
        addAttachment.addActionListener(e -> {
            JFileChooser fc = new JFileChooser(root);
            fc.setFileSelectionMode(JFileChooser.FILES_AND_DIRECTORIES);
            if (fc.showOpenDialog(frame) == JFileChooser.APPROVE_OPTION) {
                if (!attachments.getText().isBlank()) attachments.append("\n");
                attachments.append(fc.getSelectedFile().getAbsolutePath());
            }
        });

        JButton save = new JButton("Save Local Report");
        JLabel status = new JLabel("No network submission is performed.");
        save.addActionListener(e -> {
            int shown = scenes.getSelectedIndex();
            int rawIndex = shown < 0 ? -1 : raw.size() - 1 - shown;
            String scene = rawIndex >= 0 && rawIndex < raw.size() ? raw.get(rawIndex) : "(no scene selected)";
            File out = new File(reports,
                    STAMP.format(Instant.now()) + "-" + kind.getSelectedItem().toString().replace(' ','-') + ".txt");
            String body =
                "Type=" + kind.getSelectedItem() + "\n"
              + "Created=" + Instant.now() + "\n"
              + "Scene=" + scene + "\n\n"
              + "Notes:\n" + notes.getText() + "\n\n"
              + "AttachmentPaths:\n" + attachments.getText() + "\n";
            try {
                Files.writeString(out.toPath(), body, StandardCharsets.UTF_8,
                    StandardOpenOption.CREATE_NEW);
                status.setText("Saved: " + out.getAbsolutePath());
            } catch (IOException ex) {
                status.setText("Save failed: " + ex.getMessage());
            }
        });

        JPanel right = new JPanel();
        right.setLayout(new BoxLayout(right, BoxLayout.Y_AXIS));
        right.add(new JLabel("Report type"));
        right.add(kind);
        right.add(Box.createVerticalStrut(8));
        right.add(new JLabel("Review / edit notes"));
        right.add(new JScrollPane(notes));
        right.add(Box.createVerticalStrut(8));
        right.add(new JLabel("Attachments (local paths; review before sharing)"));
        right.add(new JScrollPane(attachments));
        right.add(addAttachment);
        right.add(Box.createVerticalStrut(8));
        right.add(save);
        right.add(status);

        JSplitPane split = new JSplitPane(JSplitPane.HORIZONTAL_SPLIT,
                new JScrollPane(scenes), right);
        split.setDividerLocation(290);
        frame.setContentPane(split);
        frame.setVisible(true);
    }

    private static List<String> readLines(File f)
    {
        try {
            if (f.isFile()) return Files.readAllLines(f.toPath(), StandardCharsets.UTF_8);
        } catch (IOException ignored) {}
        return new ArrayList<>();
    }

    private static String describe(String raw)
    {
        String[] p = raw.split("\\t", -1);
        if (p.length < 6) return raw;
        String when;
        try { when = Instant.ofEpochMilli(Long.parseLong(p[0])).toString(); }
        catch (Exception e) { when = p[0]; }
        return when + " | " + p[1] + " | A " + p[2] + " L " + p[3]
             + " | entities " + p[5];
    }
}
