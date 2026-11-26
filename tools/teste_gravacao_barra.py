"""Grava uma janela pela barra (com câmera), pausa, retoma e confere o MP4."""
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import gravador  # noqa: E402
import win       # noqa: E402

a = gravador.App()
pasta_original = a.cfg["pasta"]
fonte_original = dict(a.cfg["fonte"])
a.cfg["pasta"] = os.path.join(tempfile.gettempdir(), "GravadorTelaLocal_teste")
a.cfg["contagem"] = 0
cam_original = a.cfg.get("cam")
a.cfg["cam"] = "teste:padrao"       # câmera falsa (padrão colorido do FFmpeg)
janela = next(j for j in win.listar_janelas()
              if "Chrome" in j["titulo"] or "Claude" in j["titulo"])
print("janela:", janela["titulo"][:60], win.retangulo(janela["hwnd"]))
a.cfg["fonte"] = {"tipo": "janela", "hwnd": janela["hwnd"],
                  "titulo": janela["titulo"]}
resultado = {}
original = a._avisar


def espiao(evento, dados):
    resultado.setdefault(evento, dados)
    original(evento, dados)


a.gravador.avisar = espiao


def passo(n):
    if n == 0:
        a.cameras = a.cameras or ["teste:padrao"]
        a.alternar_cam()
    elif n == 1:
        b = a.bolha
        print("câmera aberta:", b is not None and b.vivo)
        if b:
            from PIL import ImageGrab
            x, y = gravador.win.posicao(b.w)
            ImageGrab.grab(bbox=(x - 20, y - 20, x + b.T + 20, y + b.T + 20),
                           all_screens=True).save(os.path.join(
                               tempfile.gettempdir(), "GravadorTelaLocal_teste",
                               "bolha.png"))
        a.gravar_parar()
    elif n == 2:
        a.pausar()
    elif n == 3:
        a.pausar()
    elif n == 4:
        print("tela da barra:", a.b_fonte.itemcget(a.b_fonte.txt, "text"))
        a.gravar_parar()
    elif n == 5:
        if "salvo" not in resultado and "erro" not in resultado:
            a.root.after(500, lambda: passo(5))
            return
        if a.bolha:
            a.alternar_cam()
        a.cfg["cam"] = cam_original
        a.cfg["pasta"] = pasta_original
        a.cfg["fonte"] = fonte_original
        a.salvar()
        a.root.after(300, a.root.destroy)
        return
    a.root.after([2500, 3000, 1200, 2500, 0][n], lambda: passo(n + 1))


a.root.after(800, lambda: passo(0))
a.rodar()
print("resultado:", resultado)
if "salvo" in resultado:
    print(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_name,width,height:format=duration",
                          "-of", "compact", resultado["salvo"]],
                         capture_output=True, text=True).stdout)
