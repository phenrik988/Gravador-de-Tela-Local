"""Fluxo completo pela barra: contagem, esconder barra, pausa, print, parar."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import gravador  # noqa: E402

a = gravador.App()
original = {k: a.cfg.get(k) for k in ("pasta", "contagem", "esconder_barra",
                                      "fonte")}
pasta = os.path.join(tempfile.gettempdir(), "GravadorTelaLocal_teste", "fluxo")
os.makedirs(pasta, exist_ok=True)
for f in os.listdir(pasta):
    os.remove(os.path.join(pasta, f))
a.cfg.update(pasta=pasta, contagem=3, esconder_barra=True,
             fonte={"tipo": "tela", "monitor": 2})
eventos = []
orig = a.gravador.avisar
a.gravador.avisar = lambda e, d: (eventos.append(e), orig(e, d))
W = gravador.win
log = []


def passo(n):
    est = a.gravador.estado
    if n == 0:
        a.gravar_parar()                              # começa a contagem
        log.append(f"contagem ativa: {a.contagem is not None}")
    elif n == 1:
        log.append(f"após contagem: estado={est} "
                   f"barra minimizada={W.esta_minimizada(a.root)} "
                   f"título='{a.root.title()}'")
        a.pausar()
    elif n == 2:
        log.append(f"pausa: estado={est} timer='"
                   f"{a.b_fonte.itemcget(a.b_fonte.txt, 'text')}'")
        a.pausar()
    elif n == 3:
        log.append(f"continuou: estado={est}")
        a.tirar_print()
    elif n == 4:
        a.gravar_parar()
    elif n == 5:
        if "salvo" not in eventos and "erro" not in eventos:
            a.root.after(400, lambda: passo(5))
            return
        log.append(f"fim: eventos={eventos} barra minimizada="
                   f"{W.esta_minimizada(a.root)}")
        a.cfg.update(original)
        a.salvar()
        a.root.after(1500, a.root.destroy)
        return
    a.root.after([4300, 2000, 1500, 1500, 0][n], lambda: passo(n + 1))


a.root.after(1500, lambda: passo(0))
a.rodar()
for l in log:
    print(l)
print("arquivos:", sorted(os.listdir(pasta)))
