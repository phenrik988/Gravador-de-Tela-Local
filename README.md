# Gravador de Tela Local

Gravador de tela simples para Windows, no estilo do antigo oCam: uma barra
flutuante discreta que grava a tela e **salva o vídeo direto na pasta**, sem
editor depois de gravar, sem zoom automático, sem conta e sem nuvem. Tudo
roda no seu computador.

<p align="center">
  <img src="docs/barra.png" alt="Barra do Gravador de Tela Local pronta para gravar" width="640"><br>
  <img src="docs/gravando.png" alt="Barra gravando, com o cronômetro em 01:23" width="640">
</p>

- Grava a **tela inteira**, uma **área** (arrastando) ou uma **janela**
- **Som do PC** e **microfone** juntos, sincronizados com o vídeo
- **Webcam** opcional em uma bolinha redonda (arraste para mover, 3 tamanhos)
- **Pausar/continuar**, **contagem** antes de gravar e **print** (PNG)
- A barra **não aparece no vídeo** e pode se esconder enquanto grava
- Se o PC travar no meio, a gravação é **recuperada** ao abrir de novo
- Usa a placa de vídeo NVIDIA quando tem (leve); sem ela, usa o processador

## Baixar e instalar

1. Instale os requisitos (uma vez só), no PowerShell:

   ```powershell
   winget install Python.Python.3.12
   ```

   ```powershell
   winget install Gyan.FFmpeg
   ```

   Ou instale o Python pelo site [python.org](https://www.python.org/downloads/)
   marcando **"Add python.exe to PATH"**.

2. Baixe o `.zip` da última versão na página
   [**Releases**](../../releases/latest) e extraia numa pasta qualquer.

3. Dê dois cliques em **`Instalar.bat`**.

4. Abra o **Gravador de Tela Local** pela Área de Trabalho ou pelo Menu
   Iniciar. Pode fixar na barra de tarefas (Menu Iniciar › botão direito ›
   Fixar).

Requisitos: Windows 10 ou 11 (64 bits), Python 3.12 ou mais novo, FFmpeg.

## Usar

- **F2** grava / para · **F3** pausa / continua · **F4** print
- Os vídeos vão para `Vídeos\Gravador de Tela Local` (muda no menu ⋮ ›
  Pasta das gravações)
- Passe o mouse em cima de um botão para ver o que ele faz

| Botão | O que faz |
|---|---|
| ⠿ | arrastar a barra |
| Tela 1 ⌄ | o que gravar: tela inteira, uma área (arrastando) ou uma janela |
| 🎤 | liga/desliga o microfone (qual microfone: menu ⋮) |
| 📷 | liga/desliga a bolinha da webcam (aparece no vídeo) |
| ⏱ | contagem antes de gravar: 0 → 3 → 5 → 10 s. Gravando, vira **pausar** |
| ● | gravar / parar |
| ⋮ | opções: mostrar barra no vídeo, esconder barra ao gravar, pasta, som do PC, microfone, câmera, FPS, qualidade |

- A barra, os menus e os avisos **não aparecem no vídeo** (a não ser que você
  ligue "Mostrar barra na gravação").
- **Esconder barra ao gravar**: ao começar, a barra vai para a barra de
  tarefas e volta sozinha quando o vídeo é salvo.
- Ao salvar aparece um aviso com **Abrir pasta** e **Assistir**.

<p align="center">
  <img src="docs/menu.png" alt="Menu de opções (⋮) do Gravador de Tela Local" width="560">
</p>

## Como funciona

- **Vídeo:** FFmpeg `ddagrab` (captura pela GPU, com cursor) + `h264_nvenc`
  (NVIDIA) ou `libx264`. Gravado em trechos `.mkv` que sobrevivem a quedas.
- **Áudio:** WASAPI (`pyaudiowpatch`): som do PC (loopback) e microfone,
  gravados contínuos com a hora exata de cada amostra.
- **Sincronia:** cada trecho de vídeo sabe quando começou; na montagem o áudio
  é recortado nessas janelas. Diferença medida: 0 a 40 ms.
- **Segurança:** os processos do FFmpeg morrem junto com o app (Job Object do
  Windows), nada fica gravando escondido.
- **Instalação:** o `Instalar.bat` cria `Gravador de Tela Local.exe`, uma
  cópia do `pythonw.exe` (assinado pela Python Software Foundation) com um
  `pyvenv.cfg`. Assim o Windows trata o gravador como um programa próprio, e o
  **Smart App Control** do Windows 11 não bloqueia (ele bloqueia `.exe` novos
  sem assinatura, como os gerados pelo PyInstaller).

## Arquivos

- `app/motor.py`: captura, áudio, pausa, montagem, recuperação
- `app/win.py`: chamadas do Windows (janelas, miniaturas, esconder da captura)
- `app/gravador.py`: a barra, os menus, avisos e atalhos
- `Instalar.bat` / `tools/build.ps1`: instala em
  `%LOCALAPPDATA%\Programs\Gravador de Tela Local`
- `tools/teste_*.py`: testes (motor, sincronia A/V, barra, arrasto, fluxo,
  recuperação, abertura)
- `tools/fotos_readme.py`: gera as imagens de `docs/`

Erros ficam em `%APPDATA%\GravadorTelaLocal\erro.log`. Para desinstalar,
apague a pasta `%LOCALAPPDATA%\Programs\Gravador de Tela Local` e os atalhos.

## Limitações conhecidas

- Atalhos F2/F3/F4 são globais: enquanto o app está aberto, eles não chegam a
  outros programas (ex.: F2 para renomear no Explorer).
- Uma área precisa ficar dentro de um monitor só.
- A webcam só pode ser usada por um app por vez (feche Meet/Zoom antes).

## Licença

[MIT](LICENSE)
