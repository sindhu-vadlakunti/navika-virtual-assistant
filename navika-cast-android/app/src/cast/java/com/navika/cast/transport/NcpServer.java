package com.navika.cast.transport;

import android.os.SystemClock;
import android.util.Log;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.SocketTimeoutException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayDeque;

/**
 * Loopback-only NCP/1 server. The PC reaches it through `adb forward` over the USB cable.
 *
 * <ul>
 *   <li>One authenticated client at a time; a newer authenticated client replaces the old one.</li>
 *   <li>The encoder thread never blocks on the socket: frames go into a bounded queue. When a
 *       slow reader fills it, queued video is dropped and the stream resumes at the next
 *       keyframe (which is requested immediately), so the picture never decodes corrupted.</li>
 *   <li>No authenticated client for {@code graceMs} (USB unplugged, gateway gone) → the
 *       listener is told to stop the session, so a capture is never left running.</li>
 * </ul>
 */
public final class NcpServer {

    public interface Listener {
        void onKeyframeRequested();

        void onStopRequested();

        void onIdleTimeout();
    }

    private static final String TAG = "NavikaCastNcp";
    /** ~6 MB is >3 s of 1080p30 at 12 Mbps; beyond that the reader is not keeping up. */
    private static final long QUEUE_LIMIT_BYTES = 6L * 1024 * 1024;
    private static final long AUTH_TIMEOUT_MS = 3000;
    private static final long KEYFRAME_REQUEST_MIN_INTERVAL_MS = 1000;

    private final int port;
    private final byte[] token;
    private final long graceMs;
    private final long clientDeadMs;
    private final Listener listener;
    private final Object lock = new Object();

    private ServerSocket serverSocket;
    private volatile boolean closed;
    private Client client;
    private byte[] hello;
    private byte[] config;
    private long lastClientSeenAt;
    private long lastKeyframeRequestAt;

    public NcpServer(int port, String token, long graceMs, long clientDeadMs, Listener listener) {
        this.port = port;
        this.token = token.getBytes(StandardCharsets.UTF_8);
        this.graceMs = graceMs;
        this.clientDeadMs = clientDeadMs;
        this.listener = listener;
    }

    public void start() throws IOException {
        serverSocket = new ServerSocket();
        serverSocket.setReuseAddress(true);
        serverSocket.bind(new InetSocketAddress(InetAddress.getLoopbackAddress(), port));
        lastClientSeenAt = SystemClock.elapsedRealtime();
        Thread accept = new Thread(this::acceptLoop, "ncp-accept");
        accept.setDaemon(true);
        accept.start();
        Thread watchdog = new Thread(this::watchdogLoop, "ncp-watchdog");
        watchdog.setDaemon(true);
        watchdog.start();
    }

    // ------------------------------------------------------------ producer side

    public void setHello(byte[] json) {
        synchronized (lock) {
            hello = json;
            if (client != null) client.enqueueControl(Ncp.HELLO, json);
        }
    }

    public void setConfig(byte[] payload) {
        synchronized (lock) {
            config = payload;
            if (client != null) {
                client.enqueueControl(Ncp.CONFIG, payload);
                client.needKey = true;
            }
        }
    }

    public void sendEvent(byte[] json) {
        synchronized (lock) {
            if (client != null) client.enqueueControl(Ncp.EVENT, json);
        }
    }

    public void offerFrame(boolean key, long ptsUs, byte[] accessUnit) {
        boolean wantKey = false;
        synchronized (lock) {
            Client c = client;
            if (c == null) return;
            if (c.needKey && !key) return;
            if (c.queuedBytes + accessUnit.length > QUEUE_LIMIT_BYTES) {
                c.dropQueuedVideo();
                c.needKey = true;
                wantKey = true;
                if (!key) {
                    requestKeyframeLocked();
                    return;
                }
            }
            if (key) c.needKey = false;
            c.enqueue(key ? Ncp.KEY : Ncp.DELTA, Ncp.video(ptsUs, accessUnit), true);
            if (wantKey) requestKeyframeLocked();
        }
    }

    private void requestKeyframeLocked() {
        long now = SystemClock.elapsedRealtime();
        if (now - lastKeyframeRequestAt < KEYFRAME_REQUEST_MIN_INTERVAL_MS) return;
        lastKeyframeRequestAt = now;
        listener.onKeyframeRequested();
    }

    /** Lets queued control messages (e.g. a final EVENT) flush for up to flushMs, then closes everything. */
    public void close(long flushMs) {
        Client c;
        synchronized (lock) {
            closed = true;
            c = client;
            client = null;
        }
        if (c != null) c.closeAfterFlush(flushMs);
        try {
            if (serverSocket != null) serverSocket.close();
        } catch (IOException ignored) {
            // Already closed.
        }
    }

    // ------------------------------------------------------------ network side

    private void acceptLoop() {
        while (!closed) {
            Socket socket;
            try {
                socket = serverSocket.accept();
            } catch (IOException e) {
                if (!closed) Log.w(TAG, "accept failed", e);
                return;
            }
            Thread t = new Thread(() -> handshake(socket), "ncp-handshake");
            t.setDaemon(true);
            t.start();
        }
    }

    private void handshake(Socket socket) {
        try {
            socket.setTcpNoDelay(true);
            socket.setSoTimeout((int) AUTH_TIMEOUT_MS);
            DataInputStream in = new DataInputStream(new BufferedInputStream(socket.getInputStream()));
            Ncp.Frame first = Ncp.read(in);
            if (first.type != Ncp.AUTH || !MessageDigest.isEqual(first.payload, token)) {
                Log.w(TAG, "rejected client: bad or missing AUTH");
                socket.close();
                return;
            }
            socket.setSoTimeout((int) clientDeadMs);
            Client fresh = new Client(socket, in);
            Client old;
            synchronized (lock) {
                if (closed) {
                    socket.close();
                    return;
                }
                old = client;
                client = fresh;
                lastClientSeenAt = SystemClock.elapsedRealtime();
                if (hello != null) fresh.enqueueControl(Ncp.HELLO, hello);
                if (config != null) fresh.enqueueControl(Ncp.CONFIG, config);
                fresh.needKey = true;
                lastKeyframeRequestAt = 0;
                requestKeyframeLocked();
            }
            if (old != null) old.closeAfterFlush(0);
            fresh.start();
        } catch (IOException e) {
            try {
                socket.close();
            } catch (IOException ignored) {
                // Nothing else to release.
            }
        }
    }

    private void clientGone(Client c) {
        synchronized (lock) {
            if (client == c) {
                client = null;
                lastClientSeenAt = SystemClock.elapsedRealtime();
            }
        }
    }

    private void watchdogLoop() {
        while (!closed) {
            try {
                Thread.sleep(1000);
            } catch (InterruptedException e) {
                return;
            }
            boolean idle;
            synchronized (lock) {
                long now = SystemClock.elapsedRealtime();
                if (client != null) lastClientSeenAt = now;
                idle = !closed && client == null && now - lastClientSeenAt > graceMs;
            }
            if (idle) {
                listener.onIdleTimeout();
                return;
            }
        }
    }

    /** One authenticated PC connection with its own writer and reader threads. */
    private final class Client {
        private final Socket socket;
        private final DataInputStream in;
        private final DataOutputStream out;
        private final ArrayDeque<Object[]> queue = new ArrayDeque<>();
        long queuedBytes;
        boolean needKey = true;
        private boolean closing;
        private long closeDeadline = Long.MAX_VALUE;

        Client(Socket socket, DataInputStream in) throws IOException {
            this.socket = socket;
            this.in = in;
            this.out = new DataOutputStream(new BufferedOutputStream(socket.getOutputStream(), 64 * 1024));
        }

        void start() {
            Thread writer = new Thread(this::writeLoop, "ncp-writer");
            writer.setDaemon(true);
            writer.start();
            Thread reader = new Thread(this::readLoop, "ncp-reader");
            reader.setDaemon(true);
            reader.start();
        }

        // Called with NcpServer.lock held.
        void enqueueControl(int type, byte[] payload) {
            enqueue(type, payload, false);
        }

        // Called with NcpServer.lock held.
        void enqueue(int type, byte[] payload, boolean video) {
            synchronized (queue) {
                if (closing) return;
                queue.addLast(new Object[]{type, payload, video});
                if (video) queuedBytes += payload.length;
                queue.notifyAll();
            }
        }

        // Called with NcpServer.lock held.
        void dropQueuedVideo() {
            synchronized (queue) {
                queue.removeIf(item -> (Boolean) item[2]);
                queuedBytes = 0;
            }
        }

        void closeAfterFlush(long flushMs) {
            synchronized (queue) {
                closing = true;
                closeDeadline = SystemClock.elapsedRealtime() + flushMs;
                queue.notifyAll();
            }
            if (flushMs <= 0) shutdownSocket();
        }

        private void writeLoop() {
            try {
                while (true) {
                    Object[] item;
                    synchronized (queue) {
                        while (queue.isEmpty() && !closing) queue.wait();
                        if (queue.isEmpty() || SystemClock.elapsedRealtime() > closeDeadline) break;
                        item = queue.pollFirst();
                        if ((Boolean) item[2]) queuedBytes -= ((byte[]) item[1]).length;
                    }
                    Ncp.write(out, (Integer) item[0], (byte[]) item[1]);
                    boolean drained;
                    synchronized (queue) {
                        drained = queue.isEmpty();
                    }
                    if (drained) out.flush();
                }
                out.flush();
            } catch (IOException | InterruptedException e) {
                // Client went away; the reader notices too.
            } finally {
                shutdownSocket();
                clientGone(this);
            }
        }

        private void readLoop() {
            try {
                while (true) {
                    Ncp.Frame f = Ncp.read(in);
                    switch (f.type) {
                        case Ncp.PING:
                            synchronized (lock) {
                                enqueueControl(Ncp.PONG, f.payload);
                            }
                            break;
                        case Ncp.KEYFRAME_REQ:
                            synchronized (lock) {
                                needKey = true;
                                lastKeyframeRequestAt = 0;
                                requestKeyframeLocked();
                            }
                            break;
                        case Ncp.STOP:
                            listener.onStopRequested();
                            break;
                        default:
                            break; // Unknown/optional message: ignore.
                    }
                }
            } catch (SocketTimeoutException e) {
                Log.w(TAG, "client silent for " + clientDeadMs + " ms; dropping it");
            } catch (IOException e) {
                // Disconnected.
            } finally {
                closeAfterFlush(0);
                clientGone(this);
            }
        }

        private void shutdownSocket() {
            try {
                socket.close();
            } catch (IOException ignored) {
                // Already closed.
            }
        }
    }
}
