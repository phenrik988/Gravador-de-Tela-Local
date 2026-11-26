"""Simula o app sendo morto no meio da gravação e testa:
1) se nenhum FFmpeg fica gravando sozinho;
2) se a gravação interrompida é encontrada e recuperada com áudio."""
import os
import subprocess
import sys
import tempfile
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "app"))
import motor  # noqa: E402

if "--filho" in sys.argv:
    ff = motor.achar_ffmpeg()
    mons = motor.listar_monitores()
    mon = [m for m in mons if not m["primary"]][0] if len(mons) > 1 else mons[0]
    _, _, padrao = motor.listar_audio()
    g = motor.Gravador(ff, lambda e, d: print("evento", e, flush=True))
    g.iniciar({"mon": mon, "regiao": None, "fps": 30, "cq": 23,
               "som_pc": True, "mic": padrao, "pasta": os.path.join(
                   tempfile.gettempdir(), "GravadorTelaLocal_teste")})
    time.sleep(1.5)
    g.pausar()                 # um trecho fechado + um aberto
    g.retomar()
    print("gravando", g.sessao, flush=True)
    time.sleep(600)
    sys.exit(0)


def ffmpeg_da_sessao():
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process -Filter \"Name='ffmpeg.exe'\""
                        " | Where-Object { $_.CommandLine -like '*GravadorTelaLocal_*' }"
                        " | Measure-Object | Select-Object -ExpandProperty Count"],
                       capture_output=True, text=True)
    return int(r.stdout.strip() or 0)


antes = set(motor.sessoes_interrompidas())
p = subprocess.Popen([sys.executable, __file__, "--filho"],
                     stdout=subprocess.PIPE, text=True)
for linha in p.stdout:
    print("  filho:", linha.strip())
    if linha.startswith("gravando"):
        break
time.sleep(4)
print("FFmpeg gravando antes de matar:", ffmpeg_da_sessao())
subprocess.run(["taskkill", "/F", "/PID", str(p.pid)], capture_output=True)
time.sleep(2)
orfaos = ffmpeg_da_sessao()
print("FFmpeg que sobrou depois de matar o app:", orfaos,
      "(OK)" if orfaos == 0 else "(PROBLEMA)")

novas = [s for s in motor.sessoes_interrompidas() if s not in antes]
print("sessões interrompidas encontradas:", len(novas))
for s in novas:
    destino = motor.recuperar(motor.achar_ffmpeg(), s)
    print("recuperado:", os.path.basename(destino))
    print(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_type,codec_name:format=duration",
                          "-of", "compact", destino],
                         capture_output=True, text=True).stdout)
