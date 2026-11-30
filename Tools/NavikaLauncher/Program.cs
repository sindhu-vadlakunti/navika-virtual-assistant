using System.Diagnostics;
using System.Net.Http;
using System.Text.Json;
using System.Windows.Forms;
using Microsoft.Win32;

internal static class Program
{
    private const string ModelName = "qwen2.5-14b-radar:latest";
    private const string BackendUrl = "http://127.0.0.1:8030";
    private const string OllamaUrl = "http://127.0.0.1:11434";
    private static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(5) };

    private static int Main()
    {
        var root = AppContext.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar);
        var executableName = Path.GetFileNameWithoutExtension(Environment.ProcessPath ?? string.Empty);

        return executableName.Contains("Stop", StringComparison.OrdinalIgnoreCase)
            ? Stop(root)
            : Start(root);
    }

    private static int Start(string root)
    {
        var devTimePassword = ResolveDevTimePasswordSetting();
        // The backend can take minutes to become reachable at all on a
        // heavy first boot (see BackendIsHealthy's five-minute wait below),
        // and it can't serve so much as its own splash page until then --
        // its embedding/RAG/TTS models load at Python import time, before
        // the HTTP port ever opens. Without this, that whole wait was a
        // blank stretch with no window and no browser tab: nothing to look
        // at until either it failed or a browser suddenly appeared already
        // logged in. SplashServer is a tiny, instant, same-look-as-the-site
        // loading page this launcher can show *immediately*, independent of
        // the real backend, so the user sees continuous progress the whole
        // time instead of a dead gap.
        SplashServer? splash = null;
        try
        {
            var python = Path.Combine(root, ".venv", "Scripts", "python.exe");
            var modelDirectory = Path.Combine(root, "media", "ollama_models");
            var ollama = FindOllama();

            if (!File.Exists(python))
                return Fail($"Python 3.13 environment not found:\n\n{python}\n\n"
                    + "If you copied this folder from another PC, .venv cannot travel with it.\n"
                    + "Double-click Setup_NAVIKA.bat in this folder to rebuild it, then try again.");
            if (!Directory.Exists(modelDirectory))
                return Fail($"Bundled Ollama model directory not found:\n\n{modelDirectory}");
            if (ollama is null)
                return Fail("Ollama was not found. Install Ollama, then run this launcher again.");

            // A previous healthy NAVIKA instance is safe to reuse -- it's
            // already up, so there's nothing for a splash to cover.
            if (BackendIsHealthy())
            {
                OpenBrowser();
                return 0;
            }

            splash = SplashServer.TryStart(root, BackendUrl);
            if (splash is not null) OpenBrowser(splash.Url);

            StopTrackedProcesses(root);
            StopOllamaDesktopProcesses(ollama);

            splash?.SetStage("Starting the local AI engine (Ollama)...");
            var ollamaProcess = Process.Start(new ProcessStartInfo
            {
                FileName = ollama,
                Arguments = "serve",
                WorkingDirectory = root,
                UseShellExecute = false,
                CreateNoWindow = true,
                WindowStyle = ProcessWindowStyle.Hidden,
                Environment = { ["OLLAMA_MODELS"] = modelDirectory }
            });

            if (ollamaProcess is null || !WaitFor(OllamaHasBundledModel, TimeSpan.FromSeconds(60),
                    elapsed => splash?.SetStage($"Starting the local AI engine (Ollama)... ({FormatElapsed(elapsed)})")))
            {
                return FailWithSplash(splash, "Ollama did not become ready with the bundled model. Check that the model files are complete.");
            }

            splash?.SetStage("Starting the NAVIKA backend...");
            var backendProcess = Process.Start(new ProcessStartInfo
            {
                FileName = python,
                Arguments = "backend\\rag_server.py",
                WorkingDirectory = root,
                UseShellExecute = false,
                CreateNoWindow = true,
                WindowStyle = ProcessWindowStyle.Hidden,
                Environment =
                {
                    ["NAVIKA_OLLAMA_URL"] = OllamaUrl,
                    ["PYTHONUNBUFFERED"] = "1",
                    ["NAVIKA_DEV_TIME_PASSWORD"] = devTimePassword
                }
            });

            if (backendProcess is null)
                return FailWithSplash(splash, "The NAVIKA backend process could not be started.");

            SaveState(root, ollamaProcess.Id, backendProcess.Id);

            // Backend startup loads the embedding and TTS models, so allow several minutes.
            if (!WaitFor(BackendIsHealthy, TimeSpan.FromMinutes(5),
                    elapsed => splash?.SetStage($"Loading the knowledge base and AI models. This can take a few minutes on first boot... ({FormatElapsed(elapsed)})")))
            {
                return FailWithSplash(splash, "NAVIKA did not become ready within five minutes. Check media\\logs\\rag_server.log.");
            }

            if (splash is not null)
            {
                // The splash page's own poll (see SplashServer) picks this
                // up and redirects itself to the real app -- no second
                // browser tab needed here.
                splash.SetReady();
                Thread.Sleep(1500);
                splash.Stop();
            }
            else
            {
                OpenBrowser();
            }

            return 0;
        }
        catch (Exception error)
        {
            return FailWithSplash(splash, $"NAVIKA could not be started:\n\n{error.Message}");
        }
        finally
        {
            splash?.Stop();
        }
    }

    private static string ResolveDevTimePasswordSetting()
    {
        // Explorer may have started this launcher before a persistent user
        // environment change. Read that same single setting from HKCU as a
        // fallback, then pass a normalized value explicitly to Python.
        var configured = Environment.GetEnvironmentVariable("NAVIKA_DEV_TIME_PASSWORD");
        if (string.IsNullOrWhiteSpace(configured))
        {
            using var userEnvironment = Registry.CurrentUser.OpenSubKey("Environment");
            configured = userEnvironment?.GetValue("NAVIKA_DEV_TIME_PASSWORD")?.ToString();
        }

        return configured?.Trim().ToLowerInvariant() switch
        {
            "1" or "true" or "yes" or "on" => "1",
            _ => "0"
        };
    }

    private static int FailWithSplash(SplashServer? splash, string message)
    {
        if (splash is not null)
        {
            splash.SetError(message);
            Thread.Sleep(2500); // let the splash tab show the failure before it goes dark
        }
        return Fail(message);
    }

    private static int Stop(string root)
    {
        try
        {
            StopTrackedProcesses(root);
            var ollama = FindOllama();
            if (ollama is not null)
                StopOllamaDesktopProcesses(ollama);
            DeleteState();
            return 0;
        }
        catch (Exception error)
        {
            return Fail($"NAVIKA could not be stopped completely:\n\n{error.Message}");
        }
    }

    private static string? FindOllama()
    {
        var candidates = new[]
        {
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Ollama", "ollama.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Ollama", "ollama.exe"),
            "ollama.exe"
        };

        return candidates.FirstOrDefault(candidate =>
            candidate.Equals("ollama.exe", StringComparison.OrdinalIgnoreCase) || File.Exists(candidate));
    }

    private static bool OllamaHasBundledModel()
    {
        try
        {
            using var document = JsonDocument.Parse(Http.GetStringAsync($"{OllamaUrl}/api/tags").GetAwaiter().GetResult());
            return document.RootElement.TryGetProperty("models", out var models)
                && models.EnumerateArray().Any(model =>
                    model.TryGetProperty("name", out var name)
                    && string.Equals(name.GetString(), ModelName, StringComparison.OrdinalIgnoreCase));
        }
        catch
        {
            return false;
        }
    }

    private static bool BackendIsHealthy()
    {
        try
        {
            using var document = JsonDocument.Parse(Http.GetStringAsync($"{BackendUrl}/health").GetAwaiter().GetResult());
            return document.RootElement.TryGetProperty("status", out var status)
                && string.Equals(status.GetString(), "ok", StringComparison.OrdinalIgnoreCase);
        }
        catch
        {
            return false;
        }
    }

    // onTick fires roughly once a second with the elapsed wait so far, so a
    // caller can surface live progress (e.g. on the splash page) instead of
    // the wait being silent until it succeeds or times out.
    private static bool WaitFor(Func<bool> check, TimeSpan timeout, Action<TimeSpan>? onTick = null)
    {
        var start = DateTime.UtcNow;
        var deadline = start + timeout;
        while (DateTime.UtcNow < deadline)
        {
            if (check())
                return true;
            onTick?.Invoke(DateTime.UtcNow - start);
            Thread.Sleep(1000);
        }
        return check();
    }

    private static string FormatElapsed(TimeSpan elapsed) => $"{(int)elapsed.TotalMinutes}:{elapsed.Seconds:D2}";

    private static void OpenBrowser(string? url = null)
    {
        Process.Start(new ProcessStartInfo
        {
            FileName = url ?? BackendUrl,
            UseShellExecute = true
        });
    }

    private static void SaveState(string root, int ollamaPid, int backendPid)
    {
        Directory.CreateDirectory(StateDirectory());
        var state = new { Root = root, OllamaPid = ollamaPid, BackendPid = backendPid };
        File.WriteAllText(StatePath(), JsonSerializer.Serialize(state));
    }

    private static void StopTrackedProcesses(string root)
    {
        if (File.Exists(StatePath()))
        {
            try
            {
                using var document = JsonDocument.Parse(File.ReadAllText(StatePath()));
                if (document.RootElement.TryGetProperty("Root", out var savedRoot)
                    && string.Equals(savedRoot.GetString(), root, StringComparison.OrdinalIgnoreCase))
                {
                    foreach (var property in new[] { "BackendPid", "OllamaPid" })
                    {
                        if (document.RootElement.TryGetProperty(property, out var pid)
                            && pid.TryGetInt32(out var processId))
                            KillProcess(processId);
                    }
                }
            }
            catch
            {
                // The process-name/path fallback below still handles Ollama cleanup.
            }
        }

        var pythonPath = Path.GetFullPath(Path.Combine(root, ".venv", "Scripts", "python.exe"));
        foreach (var process in Process.GetProcessesByName("python"))
        {
            try
            {
                if (string.Equals(process.MainModule?.FileName, pythonPath, StringComparison.OrdinalIgnoreCase))
                    process.Kill(entireProcessTree: true);
            }
            catch
            {
                // Ignore a process that exits between enumeration and inspection.
            }
            finally
            {
                process.Dispose();
            }
        }
    }

    private static void StopOllamaDesktopProcesses(string ollamaPath)
    {
        var ollamaDirectory = Path.GetDirectoryName(Path.GetFullPath(ollamaPath));
        if (string.IsNullOrWhiteSpace(ollamaDirectory))
            return;

        foreach (var processName in new[] { "ollama", "ollama app" })
        {
            foreach (var process in Process.GetProcessesByName(processName))
            {
                try
                {
                    var executable = process.MainModule?.FileName;
                    if (!string.IsNullOrWhiteSpace(executable)
                        && executable.StartsWith(ollamaDirectory, StringComparison.OrdinalIgnoreCase))
                        process.Kill(entireProcessTree: true);
                }
                catch
                {
                    // Ignore a process that exits between enumeration and inspection.
                }
                finally
                {
                    process.Dispose();
                }
            }
        }
    }

    private static void KillProcess(int processId)
    {
        try
        {
            using var process = Process.GetProcessById(processId);
            process.Kill(entireProcessTree: true);
            process.WaitForExit(5000);
        }
        catch
        {
            // Already stopped.
        }
    }

    private static string StateDirectory() => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "NAVIKA");

    private static string StatePath() => Path.Combine(StateDirectory(), "launcher-state.json");

    private static void DeleteState()
    {
        try
        {
            if (File.Exists(StatePath()))
                File.Delete(StatePath());
        }
        catch
        {
            // A stale state file is harmless; stop can be retried.
        }
    }

    private static int Fail(string message)
    {
        MessageBox.Show(message, "NAVIKA", MessageBoxButtons.OK, MessageBoxIcon.Error);
        return 1;
    }
}
