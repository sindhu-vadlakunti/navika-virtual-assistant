package com.navika.cast.probe;

import android.graphics.Bitmap;
import android.media.Image;

import org.json.JSONException;
import org.json.JSONObject;

import java.nio.ByteBuffer;

/**
 * Measures where picture content actually lands inside a captured RGBA frame.
 *
 * <p>A capture surface whose aspect differs from the source shows letterbox/pillarbox bars;
 * the content box reveals the source's real aspect. This is a heuristic (a very dark scene can
 * look like bars), so the saved PNG is always reviewed by a person as well.
 */
final class FrameAnalyzer {

    /** max(R,G,B) at or below this counts as "black" (bars are pure black in practice). */
    private static final int BLACK_THRESHOLD = 12;

    private FrameAnalyzer() {
    }

    static final class Analysis {
        int width;
        int height;
        int left;
        int top;
        int right;
        int bottom;
        double nonBlackFraction;
        Bitmap bitmap;

        JSONObject toJson() throws JSONException {
            JSONObject o = new JSONObject();
            o.put("frameWidth", width);
            o.put("frameHeight", height);
            boolean empty = right < left || bottom < top;
            JSONObject box = new JSONObject();
            box.put("x", empty ? 0 : left);
            box.put("y", empty ? 0 : top);
            box.put("width", empty ? 0 : right - left + 1);
            box.put("height", empty ? 0 : bottom - top + 1);
            o.put("contentBox", box);
            o.put("contentAspect", empty ? JSONObject.NULL : (double) (right - left + 1) / (bottom - top + 1));
            o.put("nonBlackFraction", nonBlackFraction);
            // Bars wider than 1% of the frame on both opposite sides.
            o.put("letterboxed", !empty && top > height / 100 && (height - 1 - bottom) > height / 100);
            o.put("pillarboxed", !empty && left > width / 100 && (width - 1 - right) > width / 100);
            o.put("blank", empty);
            return o;
        }
    }

    static Analysis analyze(Image image, boolean keepBitmap) {
        Image.Plane plane = image.getPlanes()[0];
        ByteBuffer buf = plane.getBuffer();
        int pixelStride = plane.getPixelStride();
        int rowStride = plane.getRowStride();
        int w = image.getWidth();
        int h = image.getHeight();

        Analysis a = new Analysis();
        a.width = w;
        a.height = h;
        a.left = w;
        a.top = h;
        a.right = -1;
        a.bottom = -1;
        long sampled = 0;
        long nonBlack = 0;
        for (int y = 0; y < h; y += 2) {
            int row = y * rowStride;
            for (int x = 0; x < w; x += 2) {
                int i = row + x * pixelStride;
                int r = buf.get(i) & 0xff;
                int g = buf.get(i + 1) & 0xff;
                int b = buf.get(i + 2) & 0xff;
                sampled++;
                if (Math.max(r, Math.max(g, b)) > BLACK_THRESHOLD) {
                    nonBlack++;
                    if (x < a.left) a.left = x;
                    if (x > a.right) a.right = x;
                    if (y < a.top) a.top = y;
                    if (y > a.bottom) a.bottom = y;
                }
            }
        }
        a.nonBlackFraction = sampled == 0 ? 0 : (double) nonBlack / sampled;

        if (keepBitmap) {
            // Copy row by row to drop the row padding bytes (rowStride > width * 4); every
            // picture pixel is kept. The last row of an Image buffer is often unpadded.
            int rowBytes = w * pixelStride;
            ByteBuffer packed = ByteBuffer.allocate(rowBytes * h);
            byte[] line = new byte[rowBytes];
            for (int y = 0; y < h; y++) {
                buf.position(y * rowStride);
                buf.get(line, 0, rowBytes);
                packed.put(line);
            }
            packed.rewind();
            a.bitmap = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
            a.bitmap.copyPixelsFromBuffer(packed);
        }
        return a;
    }
}
