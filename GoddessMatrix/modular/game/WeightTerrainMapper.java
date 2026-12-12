package modular.game;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.*;

/* Best-effort visualization bridge. weights.txt remains authoritative; this
 * class only projects its settled/growing state onto TerrainSphere metadata. */
public class WeightTerrainMapper
{
    private final File weights;
    private long lastModified = -1L;

    public WeightTerrainMapper(File gameDir)
    {
        File modular = gameDir == null ? null : gameDir.getParentFile();
        File noq = modular == null ? null : modular.getParentFile();
        weights = noq == null ? null : new File(noq, "data/memory/weights.txt");
    }

    public void poll(WorldState world)
    {
        if (world == null || weights == null || !weights.isFile()) return;
        long mt = weights.lastModified();
        if (mt == lastModified) return;
        lastModified = mt;
        List<String> lines;
        try { lines = Files.readAllLines(weights.toPath(), StandardCharsets.UTF_8); }
        catch (Exception e) { return; }

        for (WorldState.SystemPlanet p : world.planets)
        {
            if (p == null) continue;
            for (WorldState.TerrainSphere ts : p.terrain)
            {
                String base = ts.sourceFile == null ? "" : new File(ts.sourceFile).getName();
                if (base.isEmpty()) continue;
                boolean settled = false;
                float strongest = 0f;
                for (String line : lines)
                {
                    if (!line.contains(base)) continue;
                    if (line.contains("<computed>")) settled = true;
                    for (String tok : line.trim().split("\\s+"))
                    {
                        try { strongest = Math.max(strongest, Math.abs(Float.parseFloat(tok))); }
                        catch (Exception ignored) {}
                    }
                }
                ts.computedSettled = settled;
                ts.cognitiveWeight = Math.min(1f, strongest);
                if (settled) ts.materialType = WorldState.MAT_BEDROCK;
                else if (ts.cognitiveWeight > 0.35f) ts.materialType = WorldState.MAT_CRAFTED_BLUE;
            }
        }
    }
}
