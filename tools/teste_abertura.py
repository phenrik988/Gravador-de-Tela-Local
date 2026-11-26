"""Abre o app instalado pelo Explorer (como o ícone fixado) e vigia, a cada
~2 ms, toda janela visível do processo. Acusa qualquer janela que apareça
fora da barra final (o "quadrado piscando no canto")."""
import ctypes
import ctypes.wintypes as w
import os
import subprocess
import time

u = ctypes.windll.user32
EXE = "Gravador de Tela Local.exe"
LNK = os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu"
                   r"\Programs\Gravador de Tela Local.lnk")


def pids():
    r = subprocess.run(["tasklist", "/fi", f"imagename eq {EXE}", "/fo", "csv",
                        "/nh"], capture_output=True, text=True).stdout
    return {int(l.split('","')[1]) for l in r.splitlines() if EXE in l}


def janelas(alvos):
    achadas = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)
    def cb(h, _):
        p = w.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value in alvos and u.IsWindowVisible(h):
            r = w.RECT()
            u.GetWindowRect(h, ctypes.byref(r))
            a, fl = ctypes.c_ubyte(255), w.DWORD(0)
            ex = u.GetWindowLongW(h, -20)
            if ex & 0x80000:                                  # WS_EX_LAYERED
                u.GetLayeredWindowAttributes(h, None, ctypes.byref(a),
                                             ctypes.byref(fl))
                if not fl.value & 2:
                    a = ctypes.c_ubyte(255)
            b = ctypes.create_unicode_buffer(100)
            u.GetWindowTextW(h, b, 100)
            if r.right - r.left > 0 and a.value > 0:
                achadas.append((h, r.left, r.top, r.right - r.left,
                                r.bottom - r.top, a.value, b.value))
        return True

    u.EnumWindows(cb, 0)
    return achadas


for p in pids():
    subprocess.run(["taskkill", "/f", "/pid", str(p)], capture_output=True)
time.sleep(1)
subprocess.Popen(["explorer.exe", LNK])
vistas, t0, alvos = {}, time.time(), set()
while time.time() - t0 < 6:
    if not alvos or time.time() - t0 < 2:
        alvos = pids() or alvos
    for j in janelas(alvos):
        vistas.setdefault(j[1:], round(time.time() - t0, 3))
    time.sleep(0.002)

print("janelas visíveis que apareceram (x, y, larg, alt, opacidade, título):")
for k, t in sorted(vistas.items(), key=lambda kv: kv[1]):
    print(f"  {t:6.3f}s  {k}")
# tudo que apareceu tem que ser a barra já no lugar final (a última vista)
final = max(vistas, key=vistas.get) if vistas else None
extras = [k for k in vistas if k != final]
print("RESULTADO:", "OK, só a barra, direto no lugar" if final and not extras
      else f"PROBLEMA: {len(extras)} janela(s)/posição(ões) antes da final")
