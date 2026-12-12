package modular.game;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.TimeUnit;

/*
 * SystemTemperatureMonitor.java
 *
 * Executes the inspectable system_temperature.code plugin at a deliberately
 * slow cadence.  The plugin is observation-only and may truthfully report that
 * no readable host thermal sensor exists.  Missing telemetry is not an error.
 */
public class SystemTemperatureMonitor
{
    private final File plugin;
    private long nextPollMs = 0L;
    private static final long POLL_MS = 3000L;

    public SystemTemperatureMonitor(File gameDir)
    {
        File modular = gameDir == null ? null : gameDir.getParentFile();
        File noq = modular == null ? null : modular.getParentFile();
        plugin = noq == null ? null : new File(noq, "data/plugins/tools/system_temperature.code");
    }

    public void poll(WorldState world)
    {
        if (world == null) return;
        long now = System.currentTimeMillis();
        if (now < nextPollMs) return;
        nextPollMs = now + POLL_MS;

        if (plugin == null || !plugin.isFile())
        {
            world.systemTemperatureAvailable = false;
            world.systemTemperatureSource = "plugin-missing";
            return;
        }

        Process proc = null;
        try
        {
            ProcessBuilder pb = new ProcessBuilder(plugin.getAbsolutePath(), "--machine");
            pb.redirectErrorStream(true);
            proc = pb.start();
            if (!proc.waitFor(2500, TimeUnit.MILLISECONDS))
            {
                proc.destroyForcibly();
                world.systemTemperatureAvailable = false;
                world.systemTemperatureSource = "plugin-timeout";
                return;
            }
            String line;
            try (BufferedReader br = new BufferedReader(new InputStreamReader(proc.getInputStream(), StandardCharsets.UTF_8)))
            { line = br.readLine(); }
            if (line == null) return;
            boolean available = false;
            float temp = Float.NaN;
            String source = "unknown";
            long sampled = now;
            for (String token : line.split("\\|"))
            {
                int eq = token.indexOf('=');
                if (eq < 0) continue;
                String k = token.substring(0, eq).trim();
                String v = token.substring(eq + 1).trim();
                if ("AVAILABLE".equals(k)) available = "1".equals(v);
                else if ("TEMP_C".equals(k) && !v.isEmpty())
                    try { temp = Float.parseFloat(v); } catch (Exception ignored) {}
                else if ("SOURCE".equals(k)) source = v;
                else if ("SAMPLED_MS".equals(k))
                    try { sampled = Long.parseLong(v); } catch (Exception ignored) {}
            }
            world.systemTemperatureAvailable = available && !Float.isNaN(temp);
            world.systemTemperatureC = temp;
            world.systemTemperatureSource = source;
            world.systemTemperatureSampledMs = sampled;
        }
        catch (Exception e)
        {
            world.systemTemperatureAvailable = false;
            world.systemTemperatureSource = "plugin-error";
        }
        finally
        {
            if (proc != null && proc.isAlive()) proc.destroyForcibly();
        }
    }
}
