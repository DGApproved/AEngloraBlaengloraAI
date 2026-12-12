package modular.game;

import java.io.File;

/* Bridges unresolved Python entropy into the embodied game economy without
 * consuming or deleting trash.xtx. Only newly-added bytes create rawNoise. */
public class EntropyResourceBridge
{
    private final File trash;
    private long observedBytes = -1L;
    private long nextPollMs = 0L;

    public EntropyResourceBridge(File gameDir)
    {
        File modular = gameDir == null ? null : gameDir.getParentFile();
        File noq = modular == null ? null : modular.getParentFile();
        trash = noq == null ? null : new File(noq, "data/memory/trash.xtx");
    }

    public void poll(WorldState world)
    {
        if (world == null || trash == null) return;
        long now = System.currentTimeMillis();
        if (now < nextPollMs) return;
        nextPollMs = now + 1000L;
        long size = trash.isFile() ? trash.length() : 0L;
        if (observedBytes < 0L) { observedBytes = size; return; }
        long delta = Math.max(0L, size - observedBytes);
        observedBytes = size;
        if (delta > 0L)
            world.rawNoise += Math.min(10f, delta / 256.0f);
    }
}
