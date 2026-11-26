"""Mede a sincronia áudio/vídeo: pisca a Tela 2 de branco e toca um bipe no
mesmo instante, várias vezes; depois compara no MP4 quando o branco aparece
e quando o bipe começa.

Uso: python teste_sincronia.py [segundos=20] [--pausa]
"""
import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import wave
import winsound

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import motor  # noqa: E402

DUR = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 20
ANALISAR = sys.argv[sys.argv.index("--analisar") + 1] \
    if "--analisar" in sys.argv else None
COM_PAUSA = "--pausa" in sys.argv
saida = os.path.join(tempfile.gettempdir(), "GravadorTelaLocal_teste")
os.makedirs(saida, exist_ok=True)

bipe = os.path.join(saida, "bipe_curto.wav")
with wave.open(bipe, "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000)
    w.writeframes(b"".join(struct.pack("<h", int(12000 * math.sin(
        2 * math.pi * 1000 * i / 48000))) for i in range(int(48000 * 0.25))))

ff = motor.achar_ffmpeg()
mons = motor.mapear_dxgi(ff, motor.listar_monitores())
mon = [m for m in mons if not m["primary"]][0]

root = tk.Tk()
root.overrideredirect(True)
root.geometry(f"{mon['w']}x{mon['h']}+{mon['x']}+{mon['y']}")
root.configure(bg="black")
root.attributes("-topmost", True)

eventos = []
g = motor.Gravador(ff, lambda e, d: eventos.append((e, d)))
flashes = []


def roteiro():
    time.sleep(1.0)
    g.iniciar({"mon": mon, "regiao": None,
               "fps": 60 if "--60" in sys.argv else 30, "cq": 23,
               "som_pc": True, "mic": None, "pasta": saida})
    time.sleep(2.0)
    t0 = time.perf_counter()
    k = 0
    while time.perf_counter() - t0 < DUR - 3:
        if COM_PAUSA and k == 2:
            g.pausar(); time.sleep(1.5); g.retomar(); time.sleep(1.5)
        root.after(0, lambda: root.configure(bg="white"))
        winsound.PlaySound(bipe, winsound.SND_FILENAME | winsound.SND_ASYNC)
        flashes.append(time.perf_counter())
        time.sleep(0.3)
        root.after(0, lambda: root.configure(bg="black"))
        time.sleep(max(1.2, (DUR - 3) / 6 - 0.3))
        k += 1
    time.sleep(1.0)
    g.parar()
    while g.estado != "parado":
        time.sleep(0.2)
    root.after(0, root.destroy)


if ANALISAR:
    root.destroy()
    f = ANALISAR
else:
    threading.Thread(target=roteiro, daemon=True).start()
    root.mainloop()
    salvo = [d for e, d in eventos if e == "salvo"]
    print("eventos:", [e for e, _ in eventos])
    if not salvo:
        sys.exit(1)
    f = salvo[0]
r = subprocess.run(["ffmpeg", "-hide_banner", "-i", f, "-vf",
                    "scale=64:36,signalstats,metadata=print:key="
                    "lavfi.signalstats.YAVG", "-an", "-f", "null", "-"],
                   capture_output=True, text=True)
tempos = re.findall(r"pts_time:([\d.]+)", r.stderr)
vals = re.findall(r"YAVG=([\d.]+)", r.stderr)
video, antes = [], 0
for t, v in zip(tempos, vals):
    v = float(v)
    if v > 128 and antes <= 128:
        video.append(float(t))
    antes = v
r = subprocess.run(["ffmpeg", "-hide_banner", "-i", f, "-af",
                    "bandpass=f=1000:width_type=q:w=20,bandpass=f=1000:"
                    "width_type=q:w=20,silencedetect=n=-32dB:d=0.12", "-vn",
                    "-f", "null", "-"], capture_output=True, text=True)
audio = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
dur = re.search(r"Duration: (\S+),", r.stderr).group(1)
print(f"arquivo: {os.path.basename(f)}  duração {dur}")
print("flash (vídeo):", [round(x, 3) for x in video])
print("bipe (áudio): ", [round(x, 3) for x in audio])
for v in video:
    a = min(audio, key=lambda x: abs(x - v)) if audio else None
    if a is not None:
        print(f"  vídeo {v:7.3f}s  áudio {a:7.3f}s  diferença {1000*(a-v):+5.0f} ms")
