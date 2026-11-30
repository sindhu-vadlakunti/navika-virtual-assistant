using System.Net;
using System.Text;
using System.Text.Json;

/// <summary>
/// A same-machine-only loading page shown the instant "Start" is clicked,
/// well before the real NAVIKA backend can answer anything, so starting
/// NAVIKA reads as one continuous loading experience instead of "nothing,
/// then suddenly the logged-in app".
///
/// The page polls GET /status on this same tiny server (avoiding any
/// cross-origin questions) and, once told the real backend is ready,
/// redirects itself there. If this server fails to start for any reason
/// (TryStart returns null), the launcher silently falls back to its
/// original behavior: wait, then open the browser directly.
/// </summary>
internal sealed class SplashServer
{
    private readonly HttpListener _listener;
    private readonly byte[] _navikaLogoBytes;
    private readonly byte[] _navyLogoBytes;
    private readonly byte[] _edgeforceLogoBytes;
    private readonly string _redirectUrl;
    private readonly string _html;
    private readonly object _lock = new();
    private string _message = "Starting NAVIKA...";
    private bool _ready;
    private string? _error;
    private volatile bool _stopped;

    private SplashServer(HttpListener listener, string port, byte[] navikaLogoBytes, byte[] navyLogoBytes, byte[] edgeforceLogoBytes, string redirectUrl, string html)
    {
        _listener = listener;
        Url = $"http://127.0.0.1:{port}/";
        _navikaLogoBytes = navikaLogoBytes;
        _navyLogoBytes = navyLogoBytes;
        _edgeforceLogoBytes = edgeforceLogoBytes;
        _redirectUrl = redirectUrl;
        _html = html;
    }

    public string Url { get; }

    public static SplashServer? TryStart(string root, string redirectUrl)
    {
        var navikaLogoBytes = ReadLogo(root, "NavikaLogo.png");
        var navyLogoBytes = ReadLogo(root, "IndianNavyLogo.png");
        var edgeforceLogoBytes = ReadLogo(root, "EdgeforceLogo.png");
        // The page's look lives in the site's own web/assets/splash.css, so
        // the launcher and the site's loading screen are always the same.
        var html = SplashHtml.Replace("/*SPLASH_CSS*/", ReadText(Path.Combine(root, "web", "assets", "splash.css")));

        // 8029 sits right next to the backend's 8030; a handful of fallbacks
        // cover the rare case something else is already using it. Binding a
        // specific loopback address (not a wildcard host) needs no admin
        // URL-ACL reservation on Windows.
        foreach (var port in new[] { "8029", "8028", "8027", "18029" })
        {
            var listener = new HttpListener();
            listener.Prefixes.Add($"http://127.0.0.1:{port}/");
            try
            {
                listener.Start();
                var server = new SplashServer(listener, port, navikaLogoBytes, navyLogoBytes, edgeforceLogoBytes, redirectUrl, html);
                server.AcceptLoop();
                return server;
            }
            catch
            {
                listener.Close();
            }
        }

        return null;
    }

    public void SetStage(string message)
    {
        lock (_lock) { _message = message; _ready = false; _error = null; }
    }

    public void SetReady()
    {
        lock (_lock) { _ready = true; _error = null; }
    }

    public void SetError(string message)
    {
        lock (_lock) { _error = message; _ready = false; }
    }

    public void Stop()
    {
        if (_stopped) return;
        _stopped = true;
        try { _listener.Stop(); } catch { /* already gone */ }
        try { _listener.Close(); } catch { /* already gone */ }
    }

    private void AcceptLoop()
    {
        _ = Task.Run(async () =>
        {
            while (!_stopped)
            {
                HttpListenerContext context;
                try
                {
                    context = await _listener.GetContextAsync().ConfigureAwait(false);
                }
                catch
                {
                    return; // listener stopped/disposed
                }

                _ = Task.Run(() => Handle(context));
            }
        });
    }

    private void Handle(HttpListenerContext context)
    {
        try
        {
            var path = context.Request.Url?.AbsolutePath ?? "/";
            if (path == "/status")
            {
                string message; bool ready; string? error;
                lock (_lock) { message = _message; ready = _ready; error = _error; }
                WriteJson(context, new { message, ready, error, redirect = _redirectUrl });
            }
            else if (path == "/navika-logo.png" && _navikaLogoBytes.Length > 0)
            {
                WriteBytes(context, _navikaLogoBytes, "image/png");
            }
            else if (path == "/navy-logo.png" && _navyLogoBytes.Length > 0)
            {
                WriteBytes(context, _navyLogoBytes, "image/png");
            }
            else if (path == "/edgeforce-logo.png" && _edgeforceLogoBytes.Length > 0)
            {
                WriteBytes(context, _edgeforceLogoBytes, "image/png");
            }
            else
            {
                WriteHtml(context, _html);
            }
        }
        catch
        {
            // The browser tab closing mid-request is the common case here; nothing to recover.
        }
        finally
        {
            try { context.Response.OutputStream.Close(); } catch { /* ignore */ }
        }
    }

    private static void WriteJson(HttpListenerContext context, object payload)
    {
        var bytes = Encoding.UTF8.GetBytes(JsonSerializer.Serialize(payload));
        context.Response.ContentType = "application/json";
        WriteBytes(context, bytes, "application/json");
    }

    private static byte[] ReadLogo(string root, string fileName)
    {
        try { return File.ReadAllBytes(Path.Combine(root, "Logo", fileName)); }
        catch { return Array.Empty<byte>(); }
    }

    private static string ReadText(string path)
    {
        try { return File.ReadAllText(path); }
        catch { return string.Empty; }
    }

    private static void WriteHtml(HttpListenerContext context, string html)
    {
        WriteBytes(context, Encoding.UTF8.GetBytes(html), "text/html; charset=utf-8");
    }

    private static void WriteBytes(HttpListenerContext context, byte[] bytes, string contentType)
    {
        context.Response.ContentType = contentType;
        context.Response.ContentLength64 = bytes.Length;
        context.Response.Headers.Add("Cache-Control", "no-store");
        context.Response.OutputStream.Write(bytes, 0, bytes.Length);
    }

    // Split start-up screen: a blue NAVIKA panel with a radar sweep centred
    // on the logo, and a white panel with the developer and the live status
    // from /status. Logos come from the routes above (the Logo folder); the
    // styles are web/assets/splash.css, inserted at /*SPLASH_CSS*/ by TryStart.
    private const string SplashHtml = """
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Starting NAVIKA</title>
<link href="https://fonts.googleapis.com/css2?family=Manrope:wght@500;600;700;800&display=swap" rel="stylesheet">
<style>
html,body{height:100%;margin:0;background:#fff}
/*SPLASH_CSS*/
</style>
</head>
<body>
<div id="loading-screen">
<div class="sp-page" id="sp-page">
 <div class="sp-stage">
  <div class="sp-band" aria-hidden="true"></div>
  <section class="sp-blue" aria-label="NAVIKA">
   <div class="sp-photo" aria-hidden="true"></div>
   <div class="sp-chip sp-rise" style="--i:0"><span class="sp-flag"><svg viewBox="0 0 48 32" role="img" aria-label="Flag of India"><rect width="48" height="10.67" fill="#ff9933"/><rect y="10.67" width="48" height="10.67" fill="#fff"/><rect y="21.33" width="48" height="10.67" fill="#138808"/><g fill="none" stroke="#000080" stroke-width=".5"><circle cx="24" cy="16" r="4.6" stroke-width=".7"/><line x1="19.60" y1="16.00" x2="28.40" y2="16.00"/><line x1="19.75" y1="14.86" x2="28.25" y2="17.14"/><line x1="20.19" y1="13.80" x2="27.81" y2="18.20"/><line x1="20.89" y1="12.89" x2="27.11" y2="19.11"/><line x1="21.80" y1="12.19" x2="26.20" y2="19.81"/><line x1="22.86" y1="11.75" x2="25.14" y2="20.25"/><line x1="24.00" y1="11.60" x2="24.00" y2="20.40"/><line x1="25.14" y1="11.75" x2="22.86" y2="20.25"/><line x1="26.20" y1="12.19" x2="21.80" y2="19.81"/><line x1="27.11" y1="12.89" x2="20.89" y2="19.11"/><line x1="27.81" y1="13.80" x2="20.19" y2="18.20"/><line x1="28.25" y1="14.86" x2="19.75" y2="17.14"/></g><circle cx="24" cy="16" r=".9" fill="#000080"/></svg></span><span class="sp-chip-text" aria-hidden="true"><b>NAVIKA // System start-up</b></span></div>
   <div class="sp-hero">
    <div class="sp-mark sp-rise" style="--i:0">
     <div class="sp-radar" aria-hidden="true">
      <span class="sp-cross"></span><span class="sp-cross sp-v"></span>
      <span class="sp-rg" style="--d:2.7em;--o:.3"></span><span class="sp-rg sp-d" style="--d:3.9em"></span><span class="sp-tick"></span>
      <span class="sp-rg" style="--d:7.2em;--o:.22"></span><span class="sp-rg sp-d" style="--d:9.4em;--o:.24"></span><span class="sp-rg" style="--d:12.2em;--o:.16"></span><span class="sp-rg sp-d" style="--d:15.6em;--o:.16"></span>
      <span class="sp-sweep"></span>
      <span class="sp-bp" style="--a:62deg;--r:1.95;animation-delay:1.72s"></span>
      <span class="sp-bp" style="--a:140deg;--r:2.8;animation-delay:3.89s"></span>
      <span class="sp-bp" style="--a:215deg;--r:3.6;animation-delay:5.97s"></span>
      <span class="sp-bp" style="--a:305deg;--r:4.7;animation-delay:8.47s"></span>
      <span class="sp-bp" style="--a:22deg;--r:6.1;animation-delay:.61s"></span>
     </div>
     <i class="sp-pulse" aria-hidden="true"></i><i class="sp-pulse" aria-hidden="true"></i><i class="sp-pulse" aria-hidden="true"></i>
     <div class="sp-tile"><img src="/navika-logo.png" alt="NAVIKA logo"></div>
    </div>
    <h1 class="sp-name sp-rise" style="--i:1">NAVIKA</h1>
    <div class="sp-sub sp-rise" style="--i:2">3D ASR Radar Virtual Assistant</div>
   </div>
   <div class="sp-for sp-rise" style="--i:4"><img src="/navy-logo.png" alt="Indian Navy emblem"><div><small>Developed for</small><b>INDIAN NAVY</b></div></div>
  </section>
  <section class="sp-white">
   <div class="sp-wrap">
    <div class="sp-rise" style="--i:3"><div class="sp-eb">Developed by</div>
     <img class="sp-edge" src="/edgeforce-logo.png" alt="Edgeforce Solutions">
     <p class="sp-legal">Edgeforce Solutions Private Limited</p></div>
    <div class="sp-hr" aria-hidden="true"></div>
    <div class="sp-load sp-rise" style="--i:4" role="status" aria-live="polite">
     <div class="sp-eb">System start-up</div>
     <h2 class="sp-head" id="sp-head">Preparing your assistant</h2>
     <p class="sp-st" id="loading-status">Starting NAVIKA.</p>
     <div class="sp-track" id="sp-track" aria-hidden="true"><i></i></div>
     <div class="sp-meta"><span id="sp-lbl">Please keep this window open</span><span class="sp-el" id="sp-el" aria-hidden="true">0:00</span></div>
    </div>
   </div>
   <div class="sp-foot">Restricted access · Authorized Indian Navy personnel only</div>
  </section>
 </div>
</div>
</div>
<script>
// Same deterrent as web/assets/guard.js: no right-click menu, no developer-tools
// or view-source shortcuts. Not a security boundary; the page can still be read.
document.addEventListener('contextmenu', e => e.preventDefault(), true);
document.addEventListener('keydown', e => {
  const k = (e.key || '').toLowerCase(), c = e.ctrlKey || e.metaKey;
  if (k === 'f12' || (c && e.shiftKey && ['i', 'j', 'c', 'k'].includes(k)) || (c && e.altKey && ['i', 'j', 'c'].includes(k)) || (c && !e.shiftKey && k === 'u')) { e.preventDefault(); e.stopPropagation(); }
}, true);
const $ = id => document.getElementById(id);
const started = Date.now();
let finished = false, stalled = false;
const fmt = s => Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
setInterval(() => { if (!finished && !stalled) $('sp-el').textContent = fmt(Math.floor((Date.now() - started) / 1000)); }, 1000);
// The launcher appends its own per-stage "(m:ss)" to each stage message;
// the elapsed time already shows on the right, so drop it from the sentence.
const sentence = m => String(m || '').replace(/\s*\(\d+:\d{2}\)\s*$/, '').replace(/\.\.\.$/, '.');

async function poll() {
  try {
    const res = await fetch('/status', { cache: 'no-store' });
    const data = await res.json();
    const failed = Boolean(data.error);
    stalled = failed;
    $('loading-status').textContent = failed ? data.error : sentence(data.message);
    $('sp-track').classList.toggle('is-failed', failed);
    $('sp-head').textContent = failed ? 'NAVIKA could not start' : 'Preparing your assistant';
    $('sp-lbl').textContent = failed ? 'Start-up stopped' : 'Please keep this window open';
    if (data.ready) {
      finished = true;
      $('sp-track').classList.add('is-done');
      $('loading-status').textContent = 'Everything is ready. Opening NAVIKA.';
      $('sp-lbl').textContent = 'Ready';
      setTimeout(() => $('sp-page').classList.add('is-going'), 800);
      // ?launched=1 tells the site its server is already up, so it opens on
      // this same full blue panel and fades to sign-in (see web/index.html).
      const next = new URL(data.redirect);
      next.searchParams.set('launched', '1');
      setTimeout(() => { window.location.href = next.href; }, 1900);
      return;
    }
  } catch (err) {
    // Transient hiccup talking to the launcher's own tiny server -- retry.
  }
  setTimeout(poll, 800);
}
poll();
</script>
</body>
</html>
""";
}
