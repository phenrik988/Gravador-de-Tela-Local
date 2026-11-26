"""Arrasta a barra pela alça com o mouse de verdade e confere se ela se moveu
(e se o app continua vivo). Mexe no cursor por ~2 s."""
import ctypes
import os
import sys
import threading
import time
from ctypes import wintypes

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import gravador  # noqa: E402

u = ctypes.windll.user32
a = gravador.App()
pos_original = list(a.cfg.get("pos_barra") or [])


def arrasta(x, y, dx):
    u.SetCursorPos(x, y)
    time.sleep(0.2)
    u.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.3)
    for i in range(1, 16):
        u.SetCursorPos(x + dx * i // 15, y)
        time.sleep(0.03)
    time.sleep(0.2)
    u.mouse_event(4, 0, 0, 0, 0)
    time.sleep(0.8)


def ret():
    r = wintypes.RECT()
    u.GetWindowRect(gravador.win.hwnd_de(a.root), ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def conferir(rotulo):
    w = gravador.win
    req = (a.root.winfo_reqwidth(), a.root.winfo_reqheight())
    ok = w.tamanho_janela(a.root) == req and \
        w.origem_cliente(a.root) == w.posicao(a.root)
    print(f"{rotulo}: janela {ret()} conteúdo {req} "
          f"{'OK' if ok else 'DIFERENTE'}")
    return ok


def roteiro():
    time.sleep(1.5)
    p = wintypes.POINT()
    u.GetCursorPos(ctypes.byref(p))
    conferir("início")
    x0, y0, w0, h0 = ret()
    alca = a.bar.winfo_children()[0]
    print("antes ", (x0, y0, w0, h0))
    for dx, dy in ((-150, 0), (150, 0), (300, -200), (-300, 200)):
        cx, cy = alca.winfo_rootx() + 7, alca.winfo_rooty() + 18
        u.SetCursorPos(cx, cy)
        time.sleep(0.2)
        u.mouse_event(2, 0, 0, 0, 0)
        time.sleep(0.2)
        for i in range(1, 21):
            u.SetCursorPos(cx + dx * i // 20, cy + dy * i // 20)
            time.sleep(0.02)
        u.mouse_event(4, 0, 0, 0, 0)
        time.sleep(0.5)
        print(f"arrasto {dx:+},{dy:+} ->", ret())
    u.SetCursorPos(p.x, p.y)
    print("salvo na config:", a.cfg.get("pos_barra"))
    conferir("depois de arrastar")
    a.root.after(0, a.minimizar)
    time.sleep(0.8)
    print("minimizada:", gravador.win.esta_minimizada(a.root))
    a.root.after(0, lambda: gravador.win.restaurar(a.root))
    time.sleep(0.8)
    conferir("depois de minimizar e voltar")
    a.root.after(0, a.root.destroy)


threading.Thread(target=roteiro, daemon=True).start()
a.rodar()
print("app terminou normal")
