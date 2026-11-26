"""Chamadas do Windows usadas pela interface (janelas, miniaturas, captura)."""
import ctypes
import os
from ctypes import wintypes

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
dwm = ctypes.windll.dwmapi
kernel32 = ctypes.windll.kernel32

HWND = wintypes.HWND
user32.GetAncestor.restype = HWND
user32.GetAncestor.argtypes = [HWND, wintypes.UINT]
user32.GetForegroundWindow.restype = HWND
user32.GetWindow.restype = HWND
user32.GetWindow.argtypes = [HWND, wintypes.UINT]
user32.GetWindowLongW.argtypes = [HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowPos.argtypes = [HWND, HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.SetWindowDisplayAffinity.argtypes = [HWND, wintypes.DWORD]
user32.IsWindowVisible.argtypes = [HWND]
user32.IsIconic.argtypes = [HWND]
user32.IsWindow.argtypes = [HWND]
user32.ShowWindow.argtypes = [HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [HWND]
user32.GetWindowTextLengthW.argtypes = [HWND]
user32.GetWindowTextW.argtypes = [HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowRect.argtypes = [HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetDC.restype = wintypes.HDC
user32.GetDC.argtypes = [HWND]
user32.ReleaseDC.argtypes = [HWND, wintypes.HDC]
user32.PrintWindow.argtypes = [HWND, wintypes.HDC, wintypes.UINT]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT,
                            wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p,
                            wintypes.UINT]
dwm.DwmSetWindowAttribute.argtypes = [HWND, wintypes.DWORD, ctypes.c_void_p,
                                      wintypes.DWORD]
dwm.DwmGetWindowAttribute.argtypes = [HWND, wintypes.DWORD, ctypes.c_void_p,
                                      wintypes.DWORD]


def hwnd_de(widget):
    """HWND de nível superior de uma janela Tk (guardado depois de achado)."""
    h = getattr(widget, "_hwnd_win", None)
    if h and user32.IsWindow(h):
        return h
    widget.update_idletasks()
    h = user32.GetAncestor(widget.winfo_id(), 2)  # GA_ROOT
    if widget.winfo_ismapped():
        widget._hwnd_win = h
    return h


def barra_de_tarefas(widget):
    """Janela sem moldura (overrideredirect) que mesmo assim aparece na
    barra de tarefas e pode ser minimizada/restaurada por ela."""
    h = hwnd_de(widget)
    ex = user32.GetWindowLongW(h, -20)
    ex = (ex | 0x00040000) & ~0x00000080              # APPWINDOW, sem TOOLWINDOW
    user32.SetWindowLongW(h, -20, ex)
    s = user32.GetWindowLongW(h, -16)
    user32.SetWindowLongW(h, -16, s | 0x00020000 | 0x00080000)  # MINIMIZE, SYSMENU
    user32.SetWindowPos(h, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020)


def minimizar(widget):
    user32.ShowWindow(hwnd_de(widget), 6)             # SW_MINIMIZE


def restaurar(widget):
    user32.ShowWindow(hwnd_de(widget), 9)             # SW_RESTORE


user32.PostMessageW.argtypes = [HWND, wintypes.UINT, wintypes.WPARAM,
                                wintypes.LPARAM]


def posicao(widget):
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd_de(widget), ctypes.byref(r))
    return r.left, r.top


def mover(widget, x, y):
    """Move só a posição, direto no Windows (SWP_NOSIZE). Não usa o
    'geometry' do Tk, que recalcula o tamanho errado numa janela sem barra
    de título e fazia a barra esticar ao arrastar."""
    user32.SetWindowPos(hwnd_de(widget), None, int(x), int(y), 0, 0,
                        0x0001 | 0x0004 | 0x0010)  # NOSIZE, NOZORDER, NOACTIVATE


def definir(widget, x, y, w, h):
    """Posição e tamanho exatos, direto no Windows."""
    user32.SetWindowPos(hwnd_de(widget), None, int(x), int(y), int(w), int(h),
                        0x0004 | 0x0010)              # NOZORDER, NOACTIVATE


user32.ClientToScreen.argtypes = [HWND, ctypes.POINTER(wintypes.POINT)]


def origem_cliente(widget):
    """Onde começa o conteúdo da janela na tela (sem moldura)."""
    p = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd_de(widget), ctypes.byref(p))
    return p.x, p.y


def tamanho_janela(widget):
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd_de(widget), ctypes.byref(r))
    return r.right - r.left, r.bottom - r.top


def esta_minimizada(widget):
    return bool(user32.IsIconic(hwnd_de(widget)))


# ---- janela com transparência por pixel (bolha da câmera redonda e lisa) --
class _BLEND(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte),
                ("AlphaFormat", ctypes.c_ubyte)]


class _SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p,
                                   wintypes.UINT,
                                   ctypes.POINTER(ctypes.c_void_p),
                                   wintypes.HANDLE, wintypes.DWORD]
user32.UpdateLayeredWindow.argtypes = [
    HWND, wintypes.HDC, ctypes.c_void_p, ctypes.c_void_p, wintypes.HDC,
    ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]


def tornar_camada(widget):
    h = hwnd_de(widget)
    ex = user32.GetWindowLongW(h, -20)
    user32.SetWindowLongW(h, -20, ex | 0x00080000)    # WS_EX_LAYERED


def pintar_camada(widget, img):
    """Desenha uma imagem RGBA (PIL) como a própria janela, com bordas
    suaves de verdade (UpdateLayeredWindow)."""
    h = hwnd_de(widget)
    w, hh = img.size
    dados = img.convert("RGBa").tobytes("raw", "BGRa")
    tela = user32.GetDC(None)
    dc = gdi32.CreateCompatibleDC(tela)
    bi = _BMIH(ctypes.sizeof(_BMIH), w, -hh, 1, 32, 0, 0, 0, 0, 0, 0)
    bits = ctypes.c_void_p()
    bmp = gdi32.CreateDIBSection(tela, ctypes.byref(bi), 0,
                                 ctypes.byref(bits), None, 0)
    antigo = gdi32.SelectObject(dc, bmp)
    try:
        ctypes.memmove(bits, dados, len(dados))
        tam = _SIZE(w, hh)
        origem = wintypes.POINT(0, 0)
        blend = _BLEND(0, 0, 255, 1)                  # AC_SRC_OVER, AC_SRC_ALPHA
        user32.UpdateLayeredWindow(h, tela, None, ctypes.byref(tam), dc,
                                   ctypes.byref(origem), 0,
                                   ctypes.byref(blend), 2)   # ULW_ALPHA
    finally:
        gdi32.SelectObject(dc, antigo)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(dc)
        user32.ReleaseDC(None, tela)


class Arrasto:
    """Arrastar uma janela segurando um widget (alça)."""

    def __init__(self, janela, alca, ao_soltar=None):
        self.janela, self.ao_soltar = janela, ao_soltar
        self.ini = None
        alca.bind("<ButtonPress-1>", self._ini, add="+")
        alca.bind("<B1-Motion>", self._mov, add="+")
        alca.bind("<ButtonRelease-1>", self._fim, add="+")

    def _ini(self, e):
        x, y = posicao(self.janela)
        self.ini = (e.x_root - x, e.y_root - y)

    def _mov(self, e):
        if self.ini:
            mover(self.janela, e.x_root - self.ini[0], e.y_root - self.ini[1])

    def _fim(self, e):
        if self.ini and self.ao_soltar:
            self.ao_soltar(*posicao(self.janela))
        self.ini = None


def janela_em_primeiro():
    return user32.GetForegroundWindow()


def sem_borda(widget):
    """Tira a barra de título mas mantém o ícone na barra de tarefas e o
    minimizar funcionando."""
    h = hwnd_de(widget)
    s = user32.GetWindowLongW(h, -16)
    s &= ~(0x00C00000 | 0x00040000 | 0x00010000)   # CAPTION, THICKFRAME, MAX
    s |= 0x00020000 | 0x00080000                     # MINIMIZEBOX, SYSMENU
    user32.SetWindowLongW(h, -16, s)
    user32.SetWindowPos(h, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020)


def cantos_arredondados(widget, borda="#2c2e35"):
    h = hwnd_de(widget)
    v = ctypes.c_int(2)                               # DWMWCP_ROUND
    dwm.DwmSetWindowAttribute(h, 33, ctypes.byref(v), 4)
    if borda:
        r, g, b = int(borda[1:3], 16), int(borda[3:5], 16), int(borda[5:7], 16)
        c = ctypes.c_uint(r | (g << 8) | (b << 16))
        dwm.DwmSetWindowAttribute(h, 34, ctypes.byref(c), 4)


def fora_da_gravacao(widget, sim=True):
    """WDA_EXCLUDEFROMCAPTURE: a janela some do vídeo, mas você continua
    vendo na tela."""
    try:
        user32.SetWindowDisplayAffinity(hwnd_de(widget), 0x11 if sim else 0)
    except Exception:
        pass


def retangulo(hwnd):
    """Área visível da janela (sem a sombra invisível do Windows 10/11)."""
    r = wintypes.RECT()
    if dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r),
                                 ctypes.sizeof(r)) != 0:
        user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def janela_existe(hwnd):
    return bool(hwnd) and bool(user32.IsWindow(hwnd))


def trazer_para_frente(hwnd):
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)                    # SW_RESTORE
    user32.SetForegroundWindow(hwnd)


def listar_janelas(limite=25):
    meu_pid = os.getpid()
    res = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, HWND, wintypes.LPARAM)

    def cb(h, _):
        if not user32.IsWindowVisible(h):
            return True
        n = user32.GetWindowTextLengthW(h)
        if n == 0:
            return True
        if user32.GetWindowLongW(h, -20) & 0x80:      # WS_EX_TOOLWINDOW
            return True
        if user32.GetWindow(h, 4):                     # GW_OWNER
            return True
        cloak = ctypes.c_int(0)
        dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(cloak), 4)
        if cloak.value:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value == meu_pid:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(h, buf, n + 1)
        titulo = buf.value.strip()
        if not titulo or titulo in ("Program Manager",
                                    "Windows Input Experience"):
            return True
        x, y, w, hh = retangulo(h)
        if not user32.IsIconic(h) and (w < 120 or hh < 80):
            return True
        res.append({"hwnd": h, "titulo": titulo})
        return len(res) < limite

    proc = proto(cb)
    user32.EnumWindows(proc, 0)
    return res


class _BMIH(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long),
                ("biHeight", ctypes.c_long), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


def miniatura_janela(hwnd, tam=(64, 36)):
    """Foto da janela mesmo atrás de outras (PrintWindow)."""
    from PIL import Image
    if user32.IsIconic(hwnd):
        return None
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    if w <= 0 or h <= 0:
        return None
    tela = user32.GetDC(None)
    dc = gdi32.CreateCompatibleDC(tela)
    bmp = gdi32.CreateCompatibleBitmap(tela, w, h)
    antigo = gdi32.SelectObject(dc, bmp)
    try:
        user32.PrintWindow(hwnd, dc, 2)                # PW_RENDERFULLCONTENT
        bi = _BMIH(ctypes.sizeof(_BMIH), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(w * h * 4)
        gdi32.GetDIBits(dc, bmp, 0, h, buf, ctypes.byref(bi), 0)
        img = Image.frombuffer("RGB", (w, h), buf, "raw", "BGRX", 0, 1)
        img.thumbnail((tam[0] * 4, tam[1] * 4))
        return encaixar(img, tam)
    finally:
        gdi32.SelectObject(dc, antigo)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(dc)
        user32.ReleaseDC(None, tela)


def encaixar(img, tam, fundo=(30, 32, 38)):
    """Redimensiona mantendo proporção, centralizado num fundo escuro."""
    from PIL import Image
    img = img.copy()
    img.thumbnail(tam, Image.LANCZOS)
    base = Image.new("RGB", tam, fundo)
    base.paste(img, ((tam[0] - img.width) // 2, (tam[1] - img.height) // 2))
    return base
