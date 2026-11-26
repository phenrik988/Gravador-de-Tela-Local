"""Gravador de Tela Local — barra flutuante de gravação de tela.

F2 grava/para · F3 pausa/continua · F4 tira print.
O vídeo é salvo direto na pasta escolhida, sem editor e sem zoom.
"""
import ctypes
import json
import os
import sys

# Bibliotecas (Pillow, pyaudiowpatch) instaladas pelo build.ps1 dentro da pasta
# do app: o "Gravador de Tela Local.exe" roda como venv e não enxerga os
# pacotes do usuário.
_PACOTES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pacotes")
if os.path.isdir(_PACOTES):
    sys.path.insert(0, _PACOTES)

import queue  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
import threading  # noqa: E402
import time
import tkinter as tk
import tkinter.font as tkfont
from ctypes import wintypes
from tkinter import filedialog, messagebox

try:  # coordenadas reais de pixel em telas com escala
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

import motor  # noqa: E402
import win    # noqa: E402

APP = "Gravador de Tela Local"
CONFIG = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                      "GravadorTelaLocal", "config.json")
PASTA_PADRAO = os.path.join(os.path.expanduser("~"), "Videos",
                            "Gravador de Tela Local")
VK = {"F2": 0x71, "F3": 0x72, "F4": 0x73}

# cores
BAR = "#17181c"
CAMPO = "#1f2127"
LINHA = "#2c2e35"
HOVER = "#272a31"
SEL = "#24344d"
TEXTO = "#e6e7ea"
SUAVE = "#8b8f98"
APAGADO = "#4a4d55"
VERMELHO = "#f04452"
VERMELHO_H = "#ff5a67"
AZUL = "#5b9bff"
AMBAR = "#f5a524"
VERDE = "#4ade80"

ICONES = "Segoe Fluent Icons"
UI = "Segoe UI Variable Text"
UI_B = "Segoe UI Variable Text Semibold"

G = {"tela": "", "janela": "", "area": "",
     "baixo": "", "cima": "", "mic": "", "mic_off": "",
     "cam": "", "timer": "", "pausa": "", "play": "",
     "min": "", "fechar": "", "pasta": "",
     "pasta_ab": "", "check": "", "olho": ""}

CONTAGENS = [0, 3, 5, 10]
TAM_CAMERA = {"Pequena": 150, "Média": 200, "Grande": 270}


def carregar_cfg():
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def salvar_cfg(cfg):
    try:
        os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
        tmp = CONFIG + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, CONFIG)
    except Exception:
        pass


_IMAGENS = {}


def imagem(chave, w, h, desenho, fundo=BAR, transparente=False):
    """Desenha em 4× o tamanho e reduz: bordas lisas (o Canvas do Tk não
    suaviza círculos nem cantos)."""
    if chave in _IMAGENS:
        return _IMAGENS[chave]
    from PIL import Image, ImageDraw, ImageTk
    e = 4
    img = Image.new("RGBA" if transparente else "RGB", (w * e, h * e),
                    (0, 0, 0, 0) if transparente else fundo)
    desenho(ImageDraw.Draw(img), e)
    foto = ImageTk.PhotoImage(img.resize((w, h), Image.LANCZOS))
    _IMAGENS[chave] = foto
    return foto


def img_caixa(w, h, raio, cor, borda=None):
    def d(dr, e):
        dr.rounded_rectangle((0, 0, w * e - 1, h * e - 1), radius=raio * e,
                             fill=cor, outline=borda, width=e if borda else 0)
    return imagem(("caixa", w, h, raio, cor, borda), w, h, d)


def cortar_texto(texto, fonte, largura):
    f = tkfont.Font(font=fonte)
    if f.measure(texto) <= largura:
        return texto
    while texto and f.measure(texto + "…") > largura:
        texto = texto[:-1]
    return texto + "…"


def listar_cameras(ffmpeg):
    try:
        r = motor.rodar([ffmpeg, "-hide_banner", "-list_devices", "true",
                         "-f", "dshow", "-i", "dummy"], timeout=15)
        return re.findall(r'"([^"]+)" \(video\)', r.stderr or "")
    except Exception:
        return []


def dentro_de_algum_monitor(mons, x, y):
    return any(m["x"] <= x < m["x"] + m["w"] and m["y"] <= y < m["y"] + m["h"]
               for m in mons)


# --------------------------------------------------------------------------
# Atalhos globais
# --------------------------------------------------------------------------
def iniciar_atalhos(fila):
    falhas = []
    pronto = threading.Event()

    def laco():
        user32 = ctypes.windll.user32
        nomes = list(VK)
        for i, nome in enumerate(nomes, 1):
            if not user32.RegisterHotKey(None, i, 0x4000, VK[nome]):
                falhas.append(nome)
        pronto.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == 0x0312:
                fila.put(("atalho", nomes[msg.wParam - 1]))

    threading.Thread(target=laco, daemon=True).start()
    pronto.wait(2)
    return falhas


# --------------------------------------------------------------------------
# Peças da barra
# --------------------------------------------------------------------------
class Dica:
    """Balãozinho com o nome do botão (aparece depois de 0,6 s parado)."""

    def __init__(self, widget, texto):
        self.widget, self.texto = widget, texto
        self.janela = self.id = None
        widget.bind("<Enter>", self._agendar, add="+")
        widget.bind("<Leave>", self._fechar, add="+")
        widget.bind("<ButtonPress>", self._fechar, add="+")

    def _agendar(self, e=None):
        self._fechar()
        self.id = self.widget.after(600, self._abrir)

    def _abrir(self):
        texto = self.texto() if callable(self.texto) else self.texto
        if not texto:
            return
        w = self.janela = tk.Toplevel(self.widget)
        w.withdraw()                     # só aparece já no lugar certo
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        tk.Label(w, text=texto, bg="#2a2c33", fg=TEXTO, font=(UI, 9),
                 padx=8, pady=4).pack()
        w.update_idletasks()
        x = self.widget.winfo_rootx() + (self.widget.winfo_width()
                                         - w.winfo_reqwidth()) // 2
        y = self.widget.winfo_rooty() - w.winfo_reqheight() - 8
        if y < 0:
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 8
        w.geometry(f"+{x}+{y}")
        w.deiconify()
        win.fora_da_gravacao(w)

    def _fechar(self, e=None):
        if self.id:
            self.widget.after_cancel(self.id)
            self.id = None
        if self.janela is not None:
            self.janela.destroy()
            self.janela = None


class Icone(tk.Canvas):
    def __init__(self, pai, glifo, cmd, tam=36, fonte=(ICONES, 13), dica=None):
        super().__init__(pai, width=tam, height=tam, bg=BAR, bd=0,
                         highlightthickness=0, cursor="hand2")
        self.cmd, self.tam, self.ativo = cmd, tam, True
        self.img_hover = img_caixa(tam, tam, 10, HOVER)
        self.fundo = self.create_image(0, 0, anchor="nw")
        self.txt = self.create_text(tam / 2, tam / 2, text=glifo, font=fonte,
                                    fill=TEXTO)
        self.img_risco = {c: self._risco(c) for c in (TEXTO, APAGADO)}
        self.risco = self.create_image(0, 0, anchor="nw", state="hidden",
                                       image=self.img_risco[TEXTO])
        self.selo = self.create_text(tam - 6, tam - 7, text="",
                                     font=(UI_B, 7), fill=AZUL)
        self.bind("<Enter>", lambda e: self._hover(True), add="+")
        self.bind("<Leave>", lambda e: self._hover(False), add="+")
        self.bind("<ButtonRelease-1>", self._clique)
        if dica:
            Dica(self, dica)

    def _risco(self, cor):
        t = self.tam

        def d(dr, e):
            for cor_l, larg in ((BAR, 5), (cor, 2)):
                dr.line((t * .27 * e, t * .27 * e, t * .73 * e, t * .73 * e),
                        fill=cor_l, width=larg * e)
        return imagem(("risco", t, cor), t, t, d, transparente=True)

    def _hover(self, sim):
        self.itemconfigure(self.fundo, image=self.img_hover
                           if sim and self.ativo else "")

    def _clique(self, e):
        if self.ativo and 0 <= e.x <= self.tam and 0 <= e.y <= self.tam:
            self.cmd()

    def glifo(self, g):
        self.itemconfigure(self.txt, text=g)

    def riscado(self, sim):
        self.itemconfigure(self.risco, state="normal" if sim else "hidden")

    def marcar(self, texto):
        self.itemconfigure(self.selo, text=texto)

    def habilitar(self, sim):
        self.ativo = sim
        cor = TEXTO if sim else APAGADO
        self.itemconfigure(self.txt, fill=cor)
        self.itemconfigure(self.risco, image=self.img_risco[cor])
        self.configure(cursor="hand2" if sim else "arrow")
        if not sim:
            self._hover(False)


class BotaoRec(tk.Canvas):
    def __init__(self, pai, cmd, tam=44, dica=None):
        super().__init__(pai, width=tam, height=tam, bg=BAR, bd=0,
                         highlightthickness=0, cursor="hand2")
        self.cmd, self.tam = cmd, tam
        self.hover, self.m = False, None
        self.img = self.create_image(0, 0, anchor="nw")
        self.txt = self.create_text(tam / 2, tam / 2, text="", fill="white",
                                    font=(UI_B, 14))
        self.modo("parado")
        self.bind("<Enter>", lambda e: self._hover(True), add="+")
        self.bind("<Leave>", lambda e: self._hover(False), add="+")
        self.bind("<ButtonRelease-1>", lambda e: self.cmd())
        if dica:
            Dica(self, dica)

    def _hover(self, sim):
        self.hover = sim
        self._desenhar()

    def _desenhar(self):
        t = self.tam
        cor = "#3a3d45" if self.m == "salvando" else (
            VERMELHO_H if self.hover else VERMELHO)
        miolo = {"parado": "bola", "gravando": "quadrado"}.get(self.m, "")

        def d(dr, e):
            dr.ellipse((2 * e, 2 * e, (t - 2) * e, (t - 2) * e), fill=cor)
            c = t * e / 2
            if miolo == "bola":
                dr.ellipse((c - 8 * e, c - 8 * e, c + 8 * e, c + 8 * e),
                           fill="white")
            elif miolo == "quadrado":
                dr.rounded_rectangle((c - 7 * e, c - 7 * e, c + 7 * e,
                                      c + 7 * e), radius=3 * e, fill="white")
        self.itemconfigure(self.img, image=imagem(("rec", t, cor, miolo),
                                                  t, t, d))

    def modo(self, m):
        if m == self.m and m != "contando":
            return
        self.m = m
        self.itemconfigure(self.txt, text="…" if m == "salvando" else "")
        self._desenhar()

    def numero(self, n):
        self.itemconfigure(self.txt, text=str(n))


class BotaoFonte(tk.Canvas):
    """'[ícone] Tela 2  ⌄' — vira o cronômetro durante a gravação."""
    L, A = 168, 38

    def __init__(self, pai, cmd):
        super().__init__(pai, width=self.L, height=self.A, bg=BAR, bd=0,
                         highlightthickness=0, cursor="hand2")
        self.cmd = cmd
        self.img_normal = img_caixa(self.L, self.A, 10, CAMPO, LINHA)
        self.img_hover = img_caixa(self.L, self.A, 10, HOVER, LINHA)
        self.caixa = self.create_image(0, 0, anchor="nw",
                                       image=self.img_normal)
        self.ic = self.create_text(20, self.A / 2, font=(ICONES, 12),
                                   fill=TEXTO)
        self.txt = self.create_text(38, self.A / 2, anchor="w",
                                    font=(UI_B, 10), fill=TEXTO)
        self.seta = self.create_text(self.L - 18, self.A / 2, text=G["baixo"],
                                     font=(ICONES, 9), fill=SUAVE)
        self.gravando = False
        self._ultimo = None
        self.bind("<Enter>", lambda e: not self.gravando and
                  self.itemconfigure(self.caixa, image=self.img_hover))
        self.bind("<Leave>", lambda e: self.itemconfigure(
            self.caixa, image=self.img_normal))
        self.bind("<ButtonRelease-1>",
                  lambda e: not self.gravando and self.cmd())
        Dica(self, lambda: None if self.gravando else "O que gravar")

    def mostrar_fonte(self, glifo, texto, aberto=False):
        chave = ("fonte", glifo, texto, aberto)
        if chave == self._ultimo:
            return
        self._ultimo = chave
        self.gravando = False
        self.configure(cursor="hand2")
        self.itemconfigure(self.ic, text=glifo, fill=TEXTO, font=(ICONES, 12))
        self.itemconfigure(self.txt, text=cortar_texto(texto, (UI_B, 10),
                                                       self.L - 70),
                           fill=TEXTO)
        self.itemconfigure(self.seta, text=G["cima"] if aberto
                           else G["baixo"], state="normal")

    def mostrar_tempo(self, texto, cor):
        chave = ("tempo", texto, cor)
        if chave == self._ultimo:
            return
        self._ultimo = chave
        self.gravando = True
        self.configure(cursor="arrow")
        self.itemconfigure(self.caixa, image=self.img_normal)
        self.itemconfigure(self.ic, text="●", fill=cor, font=(UI, 12))
        self.itemconfigure(self.txt, text=texto, fill=TEXTO)
        self.itemconfigure(self.seta, state="hidden")


# --------------------------------------------------------------------------
# Janelinhas flutuantes
# --------------------------------------------------------------------------
class Popup(tk.Toplevel):
    def __init__(self, app, largura, altura_max=520):
        super().__init__(app.root)
        self.app = app
        self.largura, self.altura_max = largura, altura_max
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=BAR)
        self.cv = tk.Canvas(self, bg=BAR, highlightthickness=0, bd=0,
                            width=largura, yscrollincrement=12)
        self.cv.pack(side="left", fill="both", expand=True)
        self.corpo = tk.Frame(self.cv, bg=BAR, padx=8, pady=8)
        self.cv.create_window(0, 0, window=self.corpo, anchor="nw",
                              width=largura)
        # o Toplevel recebe a rodinha de todos os filhos (bindtags)
        self.bind("<MouseWheel>", self._rolar)
        self.bind("<Escape>", lambda e: app.fechar_popup())

    def _rolar(self, e):
        self.cv.yview_scroll(int(-e.delta / 60), "units")

    def mostrar(self, ancora):
        self.corpo.update_idletasks()
        total = self.corpo.winfo_reqheight()
        alt = min(total, self.altura_max)
        self.cv.configure(height=alt, scrollregion=(0, 0, self.largura,
                                                    total))
        bar = self.app.bar
        bx, by = ancora.winfo_rootx(), bar.winfo_rooty()
        mon = motor.monitor_da_regiao(self.app.mons, bx, by, 1, 1)
        y = by - alt - 10
        if y < mon["y"]:
            y = by + bar.winfo_height() + 10
        x = min(max(bx, mon["x"] + 8), mon["x"] + mon["w"] - self.largura - 8)
        self.geometry(f"{self.largura}x{alt}+{x}+{y}")
        self.deiconify()
        win.cantos_arredondados(self)
        win.fora_da_gravacao(self, not self.app.cfg.get("mostrar_barra"))
        self.focus_force()

    def titulo(self, texto):
        tk.Label(self.corpo, text=texto.upper(), bg=BAR, fg=SUAVE,
                 font=(UI_B, 8), anchor="w").pack(fill="x", padx=8,
                                                  pady=(8, 4))

    def linha(self, glifo, texto, cmd, sub=None, marcado=False,
              selecionado=False, imagem=None):
        bg = SEL if selecionado else BAR
        f = tk.Frame(self.corpo, bg=bg, cursor="hand2", padx=8, pady=6)
        f.pack(fill="x", pady=1)
        if imagem is not None:
            ic = tk.Label(f, image=imagem, bg=bg, bd=0)
        else:
            ic = tk.Label(f, text=glifo or "", font=(ICONES, 11), bg=bg,
                          fg=AZUL if marcado else TEXTO, width=2)
        ic.pack(side="left", padx=(0, 10))
        col = tk.Frame(f, bg=bg)
        col.pack(side="left", fill="x", expand=True)
        largura = self.largura - (110 if imagem is not None else 80)
        t = tk.Label(col, text=cortar_texto(texto, (UI, 10), largura),
                     bg=bg, fg=TEXTO, font=(UI, 10), anchor="w")
        t.pack(fill="x")
        partes = [f, ic, col, t]
        if sub:
            s = tk.Label(col, text=cortar_texto(sub, (UI, 8), largura),
                         bg=bg, fg=SUAVE, font=(UI, 8), anchor="w")
            s.pack(fill="x")
            partes.append(s)
        if marcado:
            m = tk.Label(f, text=G["check"], font=(ICONES, 10), bg=bg, fg=AZUL)
            m.pack(side="right")
            partes.append(m)

        def cor(c):
            for p in partes:
                p.configure(bg=c)

        for p in partes:
            p.bind("<Enter>", lambda e: cor(SEL if selecionado else HOVER))
            p.bind("<Leave>", lambda e: cor(bg))
            p.bind("<ButtonRelease-1>", lambda e: cmd())
        return ic


class Toast(tk.Toplevel):
    def __init__(self, app, texto, cor=TEXTO, botoes=(), segundos=5):
        super().__init__(app.root)
        self.withdraw()                  # só aparece já no lugar certo
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=BAR)
        f = tk.Frame(self, bg=BAR, padx=14, pady=10)
        f.pack()
        tk.Label(f, text=texto, bg=BAR, fg=cor, font=(UI, 10),
                 wraplength=440, justify="left").pack(side="left")
        for rotulo, acao in botoes:
            b = tk.Label(f, text=rotulo, bg=CAMPO, fg=TEXTO, font=(UI_B, 9),
                         padx=10, pady=4, cursor="hand2")
            b.pack(side="left", padx=(10, 0))
            b.bind("<ButtonRelease-1>",
                   lambda e, a=acao: (self.destroy(), a()))
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        if win.esta_minimizada(app.root) or not app.root.winfo_viewable():
            # barra escondida: canto inferior direito da tela principal
            tx, ty, tw, th = app.mons[0]["trabalho"]
            x, y = tx + tw - w - 24, ty + th - h - 24
        else:
            bar = app.bar
            x = bar.winfo_rootx() + (bar.winfo_width() - w) // 2
            y = bar.winfo_rooty() - h - 10
            mon = motor.monitor_da_regiao(app.mons, bar.winfo_rootx(),
                                          bar.winfo_rooty(), 1, 1)
            if y < mon["y"]:
                y = bar.winfo_rooty() + bar.winfo_height() + 10
        self.geometry(f"+{x}+{y}")
        self.deiconify()
        win.cantos_arredondados(self)
        win.fora_da_gravacao(self)
        self.after(int(segundos * 1000), self._sumir)

    def _sumir(self):
        try:
            self.destroy()
        except Exception:
            pass


class Contagem(tk.Toplevel):
    def __init__(self, app, alvo, segundos, ao_fim):
        super().__init__(app.root)
        self.app, self.n, self.ao_fim = app, segundos, ao_fim
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.92)
        self.configure(bg=BAR)
        t = 170
        x = alvo["x"] + (alvo["w"] - t) // 2
        y = alvo["y"] + (alvo["h"] - t) // 2
        self.geometry(f"{t}x{t}+{x}+{y}")
        self.lbl = tk.Label(self, text=str(self.n), bg=BAR, fg="white",
                            font=(UI_B, 64))
        self.lbl.pack(expand=True, fill="both")
        self.deiconify()
        win.cantos_arredondados(self, None)
        win.fora_da_gravacao(self)
        self.after(1000, self._tic)

    def _tic(self):
        if not self.winfo_exists():
            return
        self.n -= 1
        self.app.rec.numero(self.n if self.n > 0 else "")
        if self.n <= 0:
            self.destroy()
            self.ao_fim()
        else:
            self.lbl.configure(text=str(self.n))
            self.after(1000, self._tic)


class Borda:
    """Moldura em volta da área gravada (fica do lado de fora e não aparece
    no vídeo)."""

    def __init__(self, root):
        self.partes = []
        self.atual = None
        for _ in range(4):
            w = tk.Toplevel(root)
            w.withdraw()                 # antes de tudo: não pisca no canto
            w.overrideredirect(True)
            w.attributes("-topmost", True)
            w.configure(bg=VERMELHO)
            self.partes.append(w)

    def mostrar(self, r, cor=VERMELHO):
        chave = (r["x"], r["y"], r["w"], r["h"], cor)
        if chave == self.atual:
            return
        self.atual = chave
        t = 2
        x, y, w, h = r["x"], r["y"], r["w"], r["h"]
        geo = [(w + 2 * t, t, x - t, y - t), (w + 2 * t, t, x - t, y + h),
               (t, h, x - t, y), (t, h, x + w, y)]
        for p, (gw, gh, gx, gy) in zip(self.partes, geo):
            p.configure(bg=cor)
            p.geometry(f"{gw}x{gh}+{gx}+{gy}")
            p.deiconify()
            p.lift()
            win.fora_da_gravacao(p)

    def esconder(self):
        if self.atual is None:
            return
        self.atual = None
        for p in self.partes:
            p.withdraw()


class SeletorRegiao:
    def __init__(self, root, mons, ao_escolher):
        self.ao_escolher = ao_escolher
        x0 = min(m["x"] for m in mons)
        y0 = min(m["y"] for m in mons)
        x1 = max(m["x"] + m["w"] for m in mons)
        y1 = max(m["y"] + m["h"] for m in mons)
        self.ox, self.oy = x0, y0
        self.win = tk.Toplevel(root)
        self.win.attributes("-alpha", 0.0)   # não pisca antes de cobrir a tela
        self.win.overrideredirect(True)
        self.win.geometry(f"{x1 - x0}x{y1 - y0}+{x0}+{y0}")
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.35)
        self.win.configure(bg="black")
        self.cv = tk.Canvas(self.win, bg="black", highlightthickness=0,
                            cursor="crosshair")
        self.cv.pack(fill="both", expand=True)
        for m in mons:
            self.cv.create_text(m["x"] - x0 + m["w"] / 2, m["y"] - y0 + 60,
                                fill="white", font=(UI_B, 16),
                                text="Arraste para escolher a área  ·  "
                                     "Esc cancela")
        self.ret = self.txt = self.ini = None
        self.cv.bind("<ButtonPress-1>", lambda e: setattr(self, "ini",
                                                          (e.x, e.y)))
        self.cv.bind("<B1-Motion>", self._move)
        self.cv.bind("<ButtonRelease-1>", self._up)
        self.cv.bind("<Button-3>", lambda e: self._fim(None))
        self.win.bind("<Escape>", lambda e: self._fim(None))
        self.win.focus_force()

    def _move(self, e):
        if not self.ini:
            return
        x, y = self.ini
        if self.ret:
            self.cv.delete(self.ret)
            self.cv.delete(self.txt)
        self.ret = self.cv.create_rectangle(x, y, e.x, e.y, outline=VERMELHO,
                                            width=3, fill="white")
        self.txt = self.cv.create_text(min(x, e.x) + 8, min(y, e.y) - 14,
                                       anchor="w", fill="white",
                                       font=(UI_B, 12),
                                       text=f"{abs(e.x - x)} × {abs(e.y - y)}")

    def _up(self, e):
        if not self.ini:
            return
        x, y = self.ini
        r = (min(x, e.x) + self.ox, min(y, e.y) + self.oy,
             abs(e.x - x), abs(e.y - y))
        self._fim(r if r[2] > 20 and r[3] > 20 else None)

    def _fim(self, r):
        if self.win is None:
            return
        self.win.destroy()
        self.win = None
        self.ao_escolher(r)


class BolhaCamera:
    """Webcam numa bolinha redonda na tela. Ela aparece no vídeo porque está
    na tela (como no Loom). Arraste para mudar de lugar.

    Usa uma janela com transparência por pixel: borda lisa, sem serrilhado."""

    def __init__(self, app, dispositivo, tamanho):
        from PIL import Image, ImageDraw
        self.app = app
        self.T = t = tamanho
        self.quadro = None
        self.vivo = True
        e = 4
        grande = Image.new("L", (t * e, t * e), 0)
        ImageDraw.Draw(grande).ellipse((e, e, (t - 1) * e, (t - 1) * e),
                                       fill=255)
        self.mascara = grande.resize((t, t), Image.LANCZOS)
        anel = Image.new("RGBA", (t * e, t * e), (0, 0, 0, 0))
        ImageDraw.Draw(anel).ellipse((e, e, (t - 1) * e, (t - 1) * e),
                                     outline=(255, 255, 255, 235),
                                     width=3 * e)
        self.anel = anel.resize((t, t), Image.LANCZOS)

        self.w = tk.Toplevel(app.root)
        self.w.overrideredirect(True)
        self.w.attributes("-topmost", True)
        self.w.configure(bg="black", cursor="fleur")
        pos = app.cfg.get("cam_pos")
        if not pos or not dentro_de_algum_monitor(app.mons, pos[0] + t // 2,
                                                  pos[1] + t // 2):
            tx, ty, tw, th = app.mons[0]["trabalho"]
            pos = [tx + tw - t - 40, ty + th - t - 40]
        self.w.geometry(f"{t}x{t}+{pos[0]}+{pos[1]}")
        self.w.update_idletasks()
        win.tornar_camada(self.w)
        self._placeholder()
        self._arrasto = win.Arrasto(self.w, self.w, self._soltou)

        if dispositivo.startswith("teste:"):          # usado pelos testes
            entrada = ["-re", "-f", "lavfi", "-i",
                       "testsrc2=size=640x480:rate=30"]
        else:
            entrada = ["-f", "dshow", "-rtbufsize", "64M", "-i",
                       f"video={dispositivo}"]
        cmd = ([app.ffmpeg, "-hide_banner", "-loglevel", "error"] + entrada +
               ["-vf", f"crop='min(iw,ih)':'min(iw,ih)',scale={t}:{t},hflip",
                "-r", "30", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
        self.p = motor.vincular(subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=motor.CREATE_NO_WINDOW))
        threading.Thread(target=self._ler, daemon=True).start()
        self._atualizar()

    def _placeholder(self):
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (self.T, self.T), (35, 37, 44))
        ImageDraw.Draw(img).text((self.T / 2 - 42, self.T / 2 - 6),
                                 "abrindo câmera…", fill=(150, 150, 160))
        self._mostrar(img)

    def _mostrar(self, img):
        rgba = img.convert("RGBA")
        rgba.putalpha(self.mascara)
        rgba.alpha_composite(self.anel)
        win.pintar_camada(self.w, rgba)

    def _ler(self):
        from PIL import Image
        n = self.T * self.T * 3
        while self.vivo:
            dados = self.p.stdout.read(n)
            if not dados or len(dados) < n:
                break
            self.quadro = Image.frombytes("RGB", (self.T, self.T), dados)
        if self.vivo:
            erro = self.p.stderr.read().decode("utf-8", "replace")
            self.app.fila.put(("camera_erro", erro.strip()[-300:]))

    def _atualizar(self):
        if not self.vivo:
            return
        q, self.quadro = self.quadro, None
        if q is not None:
            try:
                self._mostrar(q)
            except Exception:
                pass
        self.w.after(33, self._atualizar)

    def _soltou(self, x, y):
        self.app.cfg["cam_pos"] = [x, y]
        salvar_cfg(self.app.cfg)

    def fechar(self):
        self.vivo = False
        try:
            self.p.kill()
        except Exception:
            pass
        try:
            self.w.destroy()
        except Exception:
            pass


# --------------------------------------------------------------------------
# App
# --------------------------------------------------------------------------
class App:
    def __init__(self):
        self.fila = queue.Queue()
        self.root = tk.Tk()
        # invisível e sem moldura desde o primeiro instante: senão o Windows
        # mostra por um piscar a janela padrão do Tk no canto da tela
        self.root.attributes("-alpha", 0.0)
        self.root.overrideredirect(True)
        self.root.title(APP)
        self.root.configure(bg=BAR)
        self.root.resizable(False, False)
        self.root.attributes("-topmost", True)
        self._icone()

        self.ffmpeg = motor.achar_ffmpeg()
        if not self.ffmpeg:
            messagebox.showerror(APP, "FFmpeg não encontrado.\n\nInstale com:\n"
                                      "winget install Gyan.FFmpeg")
            sys.exit(1)

        self.cfg = carregar_cfg()
        self.cfg.setdefault("pasta", PASTA_PADRAO)
        # janela escolhida numa sessão anterior não vale mais (o Windows
        # reaproveita os identificadores): volta para a tela
        f = self.cfg.get("fonte") or {}
        if f.get("tipo") not in ("tela", "regiao") or (
                f.get("tipo") == "regiao" and not f.get("rect")):
            self.cfg["fonte"] = {"tipo": "tela", "monitor": 1,
                                 "rect": f.get("rect")}
        self.mons = motor.listar_monitores()
        self.mics, self.cameras, self.tem_loopback = [], [], True
        self.gravador = motor.Gravador(self.ffmpeg, self._avisar)
        self.borda = Borda(self.root)
        self.popup = None
        self.popup_tipo = None
        self.bolha = None
        self.contagem = None
        self.toast = None
        self.escondida = False
        self.imagens = {}

        # sem moldura de verdade (o Tk sabe disso e não calcula moldura
        # fantasma); ícone na barra de tarefas e minimizar vêm do Windows
        self._montar()
        self._posicionar()
        self.root.update_idletasks()
        win.barra_de_tarefas(self.root)
        self.root.withdraw()
        self.root.deiconify()       # o Windows relê o estilo e mostra o ícone
        win.cantos_arredondados(self.root)
        self._aplicar_visibilidade()
        self.root.update_idletasks()
        self.root.attributes("-alpha", 1.0)   # só agora, pronta e no lugar

        self._carregar_audio()
        threading.Thread(target=self._fundo_inicial, daemon=True).start()
        falhas = iniciar_atalhos(self.fila)
        if falhas:
            self.root.after(800, lambda: self.avisar_toast(
                "Atalho em uso por outro programa: " + ", ".join(falhas),
                SUAVE))
        self.root.protocol("WM_DELETE_WINDOW", self._sair)
        self.root.bind("<Map>", self._ao_mapear)
        self.root.after(50, self._loop)
        self._atualizar_tudo()
        if self.cfg.get("cam_on") and self.cfg.get("cam"):
            self.root.after(300, self._abrir_bolha)
        self.root.after(1500, self._oferecer_recuperacao)

    # ---- montagem ---------------------------------------------------------
    def _icone(self):
        c = os.path.join(motor.pasta_base(), "gravador.ico")
        if os.path.isfile(c):
            try:
                self.root.iconbitmap(c)
            except Exception:
                pass

    def _montar(self):
        self.bar = tk.Frame(self.root, bg=BAR, padx=10, pady=9)
        self.bar.pack()

        alca = tk.Canvas(self.bar, width=14, height=36, bg=BAR, bd=0,
                         highlightthickness=0, cursor="fleur")

        def pontos(dr, e):
            for i in range(3):
                for j in range(2):
                    dr.ellipse(((3 + j * 6) * e, (10 + i * 6) * e,
                                (6.2 + j * 6) * e, (13.2 + i * 6) * e),
                               fill="#5a5d66")
        self._img_alca = imagem("alca", 14, 36, pontos)
        alca.create_image(0, 0, anchor="nw", image=self._img_alca)
        alca.pack(side="left", padx=(0, 10))
        alca.bind("<ButtonPress-1>", lambda e: self.fechar_popup())
        self._arrasto = win.Arrasto(self.root, alca, self._soltou)
        Dica(alca, "Arrastar")

        self.b_fonte = BotaoFonte(self.bar, self.abrir_fontes)
        self.b_fonte.pack(side="left")

        tk.Frame(self.bar, width=22, bg=BAR).pack(side="left")
        self.b_mic = Icone(self.bar, G["mic"], self.alternar_mic,
                           dica=lambda: "Microfone: " + (
                               "ligado" if self._mic_ligado() else "desligado"))
        self.b_mic.pack(side="left", padx=2)
        self.b_cam = Icone(self.bar, G["cam"], self.alternar_cam,
                           dica=lambda: "Câmera: " + (
                               "ligada" if self.bolha else "desligada"))
        self.b_cam.pack(side="left", padx=2)
        self.b_timer = Icone(self.bar, G["timer"], self.timer_ou_pausa,
                             dica=self._dica_timer)
        self.b_timer.pack(side="left", padx=2)
        tk.Frame(self.bar, width=8, bg=BAR).pack(side="left")
        self.rec = BotaoRec(self.bar, self.gravar_parar, dica=lambda: (
            "Gravar (F2)" if self.gravador.estado == "parado"
            else "Parar e salvar (F2)"))
        self.rec.pack(side="left")
        tk.Frame(self.bar, width=18, bg=BAR).pack(side="left")
        self.b_mais = Icone(self.bar, "⋮", self.abrir_menu,
                            fonte=(UI_B, 15), dica="Opções")
        self.b_mais.pack(side="left", padx=2)
        Icone(self.bar, G["min"], self.minimizar, fonte=(ICONES, 11),
              dica="Minimizar").pack(side="left", padx=2)
        Icone(self.bar, G["fechar"], self._sair, fonte=(ICONES, 11),
              dica="Fechar").pack(side="left", padx=2)

    def _dica_timer(self):
        est = self.gravador.estado
        if est == "gravando":
            return "Pausar (F3)"
        if est == "pausado":
            return "Continuar (F3)"
        n = self.cfg.get("contagem", 0)
        return f"Contagem antes de gravar: {n} s" if n else \
            "Contagem antes de gravar: desligada"

    def _tamanho(self):
        self.root.update_idletasks()
        return self.root.winfo_reqwidth(), self.root.winfo_reqheight()

    def _posicionar(self):
        w, h = self._tamanho()
        pos = self.cfg.get("pos_barra")
        if pos and dentro_de_algum_monitor(self.mons, pos[0] + 20,
                                           pos[1] + 10):
            x, y = pos
        else:
            tx, ty, tw, th = self.mons[0]["trabalho"]
            x, y = tx + (tw - w) // 2, ty + th - h - 40
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self._pos_inicial = (x, y)

    def _soltou(self, x, y):
        self.cfg["pos_barra"] = [x, y]
        salvar_cfg(self.cfg)

    def minimizar(self):
        self.fechar_popup()
        win.minimizar(self.root)

    def _ao_mapear(self, e):
        if e.widget is self.root:
            self.root.after(30, self._aplicar_visibilidade)

    def _aplicar_visibilidade(self):
        win.fora_da_gravacao(self.root, not self.cfg.get("mostrar_barra"))

    # ---- dados de fundo ---------------------------------------------------
    def _fundo_inicial(self):
        self.fila.put(("cameras", listar_cameras(self.ffmpeg)))
        motor.mapear_dxgi(self.ffmpeg, self.mons)

    def _carregar_audio(self):
        try:
            self.tem_loopback, self.mics, padrao = motor.listar_audio()
        except Exception:
            self.tem_loopback, self.mics, padrao = False, [], None
        if self.cfg.get("mic") not in self.mics:
            self.cfg["mic"] = padrao if padrao in self.mics else (
                self.mics[0] if self.mics else None)
        self.cfg.setdefault("mic_on", True)
        self.cfg.setdefault("som_pc", True)
        if not self.tem_loopback:
            self.cfg["som_pc"] = False

    def _mic_ligado(self):
        return bool(self.cfg.get("mic_on") and self.cfg.get("mic"))

    def salvar(self):
        salvar_cfg(self.cfg)

    def _oferecer_recuperacao(self):
        sessoes = motor.sessoes_interrompidas()
        if not sessoes:
            return
        n = len(sessoes)

        def recuperar():
            self.avisar_toast("Recuperando gravação…", SUAVE, segundos=60)

            def trabalho():
                for s in sessoes:
                    try:
                        destino = motor.recuperar(self.ffmpeg, s)
                        self.fila.put(("salvo", destino))
                    except Exception as e:
                        self.fila.put(("erro", f"Não consegui recuperar:\n{e}"))
            threading.Thread(target=trabalho, daemon=True).start()

        def descartar():
            import shutil
            for s in sessoes:
                shutil.rmtree(s, ignore_errors=True)

        self.avisar_toast(
            "Encontrei " + ("uma gravação interrompida" if n == 1 else
                            f"{n} gravações interrompidas") +
            " (o app fechou no meio).", AMBAR, segundos=30,
            botoes=[("Recuperar", recuperar), ("Descartar", descartar)])

    # ---- avisos -----------------------------------------------------------
    def avisar_toast(self, texto, cor=TEXTO, botoes=(), segundos=5):
        if self.toast is not None:
            try:
                self.toast.destroy()
            except Exception:
                pass
        self.toast = Toast(self, texto, cor, botoes, segundos)

    # ---- estado visual ----------------------------------------------------
    def _texto_fonte(self):
        f = self.cfg["fonte"]
        if f["tipo"] == "janela":
            return G["janela"], f.get("titulo", "Janela")
        if f["tipo"] == "regiao" and f.get("rect"):
            r = f["rect"]
            return G["area"], f"Área {r['w']}×{r['h']}"
        num = min(max(f.get("monitor", 1), 1), len(self.mons))
        return G["tela"], f"Tela {num}"

    def _atualizar_tudo(self):
        est = self.gravador.estado
        parado = est == "parado" and not self.contagem
        if parado:
            g, t = self._texto_fonte()
            self.b_fonte.mostrar_fonte(g, t, self.popup_tipo == "fontes")
            self.rec.modo("parado")
            n = self.cfg.get("contagem", 0)
            self.b_timer.glifo(G["timer"])
            self.b_timer.marcar(f"{n}s" if n else "")
            self.b_timer.habilitar(True)
        elif self.contagem:
            self.rec.modo("contando")
        self.b_mic.glifo(G["mic"] if self._mic_ligado() else G["mic_off"])
        self.b_cam.riscado(not self.bolha)
        for b in (self.b_mic, self.b_cam):
            b.habilitar(parado)
        f = self.cfg["fonte"]
        if parado and f["tipo"] == "regiao" and f.get("rect"):
            r = self._alvo_seguro()
            if r:
                self.borda.mostrar(r[2], "#5b6170")
            else:
                self.borda.esconder()
        elif parado:
            self.borda.esconder()

    # ---- fontes (tela / área / janela) ------------------------------------
    def abrir_fontes(self):
        if self.contagem or self.gravador.estado != "parado":
            return
        if self.popup_tipo == "fontes":
            self.fechar_popup()
            return
        self.fechar_popup()
        p = Popup(self, 330, 460)
        self.popup, self.popup_tipo = p, "fontes"
        f = self.cfg["fonte"]
        vazio = self._img_vazia()

        p.titulo("Telas")
        for m in self.mons:
            nome = f"Tela {m['numero']}" + (" (principal)" if m["primary"]
                                            else "")
            sel = f["tipo"] == "tela" and f.get("monitor") == m["numero"]
            ic = p.linha(None, nome, lambda m=m: self._escolher_tela(m),
                         sub=f"{m['w']}×{m['h']}", selecionado=sel,
                         imagem=self.imagens.get(("tela", m["numero"]), vazio))
            self._pedir_miniatura(("tela", m["numero"]), ic)

        p.titulo("Área")
        sub = "Arraste para marcar"
        if f.get("rect"):
            r = f["rect"]
            sub = f"Última: {r['w']}×{r['h']}  ·  clique para marcar outra"
        p.linha(G["area"], "Selecionar área…", self._escolher_area, sub=sub,
                selecionado=f["tipo"] == "regiao")

        janelas = win.listar_janelas()
        if janelas:
            p.titulo("Janelas")
        for j in janelas:
            sel = f["tipo"] == "janela" and f.get("hwnd") == j["hwnd"]
            ic = p.linha(None, j["titulo"],
                         lambda j=j: self._escolher_janela(j), sub="Janela",
                         selecionado=sel,
                         imagem=self.imagens.get(("janela", j["hwnd"]), vazio))
            self._pedir_miniatura(("janela", j["hwnd"]), ic)
        p.mostrar(self.b_fonte)
        self._atualizar_tudo()

    def _img_vazia(self):
        if "vazia" not in self.imagens:
            self.imagens["vazia"] = tk.PhotoImage(width=64, height=36)
            self.imagens["vazia"].put("#1e2026", to=(0, 0, 64, 36))
        return self.imagens["vazia"]

    def _pedir_miniatura(self, chave, label):
        def trabalho():
            try:
                if chave[0] == "tela":
                    from PIL import ImageGrab
                    m = self.mons[chave[1] - 1]
                    img = ImageGrab.grab(bbox=(m["x"], m["y"], m["x"] + m["w"],
                                               m["y"] + m["h"]),
                                         all_screens=True)
                    img = win.encaixar(img, (64, 36))
                else:
                    img = win.miniatura_janela(chave[1])
                if img is not None:
                    self.fila.put(("miniatura", (chave, img, label)))
            except Exception:
                pass
        threading.Thread(target=trabalho, daemon=True).start()

    def _escolher_tela(self, m):
        self.cfg["fonte"] = {"tipo": "tela", "monitor": m["numero"],
                             "rect": self.cfg["fonte"].get("rect")}
        self.salvar()
        self.fechar_popup()
        self._atualizar_tudo()

    def _escolher_janela(self, j):
        self.cfg["fonte"] = {"tipo": "janela", "hwnd": j["hwnd"],
                             "titulo": j["titulo"],
                             "rect": self.cfg["fonte"].get("rect")}
        self.salvar()
        self.fechar_popup()
        self._atualizar_tudo()

    def _escolher_area(self):
        self.fechar_popup()
        self.borda.esconder()
        self.root.withdraw()
        if self.bolha:
            self.bolha.w.withdraw()

        def pronto(r):
            self.root.deiconify()
            if self.bolha:
                self.bolha.w.deiconify()
            if r:
                self.cfg["fonte"] = {"tipo": "regiao",
                                     "rect": {"x": r[0], "y": r[1],
                                              "w": r[2], "h": r[3]}}
                self.salvar()
            self._atualizar_tudo()

        self.root.after(150, lambda: SeletorRegiao(self.root, self.mons,
                                                   pronto))

    def _alvo(self):
        """(monitor, regiao ou None, retângulo global). Erro com mensagem
        amigável se não der."""
        f = self.cfg["fonte"]
        if f["tipo"] == "janela":
            h = f.get("hwnd")
            if not win.janela_existe(h):
                raise RuntimeError("A janela escolhida foi fechada. "
                                   "Escolha outra no botão da tela.")
            win.trazer_para_frente(h)
            time.sleep(0.15)
            x, y, w, hh = win.retangulo(h)
            mon = motor.monitor_da_regiao(self.mons, x, y, w, hh)
            r = motor.ajustar_regiao(mon, x, y, w, hh)
            if not r:
                raise RuntimeError("A janela está fora da tela ou é pequena "
                                   "demais.")
            if r["w"] >= mon["w"] - 1 and r["h"] >= mon["h"] - 1:
                return mon, None, r
            return mon, r, r
        if f["tipo"] == "regiao" and f.get("rect"):
            r = f["rect"]
            mon = motor.monitor_da_regiao(self.mons, r["x"], r["y"],
                                          r["w"], r["h"])
            r2 = motor.ajustar_regiao(mon, r["x"], r["y"], r["w"], r["h"])
            if not r2:
                raise RuntimeError("Área inválida. Selecione de novo.")
            return mon, r2, r2
        num = min(max(f.get("monitor", 1), 1), len(self.mons))
        mon = self.mons[num - 1]
        return mon, None, {"x": mon["x"], "y": mon["y"], "w": mon["w"],
                           "h": mon["h"]}

    def _alvo_seguro(self):
        try:
            if self.cfg["fonte"]["tipo"] == "janela":
                return None
            return self._alvo()
        except Exception:
            return None

    # ---- menu ⋮ -----------------------------------------------------------
    def abrir_menu(self, manter_rolagem=None):
        if self.popup_tipo == "menu" and manter_rolagem is None:
            self.fechar_popup()
            return
        self.fechar_popup()
        p = Popup(self, 300, 560)
        self.popup, self.popup_tipo = p, "menu"
        c = self.cfg
        gravando = self.gravador.estado != "parado"

        def alterna(chave):
            def f():
                c[chave] = not c.get(chave)
                self.salvar()
                if chave == "mostrar_barra":
                    self._aplicar_visibilidade()
                self._reabrir_menu()
            return f

        def define(chave, valor, depois=None):
            def f():
                c[chave] = valor
                self.salvar()
                if depois:
                    depois()
                self._reabrir_menu()
            return f

        def bloqueado():
            self.avisar_toast("Pare a gravação para mudar isso", SUAVE,
                              segundos=2)

        p.linha(G["olho"], "Mostrar barra na gravação",
                alterna("mostrar_barra"), marcado=bool(c.get("mostrar_barra")),
                sub="Ligado: a barra aparece no vídeo" if c.get("mostrar_barra")
                else "Desligado: a barra não aparece no vídeo")
        p.linha(G["min"], "Esconder barra ao gravar", alterna("esconder_barra"),
                sub="Vai para a barra de tarefas; use F2/F3",
                marcado=bool(c.get("esconder_barra")))
        p.linha(G["pasta"], "Pasta das gravações…",
                bloqueado if gravando else self.escolher_pasta,
                sub=c["pasta"])
        p.linha(G["pasta_ab"], "Abrir pasta das gravações", self.abrir_pasta)

        p.titulo("Áudio")
        if self.tem_loopback:
            p.linha(None, "Som do PC", bloqueado if gravando
                    else alterna("som_pc"), marcado=bool(c.get("som_pc")))
        else:
            p.linha(None, "Som do PC indisponível", lambda: None)
        p.titulo("Microfone")
        if not self.mics:
            p.linha(None, "Nenhum microfone encontrado", lambda: None)
        for nome in self.mics:
            p.linha(None, nome, bloqueado if gravando else
                    define("mic", nome), marcado=c.get("mic") == nome)

        if self.cameras:
            p.titulo("Câmera")
            for nome in self.cameras:
                p.linha(None, nome, define("cam", nome, self._reabrir_bolha),
                        marcado=c.get("cam") == nome)
            for rot, px in TAM_CAMERA.items():
                p.linha(None, f"Bolinha {rot.lower()}",
                        define("cam_tam", px, self._reabrir_bolha),
                        marcado=c.get("cam_tam", 200) == px)

        p.titulo("Vídeo")
        for fps in (30, 60):
            p.linha(None, f"{fps} fps", bloqueado if gravando else
                    define("fps", fps), marcado=c.get("fps", 30) == fps)
        for q in motor.QUALIDADES:
            p.linha(None, f"Qualidade {q.lower()}", bloqueado if gravando
                    else define("qualidade", q),
                    marcado=c.get("qualidade", "Normal") == q)

        p.titulo("Atalhos")
        tk.Label(p.corpo, text="F2  gravar / parar\nF3  pausar / continuar\n"
                               "F4  print da tela", bg=BAR, fg=SUAVE,
                 font=(UI, 9), justify="left", anchor="w").pack(
            fill="x", padx=16, pady=(0, 6))
        p.mostrar(self.b_mais)
        if manter_rolagem is not None:
            p.cv.yview_moveto(manter_rolagem)

    def _reabrir_menu(self):
        pos = self.popup.cv.yview()[0] if self.popup else 0
        self.abrir_menu(manter_rolagem=pos)

    def fechar_popup(self):
        if self.popup is not None:
            try:
                self.popup.destroy()
            except Exception:
                pass
        self.popup, self.popup_tipo = None, None
        if self.gravador.estado == "parado" and not self.contagem:
            g, t = self._texto_fonte()
            self.b_fonte.mostrar_fonte(g, t)

    def escolher_pasta(self):
        self.fechar_popup()
        p = filedialog.askdirectory(initialdir=self.cfg["pasta"],
                                    title="Onde salvar as gravações")
        if not p:
            return
        p = os.path.normpath(p)
        try:
            teste = os.path.join(p, ".gravador_teste")
            with open(teste, "w") as fh:
                fh.write("ok")
            os.remove(teste)
        except Exception:
            self.avisar_toast("Não consigo salvar nessa pasta. Escolha outra.",
                              VERMELHO)
            return
        self.cfg["pasta"] = p
        self.salvar()
        self.avisar_toast(f"Gravações vão para: {p}", VERDE)

    def abrir_pasta(self):
        self.fechar_popup()
        os.makedirs(self.cfg["pasta"], exist_ok=True)
        os.startfile(self.cfg["pasta"])

    # ---- botões -----------------------------------------------------------
    def alternar_mic(self):
        if not self.cfg.get("mic"):
            self.avisar_toast("Nenhum microfone encontrado", SUAVE)
            return
        self.cfg["mic_on"] = not self.cfg.get("mic_on")
        self.salvar()
        self.avisar_toast("Microfone " + ("ligado" if self.cfg["mic_on"]
                                          else "desligado"), segundos=1.5)
        self._atualizar_tudo()

    def alternar_cam(self):
        if self.bolha:
            self.bolha.fechar()
            self.bolha = None
            self.cfg["cam_on"] = False
        else:
            if not self.cameras:
                self.cameras = listar_cameras(self.ffmpeg)
            if not self.cameras:
                self.avisar_toast("Nenhuma câmera encontrada", SUAVE)
                return
            if self.cfg.get("cam") not in self.cameras and \
                    not str(self.cfg.get("cam", "")).startswith("teste:"):
                self.cfg["cam"] = self.cameras[0]
            self.cfg["cam_on"] = True
            self._abrir_bolha()
        self.salvar()
        self._atualizar_tudo()

    def _abrir_bolha(self):
        if self.bolha or not self.cfg.get("cam"):
            return
        try:
            self.bolha = BolhaCamera(self, self.cfg["cam"],
                                     int(self.cfg.get("cam_tam", 200)))
        except Exception as e:
            self.bolha = None
            self.avisar_toast(f"Câmera indisponível: {e}", VERMELHO)
        self._atualizar_tudo()

    def _reabrir_bolha(self):
        if self.bolha:
            self.bolha.fechar()
            self.bolha = None
            self._abrir_bolha()

    def timer_ou_pausa(self):
        est = self.gravador.estado
        if est in ("gravando", "pausado"):
            self.pausar()
            return
        if est != "parado" or self.contagem:
            return
        n = self.cfg.get("contagem", 0)
        n = CONTAGENS[(CONTAGENS.index(n) + 1) % len(CONTAGENS)
                      if n in CONTAGENS else 0]
        self.cfg["contagem"] = n
        self.salvar()
        self.avisar_toast(f"Contagem antes de gravar: {n} s" if n
                          else "Sem contagem: grava na hora", segundos=1.5)
        self._atualizar_tudo()

    def gravar_parar(self):
        est = self.gravador.estado
        if self.contagem:
            self.contagem.destroy()
            self.contagem = None
            self.avisar_toast("Contagem cancelada", SUAVE, segundos=1.5)
            self._atualizar_tudo()
            return
        if est == "parado":
            self.fechar_popup()
            try:
                _, _, r = self._alvo()
            except Exception as e:
                self.avisar_toast(str(e), VERMELHO)
                return
            n = self.cfg.get("contagem", 0)
            if n:
                self.rec.modo("contando")
                self.rec.numero(n)

                def fim():
                    self.contagem = None
                    self._comecar()

                self.contagem = Contagem(self, r, n, fim)
                self._atualizar_tudo()
            else:
                self._comecar()
        elif est in ("gravando", "pausando", "pausado"):
            self.gravador.parar()
            self.rec.modo("salvando")
            self.b_fonte.mostrar_tempo("Salvando…", SUAVE)
            self.borda.esconder()

    def _comecar(self):
        try:
            mon, regiao, r = self._alvo()
        except Exception as e:
            self.avisar_toast(str(e), VERMELHO)
            self._atualizar_tudo()
            return
        c = self.cfg
        livre = motor.espaco_livre_gb(c["pasta"])
        if livre is not None and livre < 2:
            self.avisar_toast(f"Atenção: só {livre:.1f} GB livres no disco "
                              "da pasta das gravações", AMBAR, segundos=6)
        cfg = {"mon": mon, "regiao": regiao, "fps": int(c.get("fps", 30)),
               "cq": motor.QUALIDADES.get(c.get("qualidade", "Normal"), 23),
               "som_pc": bool(c.get("som_pc")),
               "mic": c.get("mic") if c.get("mic_on") else None,
               "pasta": c["pasta"]}
        try:
            self.gravador.iniciar(cfg)
        except Exception as e:
            messagebox.showerror(APP, f"Não consegui gravar:\n{e}")
            return
        self.rec.modo("gravando")
        self.b_timer.marcar("")
        self.b_fonte.mostrar_tempo("00:00", VERMELHO)
        if regiao:
            self.borda.mostrar(regiao, VERMELHO)
        self._atualizar_tudo()
        if c.get("esconder_barra"):
            self.escondida = True
            self.fechar_popup()
            win.minimizar(self.root)  # o título mostra o tempo na barra de tarefas

    def pausar(self):
        est = self.gravador.estado
        if est == "gravando":
            threading.Thread(target=self.gravador.pausar, daemon=True).start()
        elif est == "pausado":
            self.gravador.retomar()

    def tirar_print(self):
        try:
            from PIL import ImageGrab
            _, _, r = self._alvo()
            img = ImageGrab.grab(bbox=(r["x"], r["y"], r["x"] + r["w"],
                                       r["y"] + r["h"]), all_screens=True)
            os.makedirs(self.cfg["pasta"], exist_ok=True)
            destino = os.path.join(self.cfg["pasta"], motor.nome_arquivo(
                "Print", "png", self.cfg["pasta"]))
            img.save(destino)
            self.avisar_toast(f"Print salvo: {os.path.basename(destino)}",
                              VERDE, segundos=3)
        except Exception as e:
            self.avisar_toast(f"Erro no print: {e}", VERMELHO)

    # ---- laço de eventos --------------------------------------------------
    def _avisar(self, evento, dados):
        self.fila.put((evento, dados))

    def _loop(self):
        try:
            while True:
                evento, dados = self.fila.get_nowait()
                self._tratar(evento, dados)
        except queue.Empty:
            pass
        except Exception:
            import traceback
            traceback.print_exc()

        est = self.gravador.estado
        if est in ("gravando", "pausando", "pausado"):
            s = int(self.gravador.tempo())
            t = (f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600
                 else f"{s // 60:02d}:{s % 60:02d}")
            if est == "gravando":
                cor = VERMELHO if int(time.time() * 2) % 2 else "#7a2a31"
                self.b_fonte.mostrar_tempo(t, cor)
                self.root.title(f"● {t} — {APP}")
                self.b_timer.glifo(G["pausa"])
                self.b_timer.habilitar(True)
            else:
                self.b_fonte.mostrar_tempo(f"{t}  pausado", AMBAR)
                self.root.title(f"❚❚ {t} — {APP}")
                self.b_timer.glifo(G["play"])
                self.b_timer.habilitar(est == "pausado")
            self.rec.modo("gravando")

        # fecha menus ao clicar fora
        if self.popup is not None:
            try:
                fg = win.janela_em_primeiro()
                if fg not in (win.hwnd_de(self.popup), win.hwnd_de(self.root)):
                    self.fechar_popup()
            except Exception:
                pass
        self.root.after(150, self._loop)

    def _tratar(self, evento, dados):
        if evento == "atalho":
            {"F2": self.gravar_parar, "F3": self.pausar,
             "F4": self.tirar_print}[dados]()
        elif evento == "aviso":
            self.avisar_toast(dados, SUAVE)
        elif evento == "salvo":
            self._fim_gravacao()
            arq = dados
            self.avisar_toast(
                f"Salvo  ✓  {os.path.basename(dados)}", VERDE, segundos=8,
                botoes=[("Abrir pasta", lambda: subprocess.Popen(
                    ["explorer", "/select,", arq])),
                    ("Assistir", lambda: os.startfile(arq))])
        elif evento == "cancelado":
            self._fim_gravacao()
            self.avisar_toast(dados, SUAVE)
        elif evento == "erro":
            self._fim_gravacao()
            messagebox.showerror(APP, dados)
        elif evento == "cameras":
            self.cameras = dados
            if self.cfg.get("cam") not in dados and dados and \
                    not str(self.cfg.get("cam", "")).startswith("teste:"):
                self.cfg["cam"] = dados[0]
        elif evento == "camera_erro":
            if self.bolha:
                self.bolha.fechar()
                self.bolha = None
            self.cfg["cam_on"] = False
            self.salvar()
            self.avisar_toast("Não consegui abrir a câmera. Ela pode estar "
                              "em uso por outro app (Meet, Zoom, Teams…).",
                              VERMELHO, segundos=6)
            self._atualizar_tudo()
        elif evento == "miniatura":
            chave, img, label = dados
            from PIL import ImageTk
            foto = ImageTk.PhotoImage(img)
            self.imagens[chave] = foto
            try:
                label.configure(image=foto)
            except Exception:
                pass

    def _fim_gravacao(self):
        self.root.title(APP)
        if self.escondida:
            self.escondida = False
            win.restaurar(self.root)
            self.root.update_idletasks()
        self._atualizar_tudo()

    def _sair(self):
        if self.gravador.estado in ("gravando", "pausando", "pausado"):
            if not messagebox.askyesno(APP, "Está gravando. Parar, salvar e "
                                            "fechar?"):
                return
            self.gravador.parar()
        if self.contagem:
            self.contagem.destroy()
            self.contagem = None
        self._esperar_e_sair()

    def _esperar_e_sair(self):
        if self.gravador.estado != "parado":
            self.b_fonte.mostrar_tempo("Salvando…", SUAVE)
            self.root.after(300, self._esperar_e_sair)
            return
        if self.bolha:
            self.bolha.fechar()
        self.root.destroy()

    def rodar(self):
        self.root.mainloop()


def registrar_erros():
    """pythonw não mostra erros: grava em
    %APPDATA%\\GravadorTelaLocal\\erro.log."""
    import faulthandler
    import traceback
    log = os.path.join(os.path.dirname(CONFIG), "erro.log")
    os.makedirs(os.path.dirname(log), exist_ok=True)
    try:
        if os.path.getsize(log) > 1024 * 1024:
            os.remove(log)
    except OSError:
        pass
    fh = open(log, "a", encoding="utf-8", buffering=1)
    fh.write(f"\n=== início {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
    faulthandler.enable(fh)
    sys.stderr = fh

    def gancho(tipo, valor, tb):
        fh.write("".join(traceback.format_exception(tipo, valor, tb)))
    sys.excepthook = gancho
    threading.excepthook = lambda a: gancho(a.exc_type, a.exc_value,
                                            a.exc_traceback)
    tk.Tk.report_callback_exception = lambda self, *a: gancho(*a)


def trazer_instancia_aberta():
    """Acha a barra já aberta e mostra (restaura se minimizada)."""
    import ctypes.wintypes as wt
    u = ctypes.windll.user32
    achadas = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def cb(h, _):
        b = ctypes.create_unicode_buffer(256)
        u.GetWindowTextW(h, b, 256)
        c = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(h, c, 64)
        if c.value == "TkTopLevel" and b.value.endswith(APP) and \
                (u.IsWindowVisible(h) or u.IsIconic(h)):
            achadas.append(h)
        return True

    u.EnumWindows(cb, 0)
    for h in achadas:
        u.ShowWindow(h, 9 if u.IsIconic(h) else 5)   # SW_RESTORE / SW_SHOW
        u.SetForegroundWindow(h)
    return bool(achadas)


if __name__ == "__main__":
    registrar_erros()
    # Sem AppUserModelID: o processo é o "Gravador de Tela Local.exe" (cópia
    # assinada do pythonw feita pelo build.ps1), então o Windows já agrupa e
    # fixa por ele. Um ID explícito fazia o ícone fixado não abrir nada.
    ctypes.windll.kernel32.CreateMutexW(None, False, "GravadorTelaLocal_unico")
    if ctypes.windll.kernel32.GetLastError() == 183:
        # já aberto: traz a barra que existe para a frente (mesmo minimizada)
        if not trazer_instancia_aberta():
            ctypes.windll.user32.MessageBoxW(
                None, "O Gravador de Tela Local já está aberto.", APP, 0x40)
        sys.exit(0)
    try:
        App().rodar()
    except Exception as e:  # pythonw não tem console: avisa em vez de sumir
        import traceback
        traceback.print_exc()          # vai para o erro.log (sys.stderr)
        ctypes.windll.user32.MessageBoxW(
            None, f"O Gravador de Tela Local não conseguiu abrir:\n\n{e}\n\n"
            "Detalhes em %APPDATA%\\GravadorTelaLocal\\erro.log", APP, 0x10)
        sys.exit(1)
