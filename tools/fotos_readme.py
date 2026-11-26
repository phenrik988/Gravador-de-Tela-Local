"""Gera as imagens do README em docs/: barra parada, barra gravando e menu.

Cobre o monitor com um fundo neutro (nada da sua tela aparece), centraliza a
barra, simula o estado "gravando" só no visual (não grava nada) e não salva
nenhuma configuração.

Uso: python tools/fotos_readme.py
"""
import os
import sys
import time as _time
import tkinter as tk

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "app"))
import gravador  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageGrab, ImageTk  # noqa: E402

SAIDA = os.path.join(AQUI, "..", "docs")
os.makedirs(SAIDA, exist_ok=True)
MARGEM = 48

a = gravador.App()
a.cfg["mostrar_barra"] = True          # só nesta execução (não é salvo)
a._aplicar_visibilidade()
a.salvar = lambda *x, **k: None         # nada vai para o config.json
gravador.salvar_cfg = lambda *x, **k: None
# nomes genéricos no menu (não mostra usuário do Windows nem seus aparelhos)
a.cfg["pasta"] = r"C:\Users\Você\Videos\Gravador de Tela Local"
a.mics = ["Microfone (USB Microphone)", "Microfone (Webcam)"]
a.cfg["mic"] = a.mics[0]
a.cameras = ["Webcam HD"]
a.cfg["cam"] = a.cameras[0]
a.cfg["esconder_barra"] = True
a.cfg["fonte"] = {"tipo": "tela", "monitor": 1}
mon = next((m for m in a.mons if m["primary"]), a.mons[0])
pos_original = gravador.win.posicao(a.root)


def fundo_degrade(w, h):
    """Fundo escuro azul/roxo suave, no clima do Windows 11."""
    img = Image.new("RGB", (w, h))
    px = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        px.line([(0, y), (w, y)], fill=(int(22 + 30 * t), int(24 + 8 * t),
                                        int(48 + 40 * t)))
    brilho = Image.new("L", (w, h), 0)
    ImageDraw.Draw(brilho).ellipse((w * 0.25, h * 0.15, w * 0.75, h * 0.95),
                                   fill=90)
    brilho = brilho.filter(ImageFilter.GaussianBlur(min(w, h) // 5))
    roxo = Image.new("RGB", (w, h), (110, 60, 170))
    return Image.composite(roxo, img, brilho)


# fundo cobrindo o monitor inteiro, abaixo da barra (que é "sempre no topo")
fundo = tk.Toplevel(a.root)
fundo.overrideredirect(True)
fundo.geometry(f"{mon['w']}x{mon['h']}+{mon['x']}+{mon['y']}")
_img_fundo = ImageTk.PhotoImage(fundo_degrade(mon["w"], mon["h"]))
tk.Label(fundo, image=_img_fundo, bd=0).pack()
fundo.lift()

# barra no centro, um pouco abaixo do meio (o menu abre para cima)
bw, bh = a.root.winfo_width(), a.root.winfo_height()
cx = mon["x"] + (mon["w"] - bw) // 2
cy = mon["y"] + mon["h"] // 2 + 180
gravador.win.mover(a.root, cx, cy)


def foto(nome, widgets):
    a.root.update()
    xs = [w.winfo_rootx() for w in widgets]
    ys = [w.winfo_rooty() for w in widgets]
    x2 = [w.winfo_rootx() + w.winfo_width() for w in widgets]
    y2 = [w.winfo_rooty() + w.winfo_height() for w in widgets]
    ImageGrab.grab(bbox=(min(xs) - MARGEM, min(ys) - MARGEM,
                         max(x2) + MARGEM, max(y2) + MARGEM),
                   all_screens=True).save(os.path.join(SAIDA, nome))
    print("salvo", nome)


class _RelogioVermelho:
    """Faz o cronômetro piscar sempre no vermelho na hora da foto."""
    def __getattr__(self, n):
        return getattr(_time, n)

    @staticmethod
    def time():
        return 0.5


def passo1():
    a.root.focus_force()
    foto("barra.png", [a.root])
    # visual de "gravando" (estado falso; nenhum FFmpeg é iniciado)
    a.gravador.estado = "gravando"
    a.gravador.tempo = lambda: 83
    gravador.time = _RelogioVermelho()
    a.root.after(700, passo2)


def passo2():
    foto("gravando.png", [a.root])
    a.gravador.estado = "parado"
    gravador.time = _time
    a.rec.modo("parado")
    a.b_timer.glifo(gravador.G["timer"])
    a.root.after(400, passo3)


def passo3():
    a.root.focus_force()
    a.cameras = ["Webcam HD"]         # a lista real chega numa thread; regrava
    a.mics = ["Microfone (USB Microphone)", "Microfone (Webcam)"]
    a.abrir_menu()
    a.root.after(900, passo4)


def passo4():
    foto("menu.png", [a.root, a.popup])
    a.fechar_popup()
    gravador.win.mover(a.root, *pos_original)
    a.root.destroy()


a.root.after(1500, passo1)
a.rodar()
print("ok")
