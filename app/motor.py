"""Motor de gravação do Gravador de Tela Local.

Vídeo: FFmpeg + ddagrab (Desktop Duplication, pela GPU) com cursor desenhado,
       gravado em trechos .mkv (à prova de queda de energia/travamento).
Áudio: WASAPI via PyAudioWPatch (som do PC em loopback + microfone), gravado
       CONTÍNUO em PCM cru, com a hora exata (relógio do sistema) de cada
       amostra.
Final: para cada trecho de vídeo sabemos em que instante ele começou; o áudio
       é recortado exatamente nessas janelas de tempo e juntado num MP4.
       Isso mantém a sincronia mesmo com pausas e reinícios da captura.
"""
import ctypes
import datetime
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes

CREATE_NO_WINDOW = 0x08000000
QUALIDADES = {"Alta": 19, "Normal": 23, "Leve": 28}
PREFIXO_SESSAO = "GravadorTelaLocal_"

# Atraso mínimo do caminho captura→codificador→arquivo, medido com
# tools/teste_sincronia.py (pisca a tela + bipe). Compensa o pequeno atraso
# que sobra na estimativa de início de cada trecho.
LATENCIA_VIDEO = -0.13


# --------------------------------------------------------------------------
# Processos filhos morrem junto com o app (Job Object do Windows)
# --------------------------------------------------------------------------
class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD)]


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", _IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


_k32 = ctypes.windll.kernel32
_k32.CreateJobObjectW.restype = wintypes.HANDLE
_k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
_k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int,
                                         ctypes.c_void_p, wintypes.DWORD]
_JOB = None


def vincular(processo):
    """Se o gravador fechar de repente (travou, foi encerrado), o Windows
    encerra junto os FFmpeg que ele abriu: nada fica gravando escondido."""
    global _JOB
    try:
        if _JOB is None:
            _JOB = _k32.CreateJobObjectW(None, None)
            info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            info.BasicLimitInformation.LimitFlags = 0x2000   # KILL_ON_JOB_CLOSE
            _k32.SetInformationJobObject(_JOB, 9, ctypes.byref(info),
                                         ctypes.sizeof(info))
        _k32.AssignProcessToJobObject(_JOB, int(processo._handle))
    except Exception:
        pass
    return processo


# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------
def pasta_base():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def achar_ffmpeg():
    base = pasta_base()
    for c in (os.path.join(base, "ffmpeg.exe"),
              os.path.join(base, "bin", "ffmpeg.exe")):
        if os.path.isfile(c):
            return c
    return shutil.which("ffmpeg")


def achar_ffprobe(ffmpeg):
    c = os.path.join(os.path.dirname(ffmpeg), "ffprobe.exe")
    return c if os.path.isfile(c) else shutil.which("ffprobe")


def rodar(cmd, timeout=None):
    return subprocess.run(cmd, capture_output=True, timeout=timeout,
                          creationflags=CREATE_NO_WINDOW,
                          encoding="utf-8", errors="replace")


def nome_arquivo(prefixo, ext, pasta=None):
    agora = datetime.datetime.now().strftime("%Y-%m-%d %H-%M-%S")
    nome = f"{prefixo} {agora}.{ext}"
    if pasta:
        n = 2
        while os.path.exists(os.path.join(pasta, nome)):
            nome = f"{prefixo} {agora} ({n}).{ext}"
            n += 1
    return nome


def espaco_livre_gb(pasta):
    try:
        os.makedirs(pasta, exist_ok=True)
        return shutil.disk_usage(pasta).free / 1024 ** 3
    except Exception:
        return None


def duracao(ffprobe, arquivo):
    r = rodar([ffprobe, "-v", "error", "-show_entries", "format=duration",
               "-of", "default=nw=1:nk=1", arquivo], timeout=60)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


# --------------------------------------------------------------------------
# Monitores
# --------------------------------------------------------------------------
class _MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD),
                ("szDevice", wintypes.WCHAR * 32)]


def listar_monitores():
    """Monitores em coordenadas da área de trabalho virtual; o principal é
    o número 1, os outros seguem da esquerda para a direita."""
    mons = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC,
                               ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def cb(hmon, hdc, rect, data):
        mi = _MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(mi)
        ctypes.windll.user32.GetMonitorInfoW(hmon, ctypes.byref(mi))
        r, wk = mi.rcMonitor, mi.rcWork
        mons.append({"device": mi.szDevice, "x": r.left, "y": r.top,
                     "w": r.right - r.left, "h": r.bottom - r.top,
                     "trabalho": (wk.left, wk.top, wk.right - wk.left,
                                  wk.bottom - wk.top),
                     "primary": bool(mi.dwFlags & 1)})
        return 1

    proc = proto(cb)
    ctypes.windll.user32.EnumDisplayMonitors(None, None, proc, 0)
    mons.sort(key=lambda m: (not m["primary"], m["x"], m["y"]))
    for i, m in enumerate(mons):
        m["numero"] = i + 1
        m["dxgi"] = i
    return mons


def mapear_dxgi(ffmpeg, mons):
    """Descobre o output_idx do ddagrab de cada monitor (pelo tamanho)."""
    saidas = []
    for i in range(8):
        try:
            r = rodar([ffmpeg, "-hide_banner", "-loglevel", "verbose", "-f",
                       "lavfi", "-i", f"ddagrab=output_idx={i}:framerate=1",
                       "-frames:v", "1", "-f", "null", "-"], timeout=20)
        except Exception:
            break
        m = re.search(r"Opened dxgi output (\d+) with dimensions (\d+)x(\d+)",
                      r.stderr or "")
        if not m:
            break
        saidas.append((i, int(m.group(2)), int(m.group(3))))
    if not saidas:
        return mons
    usados, mapa = set(), {}
    for mon in mons:
        for idx, w, h in saidas:
            if idx not in usados and (w, h) == (mon["w"], mon["h"]):
                mapa[mon["numero"]] = idx
                usados.add(idx)
                break
    livres = [s[0] for s in saidas if s[0] not in usados]
    for mon in mons:
        mon["dxgi"] = mapa.get(mon["numero"],
                               livres.pop(0) if livres else mon["dxgi"])
    return mons


def monitor_da_regiao(mons, x, y, w, h):
    cx, cy = x + w / 2, y + h / 2
    for m in mons:
        if m["x"] <= cx < m["x"] + m["w"] and m["y"] <= cy < m["y"] + m["h"]:
            return m
    return mons[0]


def ajustar_regiao(mon, x, y, w, h):
    """Recorta a região ao monitor e deixa largura/altura pares (H.264)."""
    x0, y0 = max(x, mon["x"]), max(y, mon["y"])
    x1 = min(x + w, mon["x"] + mon["w"])
    y1 = min(y + h, mon["y"] + mon["h"])
    w2, h2 = (x1 - x0) // 2 * 2, (y1 - y0) // 2 * 2
    if w2 < 64 or h2 < 64:
        return None
    return {"x": x0, "y": y0, "w": w2, "h": h2}


# --------------------------------------------------------------------------
# Áudio
# --------------------------------------------------------------------------
def listar_audio():
    """(tem_som_do_pc, [microfones], microfone_padrão) via WASAPI."""
    import pyaudiowpatch as pa
    p = pa.PyAudio()
    try:
        wasapi = p.get_host_api_info_by_type(pa.paWASAPI)
        mics = []
        for d in p.get_device_info_generator_by_host_api(
                host_api_index=wasapi["index"]):
            if d["maxInputChannels"] > 0 and not d.get("isLoopbackDevice"):
                mics.append(d["name"])
        try:
            p.get_default_wasapi_loopback()
            loop = True
        except Exception:
            loop = False
        padrao = None
        if wasapi.get("defaultInputDevice", -1) >= 0:
            padrao = p.get_device_info_by_index(
                wasapi["defaultInputDevice"])["name"]
        return loop, mics, padrao
    finally:
        p.terminate()


class FonteAudio:
    """Grava um dispositivo WASAPI em PCM cru, sem parar, do início ao fim.

    a0 = instante (perf_counter) da primeira amostra. Se o dispositivo deixar
    de entregar áudio por um tempo (o loopback do Windows faz isso quando
    nada toca), completa com silêncio para a amostra n continuar valendo
    a0 + n/rate."""

    def __init__(self, pa_mod, p, info, caminho):
        self.pa = pa_mod
        self.rate = int(info["defaultSampleRate"])
        self.ch = max(1, min(2, int(info["maxInputChannels"])))
        self.caminho = caminho
        self.fh = open(caminho, "wb")
        self.lock = threading.Lock()
        self.a0 = None
        self.t_ult = None
        self.escritas = 0          # amostras (por canal) escritas
        self.bytes_amostra = 2 * self.ch
        self.stream = p.open(format=pa_mod.paInt16, channels=self.ch,
                             rate=self.rate, input=True,
                             input_device_index=info["index"],
                             frames_per_buffer=int(self.rate / 100),
                             stream_callback=self._cb)
        try:
            self.latencia = float(self.stream.get_input_latency())
        except Exception:
            self.latencia = 0.0

    def _cb(self, dados, n, info, status):
        agora = time.perf_counter()
        with self.lock:
            if self.fh is None:
                return (None, self.pa.paComplete)
            if self.a0 is None:
                self.a0 = agora - n / self.rate - self.latencia
            esperado = (agora - self.a0) * self.rate - n
            faltam = int(esperado - self.escritas)
            if faltam > self.rate * 0.05:                  # buraco > 50 ms
                self.fh.write(b"\x00" * (faltam * self.bytes_amostra))
                self.escritas += faltam
            self.fh.write(dados)
            self.escritas += n
            self.t_ult = agora
        return (None, self.pa.paContinue)

    def meta(self):
        return {"arquivo": os.path.basename(self.caminho), "rate": self.rate,
                "ch": self.ch, "a0": self.a0, "t_ult": self.t_ult,
                "escritas": self.escritas}

    def encerrar(self):
        try:
            self.stream.stop_stream()
            self.stream.close()
        except Exception:
            pass
        with self.lock:
            if self.fh is not None:
                self.fh.close()
                self.fh = None


class Silencio:
    """Toca silêncio na saída padrão para o loopback não parar de entregar
    áudio quando nada está tocando."""

    def __init__(self, pa_mod, p, info):
        self.pa = pa_mod
        rate = int(info["defaultSampleRate"])
        ch = max(1, min(2, int(info["maxOutputChannels"])))
        self.bytes_quadro = 2 * ch
        self.stream = p.open(format=pa_mod.paInt16, channels=ch, rate=rate,
                             output=True, output_device_index=info["index"],
                             frames_per_buffer=int(rate / 100),
                             stream_callback=self._cb)

    def _cb(self, dados, n, info, status):
        return (b"\x00" * (n * self.bytes_quadro), self.pa.paContinue)

    def encerrar(self):
        try:
            self.stream.stop_stream()
            self.stream.close()
        except Exception:
            pass


# --------------------------------------------------------------------------
# Vídeo
# --------------------------------------------------------------------------
class SegmentoVideo:
    """Um trecho contínuo de vídeo (um processo FFmpeg).

    v0 = instante (perf_counter) que corresponde ao tempo 0 do trecho.
    Cada relatório do FFmpeg diz 'agora o arquivo tem T segundos'; como a
    captura é em tempo real, (agora - T) = v0 + atraso do caminho. O menor
    valor visto é a melhor estimativa de v0."""

    def __init__(self, ffmpeg, caminho, mon, regiao, fps, cq, encoder,
                 ao_iniciar):
        fonte = (f"ddagrab=output_idx={mon['dxgi']}:framerate={fps}"
                 f":draw_mouse=1")
        if regiao:
            fonte += (f":offset_x={regiao['x'] - mon['x']}"
                      f":offset_y={regiao['y'] - mon['y']}"
                      f":video_size={regiao['w']}x{regiao['h']}")
        if encoder == "nvenc":
            codec = ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr",
                     "-cq", str(cq), "-b:v", "0", "-g", str(fps * 2)]
        else:
            fonte += ",hwdownload,format=bgra"
            codec = ["-c:v", "libx264", "-preset", "veryfast", "-crf",
                     str(cq), "-pix_fmt", "yuv420p", "-g", str(fps * 2)]
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostats",
               "-stats_period", "0.05", "-progress", "pipe:1",
               "-f", "lavfi", "-i", fonte] + codec + [
                   # grava no disco a cada ~1 s: se o PC/app cair, perde
                   # no máximo ~1 s do vídeo
                   "-flush_packets", "1", "-cluster_time_limit", "1000",
                   "-f", "matroska", "-y", caminho]
        self.caminho = caminho
        self.ao_iniciar = ao_iniciar
        self.v0 = None              # melhor estimativa (vai melhorando)
        self.t_ult_video = None     # instante do último quadro gravado
        self.erro = ""
        self.p = vincular(subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                           stdout=subprocess.PIPE,
                                           stderr=subprocess.PIPE,
                                           creationflags=CREATE_NO_WINDOW))
        threading.Thread(target=self._ler_progresso, daemon=True).start()
        threading.Thread(target=self._ler_erros, daemon=True).start()

    def _ler_progresso(self):
        quadros = 0
        for linha in iter(self.p.stdout.readline, b""):
            linha = linha.decode("utf-8", "replace").strip()
            if linha.startswith("frame="):
                try:
                    quadros = int(linha[6:])
                except ValueError:
                    quadros = 0
            elif linha.startswith("out_time_us=") and quadros >= 1:
                try:
                    us = int(linha[12:])
                except ValueError:
                    continue
                agora = time.perf_counter()
                d = agora - us / 1e6
                primeiro = self.v0 is None
                if primeiro or d < self.v0:
                    self.v0 = d
                self.t_ult_video = self.v0 + us / 1e6
                if primeiro:
                    self.ao_iniciar(self)

    def _ler_erros(self):
        for linha in iter(self.p.stderr.readline, b""):
            self.erro += linha.decode("utf-8", "replace")

    def rodando(self):
        return self.p.poll() is None

    def parar(self):
        try:
            self.p.stdin.write(b"q")
            self.p.stdin.flush()
        except Exception:
            pass
        try:
            self.p.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()


# --------------------------------------------------------------------------
# Montagem final (também usada para recuperar gravação interrompida)
# --------------------------------------------------------------------------
def montar(ffmpeg, sessao, meta, destino):
    """Junta os trechos de vídeo e recorta o áudio de cada um."""
    ffprobe = achar_ffprobe(ffmpeg)
    trechos = []
    for s in meta["segmentos"]:
        arq = os.path.join(sessao, s["arquivo"])
        if not os.path.isfile(arq) or os.path.getsize(arq) < 1024:
            continue
        dur = duracao(ffprobe, arq)
        if dur is None:                      # trecho cortado por travamento
            fixo = arq[:-4] + "_ok.mkv"
            rodar([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i",
                   arq, "-c", "copy", fixo])
            dur = duracao(ffprobe, fixo)
            arq = fixo
        if dur and dur > 0.05:
            trechos.append((arq, s.get("v0"), dur))
    if not trechos:
        raise RuntimeError("Nada foi gravado.")

    lista = os.path.join(sessao, "lista.txt")
    with open(lista, "w", encoding="utf-8") as fh:
        for arq, _, _ in trechos:
            fh.write("file '" + arq.replace("\\", "/").replace("'", "'\\''")
                     + "'\n")

    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
           "-f", "concat", "-safe", "0", "-i", lista]
    filtros, saidas = [], []
    for a in meta.get("audios", []):
        caminho = os.path.join(sessao, a["arquivo"])
        if not os.path.isfile(caminho) or a.get("a0") is None:
            continue
        tamanho = os.path.getsize(caminho) // (2 * a["ch"])
        if tamanho < a["rate"] * 0.1:
            continue
        k = len(saidas) + 1
        cmd += ["-f", "s16le", "-ar", str(a["rate"]), "-ac", str(a["ch"]),
                "-i", caminho]
        # taxa real do dispositivo (relógio do áudio x relógio do sistema)
        taxa = a["rate"]
        if a.get("t_ult") and a["t_ult"] - a["a0"] > 60:
            real = a["escritas"] / (a["t_ult"] - a["a0"])
            if abs(real / a["rate"] - 1) > 0.0002 and \
                    abs(real / a["rate"] - 1) < 0.02:
                taxa = real
        partes = []
        n = len(trechos)
        entrada = f"[{k}:a]"
        if n > 1:
            filtros.append(f"{entrada}asplit={n}" +
                           "".join(f"[s{k}_{i}]" for i in range(n)))
        for i, (_, v0, dur) in enumerate(trechos):
            src = f"[s{k}_{i}]" if n > 1 else entrada
            ini = 0.0 if v0 is None else v0 + LATENCIA_VIDEO - a["a0"]
            s0 = int(round(ini * taxa))
            s1 = s0 + int(round(dur * taxa))
            atraso = ""
            if s0 < 0:                       # áudio começou depois do vídeo
                atraso = f",adelay=delays={int(-s0 * 1000 / taxa)}:all=1"
                s0 = 0
            filtros.append(f"{src}atrim=start_sample={s0}:end_sample="
                           f"{max(s1, s0 + 1)},asetpts=PTS-STARTPTS{atraso}"
                           f",apad=whole_len={int(round(dur * a['rate']))}"
                           f"[t{k}_{i}]")
            partes.append(f"[t{k}_{i}]")
        if n > 1:
            filtros.append("".join(partes) + f"concat=n={n}:v=0:a=1[c{k}]")
            ult = f"[c{k}]"
        else:
            ult = partes[0]
        if taxa != a["rate"]:
            filtros.append(f"{ult}asetrate={taxa:.3f},aresample={a['rate']}"
                           f"[f{k}]")
            ult = f"[f{k}]"
        saidas.append(ult)

    cmd += ["-map", "0:v"]
    if len(saidas) >= 2:
        # soma sem baixar o volume e segura os picos (evita estourar)
        filtros.append("".join(saidas) + f"amix=inputs={len(saidas)}:"
                       "duration=longest:normalize=0,"
                       "alimiter=limit=0.95:level=disabled[a]")
        cmd += ["-filter_complex", ";".join(filtros), "-map", "[a]"]
    elif len(saidas) == 1:
        cmd += ["-filter_complex", ";".join(filtros), "-map", saidas[0]]
    cmd += ["-c:v", "copy"]
    if saidas:
        cmd += ["-c:a", "aac", "-b:a", "192k", "-shortest"]
    cmd += ["-movflags", "+faststart", destino]
    r = rodar(cmd)
    if r.returncode != 0 or not os.path.isfile(destino):
        raise RuntimeError("Falha ao montar o vídeo:\n"
                           + (r.stderr or "")[-800:])
    return destino


def sessoes_interrompidas():
    """Pastas temporárias de gravações que não chegaram a ser montadas
    (o app fechou ou o PC desligou no meio)."""
    res = []
    for d in glob.glob(os.path.join(tempfile.gettempdir(),
                                    PREFIXO_SESSAO + "*")):
        meta = os.path.join(d, "meta.json")
        if not os.path.isfile(meta):
            continue
        segs = glob.glob(os.path.join(d, "seg_*.mkv"))
        if any(os.path.getsize(s) > 4096 for s in segs):
            res.append(d)
    return res


def recuperar(ffmpeg, sessao):
    with open(os.path.join(sessao, "meta.json"), encoding="utf-8") as fh:
        meta = json.load(fh)
    pasta = meta.get("pasta") or os.path.join(
        os.path.expanduser("~"), "Videos", "Gravador de Tela Local")
    os.makedirs(pasta, exist_ok=True)
    destino = os.path.join(pasta, nome_arquivo("Gravação recuperada", "mp4",
                                               pasta))
    montar(ffmpeg, sessao, meta, destino)
    shutil.rmtree(sessao, ignore_errors=True)
    return destino


# --------------------------------------------------------------------------
# Gravador (controle geral)
# --------------------------------------------------------------------------
class Gravador:
    """Estados: parado → gravando ⇄ pausando → pausado → … → salvando → parado.

    avisar(evento, dados) é chamado de outras threads com:
    iniciou, aviso, salvo (caminho), cancelado, erro (texto)."""

    def __init__(self, ffmpeg, avisar):
        self.ffmpeg = ffmpeg
        self.avisar = avisar
        self.estado = "parado"
        self.encoder = "nvenc"
        self._estado_lock = threading.Lock()
        self._seg_lock = threading.Lock()
        self._meta_lock = threading.Lock()

    # ---- início -----------------------------------------------------------
    def iniciar(self, cfg):
        """cfg: mon, regiao, fps, cq, som_pc, mic (nome ou None), pasta."""
        with self._estado_lock:
            if self.estado != "parado":
                return
            self.estado = "gravando"
        self.cfg = cfg
        self.sessao = tempfile.mkdtemp(prefix=PREFIXO_SESSAO)
        self.segmentos = []          # [{"arquivo", "v0", "fim"}]
        self.seg = None
        self.seg_info = None
        self.fontes = []
        self.silencio = None
        self.p = None
        self.n_seg = 0
        try:
            self._abrir_audio()
        except Exception as e:
            self.avisar("aviso", f"Áudio indisponível: {e}")
        try:
            self._salvar_meta()
            self._novo_segmento(primeiro=True)
        except Exception:
            self._descartar()
            raise
        threading.Thread(target=self._vigia, daemon=True).start()

    def _abrir_audio(self):
        if not (self.cfg["som_pc"] or self.cfg["mic"]):
            return
        import pyaudiowpatch as pa
        self.pa = pa
        self.p = pa.PyAudio()
        wasapi = self.p.get_host_api_info_by_type(pa.paWASAPI)
        if self.cfg["som_pc"]:
            try:
                loop = self.p.get_default_wasapi_loopback()
                saida = self.p.get_device_info_by_index(
                    wasapi["defaultOutputDevice"])
                try:
                    self.silencio = Silencio(pa, self.p, saida)
                except Exception:
                    self.silencio = None
                self.fontes.append(FonteAudio(
                    pa, self.p, loop, os.path.join(self.sessao, "pc.pcm")))
            except Exception as e:
                self.avisar("aviso", f"Sem som do PC: {e}")
        if self.cfg["mic"]:
            info = None
            for d in self.p.get_device_info_generator_by_host_api(
                    host_api_index=wasapi["index"]):
                if (d["name"] == self.cfg["mic"] and d["maxInputChannels"] > 0
                        and not d.get("isLoopbackDevice")):
                    info = d
                    break
            if info is None:
                self.avisar("aviso", "Microfone não encontrado")
            else:
                try:
                    self.fontes.append(FonteAudio(
                        pa, self.p, info, os.path.join(self.sessao,
                                                       "mic.pcm")))
                except Exception as e:
                    self.avisar("aviso", f"Sem microfone: {e}")

    def _salvar_meta(self):
        with self._meta_lock:
            segs = list(self.segmentos)
            if self.seg_info is not None:
                segs.append(self.seg_info)
            meta = {"fps": self.cfg["fps"], "pasta": self.cfg["pasta"],
                    "audios": [f.meta() for f in self.fontes],
                    "segmentos": segs}
            tmp = os.path.join(self.sessao, "meta.tmp")
            try:
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump(meta, fh)
                os.replace(tmp, os.path.join(self.sessao, "meta.json"))
            except Exception:
                pass

    def _novo_segmento(self, primeiro=False, reinicio=False):
        nome = f"seg_{self.n_seg:03d}.mkv"
        self.n_seg += 1
        info = {"arquivo": nome, "v0": None}
        self.seg_info = info

        def iniciou(seg):
            info["v0"] = seg.v0
            self._salvar_meta()
            if primeiro:
                self.avisar("iniciou", None)

        c = self.cfg
        seg = SegmentoVideo(self.ffmpeg, os.path.join(self.sessao, nome),
                            c["mon"], c["regiao"], c["fps"], c["cq"],
                            self.encoder, iniciou)
        self.seg = seg
        threading.Thread(target=self._vigiar_inicio,
                         args=(seg, primeiro, reinicio), daemon=True).start()

    def _vigiar_inicio(self, seg, primeiro, reinicio):
        limite = time.time() + 10
        while time.time() < limite:
            if seg.v0 is not None or not seg.rodando():
                break
            time.sleep(0.05)
        if seg.v0 is not None or seg is not self.seg:
            return
        if seg.rodando():
            seg.parar()
        with self._seg_lock:
            if seg is not self.seg or self.estado != "gravando":
                return
            self.seg = None
            self.seg_info = None
        if primeiro and self.encoder == "nvenc":
            self.encoder = "x264"   # sem NVIDIA: usa o processador
            self.avisar("aviso", "Placa de vídeo indisponível: gravando pelo "
                                 "processador")
            self._novo_segmento(primeiro=True)
        elif reinicio or not primeiro:
            # tela bloqueada / UAC: tenta de novo em 2 s
            time.sleep(2)
            if self.estado == "gravando" and self.seg is None:
                self._novo_segmento(reinicio=True)
        else:
            self.avisar("erro", "Não consegui iniciar a captura.\n\n"
                        + seg.erro.strip()[-800:])
            self._descartar()

    def _vigia(self):
        """Se a captura cair no meio (tela de bloqueio, UAC, troca de
        resolução), fecha o trecho e abre outro."""
        while self.estado in ("gravando", "pausando", "pausado"):
            time.sleep(0.5)
            seg = self.seg
            if (self.estado == "gravando" and seg is not None
                    and seg.v0 is not None and not seg.rodando()):
                with self._seg_lock:
                    if seg is not self.seg:
                        continue
                    self._guardar_segmento(seg)
                self.avisar("aviso", "A captura foi interrompida pelo Windows; "
                                     "retomando…")
                self._novo_segmento(reinicio=True)
            elif self.fontes and int(time.time()) % 5 == 0:
                self._salvar_meta()

    def _guardar_segmento(self, seg):
        """(com _seg_lock) registra o trecho terminado."""
        if seg.v0 is not None and os.path.isfile(seg.caminho):
            self.segmentos.append({
                "arquivo": os.path.basename(seg.caminho), "v0": seg.v0,
                "dur_est": max(0.0, (seg.t_ult_video or seg.v0) - seg.v0)})
        self.seg = None
        self.seg_info = None
        self._salvar_meta()

    def _fechar_segmento(self):
        with self._seg_lock:
            seg = self.seg
            if seg is None:
                return
            seg.parar()
            self._guardar_segmento(seg)

    # ---- pausa ------------------------------------------------------------
    def pausar(self):
        with self._estado_lock:
            if self.estado != "gravando":
                return
            self.estado = "pausando"
        self._fechar_segmento()
        with self._estado_lock:
            if self.estado == "pausando":
                self.estado = "pausado"

    def retomar(self):
        with self._estado_lock:
            if self.estado != "pausado":
                return
            self.estado = "gravando"
        self._novo_segmento()

    def tempo(self):
        """Segundos gravados (sem as pausas), para o cronômetro da barra."""
        total = sum(s.get("dur_est", 0.0) for s in self.segmentos)
        seg = self.seg
        if self.estado == "gravando" and seg is not None and seg.v0:
            total += max(0.0, time.perf_counter() - seg.v0)
        return total

    # ---- fim --------------------------------------------------------------
    def parar(self):
        with self._estado_lock:
            if self.estado not in ("gravando", "pausando", "pausado"):
                return
            self.estado = "salvando"
        threading.Thread(target=self._finalizar, daemon=True).start()

    def _encerrar_audio(self):
        for f in self.fontes:
            f.encerrar()
        if self.silencio:
            self.silencio.encerrar()
        if self.p:
            try:
                self.p.terminate()
            except Exception:
                pass
            self.p = None

    def _descartar(self):
        self._encerrar_audio()
        shutil.rmtree(self.sessao, ignore_errors=True)
        self.estado = "parado"

    def _finalizar(self):
        try:
            self._fechar_segmento()
            self._encerrar_audio()
            self._salvar_meta()
            if not self.segmentos:
                shutil.rmtree(self.sessao, ignore_errors=True)
                self.estado = "parado"
                self.avisar("cancelado", "Gravação muito curta: nada salvo")
                return
            pasta = self.cfg["pasta"]
            os.makedirs(pasta, exist_ok=True)
            destino = os.path.join(pasta, nome_arquivo("Gravação", "mp4",
                                                       pasta))
            with open(os.path.join(self.sessao, "meta.json"),
                      encoding="utf-8") as fh:
                meta = json.load(fh)
            montar(self.ffmpeg, self.sessao, meta, destino)
            shutil.rmtree(self.sessao, ignore_errors=True)
            self.estado = "parado"
            self.avisar("salvo", destino)
        except Exception as e:
            self.estado = "parado"
            self.avisar("erro", f"{e}\n\nOs arquivos da gravação continuam em:"
                        f"\n{self.sessao}\n(o app oferece recuperar na "
                        f"próxima vez que abrir)")
