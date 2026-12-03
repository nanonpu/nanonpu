"""NAN-80: draw a digit, have the Basys 3 recognize it.

    py software/programs/draw_digit.py [--port COM3]     (Windows; needs pyserial)

Draw with the mouse; releasing the button sends the drawing. The board
(running nan80_draw, see build_nan80.py) classifies it twice -- CPU+NPU and
CPU-only -- shows the digit on its 7-segment display, and replies
"DIGIT=<d> NPU=<cycles> CPU=<cycles>". This window shows the same digit,
both cycle counts and the speedup.

The drawing is turned into a 28x28 MNIST-style image before it is sent:
crop to the ink, scale the longer side to 20 pixels, then place it so its
center of mass sits at the middle of the 28x28 frame (how MNIST itself was
prepared). Pixels go out as bytes 0..255; the board maps them to the
model's int8 input with a table built from the model's input scale.

Wire format (host -> board): b"D" followed by 784 pixel bytes, row-major.
"""

import argparse
import threading

SIZE = 28          # model input is 28x28
BOX = 20           # MNIST digits fit a 20x20 box inside the 28x28 frame
CANVAS = 280       # drawing area, 10x the model input
BRUSH = 11         # brush radius in canvas pixels
CPU_HZ = 25_000_000


def preprocess(ink, n=CANVAS):
    """ink: n*n list of 0/1 (row-major). Returns 784 ints in 0..255."""
    rows = [r for r in range(n) if any(ink[r * n:(r + 1) * n])]
    if not rows:
        return [0] * (SIZE * SIZE)
    cols = [c for c in range(n) if any(ink[r * n + c] for r in rows)]
    top, left = rows[0], cols[0]
    h, w = rows[-1] - top + 1, cols[-1] - left + 1

    # Box-filter the crop down so its longer side is BOX pixels.
    scale = BOX / max(h, w)
    sh, sw = max(1, round(h * scale)), max(1, round(w * scale))
    small = []
    for i in range(sh):
        r0, r1 = top + int(i * h / sh), top + max(int((i + 1) * h / sh), int(i * h / sh) + 1)
        for j in range(sw):
            c0, c1 = left + int(j * w / sw), left + max(int((j + 1) * w / sw), int(j * w / sw) + 1)
            total = sum(ink[r * n + c] for r in range(r0, r1) for c in range(c0, c1))
            small.append(total / ((r1 - r0) * (c1 - c0)))

    # Center of mass to the middle of the frame (clamped to stay inside).
    mass = sum(small) or 1.0
    cy = sum(v * (k // sw) for k, v in enumerate(small)) / mass
    cx = sum(v * (k % sw) for k, v in enumerate(small)) / mass
    oy = min(max(round(SIZE / 2 - 0.5 - cy), 0), SIZE - sh)
    ox = min(max(round(SIZE / 2 - 0.5 - cx), 0), SIZE - sw)

    out = [0] * (SIZE * SIZE)
    for k, v in enumerate(small):
        out[(oy + k // sw) * SIZE + ox + k % sw] = min(255, round(v * 255))
    return out


def parse_reply(line):
    """'DIGIT=7 NPU=123 CPU=456' -> (7, 123, 456); None if it isn't one."""
    fields = dict(f.split("=", 1) for f in line.split() if "=" in f)
    try:
        return int(fields["DIGIT"]), int(fields["NPU"]), int(fields["CPU"])
    except (KeyError, ValueError):
        return None


def main():
    import tkinter as tk

    import serial  # pyserial

    ap = argparse.ArgumentParser(description="Draw a digit for the nanonpu board.")
    ap.add_argument("--port", default="COM3")
    args = ap.parse_args()
    link = serial.Serial(args.port, 115200, timeout=10)

    ink = [0] * (CANVAS * CANVAS)
    root = tk.Tk()
    root.title("nanonpu: draw a digit")
    board = tk.Canvas(root, width=CANVAS, height=CANVAS, bg="black", cursor="pencil")
    board.grid(row=0, column=0, rowspan=4, padx=8, pady=8)
    preview = tk.Canvas(root, width=SIZE * 4, height=SIZE * 4, bg="black")
    preview.grid(row=0, column=1, padx=8, sticky="n")
    digit = tk.Label(root, text="?", font=("Consolas", 72, "bold"))
    digit.grid(row=1, column=1)
    stats = tk.Label(root, text="draw a digit", font=("Consolas", 11), justify="left")
    stats.grid(row=2, column=1, padx=8)
    busy = threading.Lock()

    def stamp(event):
        x, y = event.x, event.y
        board.create_oval(x - BRUSH, y - BRUSH, x + BRUSH, y + BRUSH, fill="white", outline="white")
        for r in range(max(0, y - BRUSH), min(CANVAS, y + BRUSH + 1)):
            for c in range(max(0, x - BRUSH), min(CANVAS, x + BRUSH + 1)):
                if (r - y) ** 2 + (c - x) ** 2 <= BRUSH * BRUSH:
                    ink[r * CANVAS + c] = 1

    def show_preview(pixels):
        preview.delete("all")
        for k, v in enumerate(pixels):
            if v:
                r, c = divmod(k, SIZE)
                preview.create_rectangle(c * 4, r * 4, c * 4 + 4, r * 4 + 4,
                                         fill=f"#{v:02x}{v:02x}{v:02x}", width=0)

    def ask_board(pixels):
        try:
            link.reset_input_buffer()
            link.write(b"D" + bytes(pixels))
            for _ in range(5):
                reply = parse_reply(link.readline().decode("ascii", "replace"))
                if reply:
                    break
            else:
                reply = None
        except serial.SerialException as exc:
            reply = exc
        root.after(0, show_result, reply)

    def show_result(reply):
        busy.release()
        if not isinstance(reply, tuple):
            digit.config(text="?")
            stats.config(text=f"no answer from the board\n{reply or ''}")
            return
        d, npu, cpu = reply
        digit.config(text=str(d))
        stats.config(text=(f"CPU+NPU {npu:>9,} cycles  {npu / CPU_HZ * 1e3:7.2f} ms\n"
                           f"CPU     {cpu:>9,} cycles  {cpu / CPU_HZ * 1e3:7.2f} ms\n"
                           f"NPU speedup  {cpu / npu:.1f}x"))

    def recognize(_event=None):
        if not any(ink) or not busy.acquire(blocking=False):
            return
        pixels = preprocess(ink)
        show_preview(pixels)
        stats.config(text="asking the board...")
        threading.Thread(target=ask_board, args=(pixels,), daemon=True).start()

    def clear(_event=None):
        ink[:] = [0] * len(ink)
        board.delete("all")
        preview.delete("all")
        digit.config(text="?")
        stats.config(text="draw a digit")

    board.bind("<B1-Motion>", stamp)
    board.bind("<Button-1>", stamp)
    board.bind("<ButtonRelease-1>", recognize)
    tk.Button(root, text="Clear (c)", command=clear).grid(row=3, column=1, pady=8)
    root.bind("c", clear)
    root.mainloop()


if __name__ == "__main__":
    main()
