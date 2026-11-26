"""Teste do motor sem interface: grava ~6 s com pausa e confere o MP4."""
import math
import os
import struct
import subprocess
import sys
import tempfile
import time
import wave
import winsound

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import motor  # noqa: E402

saida = os.path.join(tempfile.gettempdir(), "GravadorTelaLocal_teste")
os.makedirs(saida, exist_ok=True)

# bipe de 440 Hz para o loopback ter o que capturar
bipe = os.path.join(saida, "bipe.wav")
with wave.open(bipe, "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000)
    w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(
        2 * math.pi * 440 * i / 48000))) for i in range(48000)))

ff = motor.achar_ffmpeg()
mons = motor.mapear_dxgi(ff, motor.listar_monitores())
print("monitores:", [(m["numero"], m["w"], m["h"], m["dxgi"]) for m in mons])
loop, mics, padrao = motor.listar_audio()
print("loopback:", loop, "| mic:", padrao)

eventos = []
g = motor.Gravador(ff, lambda e, d: eventos.append((e, d)))
mon = [m for m in mons if not m["primary"]][0] if len(mons) > 1 else mons[0]
regiao = motor.ajustar_regiao(mon, mon["x"] + 101, mon["y"] + 51, 1281, 721) \
    if "--regiao" in sys.argv else None
g.iniciar({"mon": mon, "regiao": regiao, "fps": 30, "cq": 23, "som_pc": True,
           "mic": padrao, "pasta": saida})
time.sleep(1.5)
winsound.PlaySound(bipe, winsound.SND_FILENAME | winsound.SND_ASYNC)
time.sleep(1.5)
g.pausar(); print("pausado em", round(g.tempo(), 2))
time.sleep(1.0)
g.retomar(); time.sleep(3.0)
print("tempo antes de parar", round(g.tempo(), 2))
g.parar()
while g.estado != "parado":
    time.sleep(0.2)
print("eventos:", eventos)
salvo = [d for e, d in eventos if e == "salvo"]
if salvo:
    f = salvo[0]
    print(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_name,width,height,pix_fmt,sample_rate,"
                          "channels:format=duration", "-of", "compact", f],
                         capture_output=True, text=True).stdout)
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", f, "-af",
                        "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True)
    print([l.split("] ")[-1] for l in r.stderr.splitlines()
           if "max_volume" in l or "mean_volume" in l])
