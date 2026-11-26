"""Abre a barra, fotografa ela, a lista de fontes e o menu, e fecha."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import gravador  # noqa: E402
from PIL import ImageGrab  # noqa: E402

saida = sys.argv[1] if len(sys.argv) > 1 else "."
a = gravador.App()
a.cfg["mostrar_barra"] = True
a._aplicar_visibilidade()


def foto(nome, widgets):
    a.root.update()
    xs = [w.winfo_rootx() for w in widgets]
    ys = [w.winfo_rooty() for w in widgets]
    x2 = [w.winfo_rootx() + w.winfo_width() for w in widgets]
    y2 = [w.winfo_rooty() + w.winfo_height() for w in widgets]
    ImageGrab.grab(bbox=(min(xs) - 10, min(ys) - 10, max(x2) + 10,
                         max(y2) + 10), all_screens=True).save(
        os.path.join(saida, nome))


def passo1():
    foto("barra.png", [a.root])
    a.abrir_fontes()
    a.root.after(1500, passo2)


def passo2():
    foto("fontes.png", [a.root, a.popup])
    a.fechar_popup()
    a.abrir_menu()
    a.root.after(600, passo3)


def passo3():
    foto("menu.png", [a.root, a.popup])
    a.fechar_popup()
    a.cfg["mostrar_barra"] = False
    a.salvar()
    a.root.destroy()


a.root.after(1200, passo1)
a.rodar()
print("ok")
