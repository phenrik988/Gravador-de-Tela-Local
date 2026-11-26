# Instala o Gravador de Tela Local com atalhos na Área de Trabalho e no Menu Iniciar.
#
# O app roda por "Gravador de Tela Local.exe", que é uma CÓPIA do pythonw.exe (assinado
# pela Python Software Foundation, então o Smart App Control deixa rodar) com
# um pyvenv.cfg apontando para o Python instalado. Assim o Windows vê um
# programa próprio: fixar na barra de tarefas fixa o gravador, não o Python.
# Um .exe do PyInstaller sem assinatura é bloqueado pelo Smart App Control.
#
# Uso:  Instalar.bat   (ou: powershell -ExecutionPolicy Bypass -File tools\build.ps1)
$ErrorActionPreference = 'Stop'
$raiz = Split-Path $PSScriptRoot -Parent
$app  = Join-Path $raiz 'app'
$nome = 'Gravador de Tela Local'

# ---- requisitos ------------------------------------------------------------
$pyw_cmd = Get-Command pythonw -ErrorAction SilentlyContinue
$py_cmd  = Get-Command python  -ErrorAction SilentlyContinue
if (-not $pyw_cmd -or -not $py_cmd -or $py_cmd.Source -like '*WindowsApps*') {
    throw ('Python não encontrado. Instale o Python 3.12 ou mais novo em ' +
           'https://www.python.org/downloads/ (marque "Add python.exe to PATH") ' +
           'ou com: winget install Python.Python.3.12')
}
$home_py = Split-Path $pyw_cmd.Source
$python  = Join-Path $home_py 'python.exe'
$ok = & $python -c "import sys;print(int(sys.version_info>=(3,12)))"
if ($ok -ne '1') { throw 'É preciso Python 3.12 ou mais novo.' }
& $python -c "import tkinter" 2>$null
if ($LASTEXITCODE -ne 0) { throw 'Este Python não tem o tkinter (reinstale marcando "tcl/tk and IDLE").' }
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    throw ('FFmpeg não encontrado. Instale com: winget install Gyan.FFmpeg ' +
           '(depois feche e abra o terminal/instalador de novo)')
}

# ---- copia o app -----------------------------------------------------------
$destino = Join-Path $env:LOCALAPPDATA "Programs\$nome"
Get-CimInstance Win32_Process |
    Where-Object { $_.Name -in 'pythonw.exe', "$nome.exe" -and
                   $_.CommandLine -like '*gravador.py*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Sleep -Milliseconds 500
if (Test-Path $destino) { Remove-Item $destino -Recurse -Force }
New-Item -ItemType Directory -Force $destino | Out-Null
Copy-Item (Join-Path $app '*.py'), (Join-Path $app 'gravador.ico') $destino

# bibliotecas dentro da pasta do app (o venv não enxerga os pacotes do usuário)
"Instalando bibliotecas (Pillow, pyaudiowpatch)..."
& $python -m pip install --disable-pip-version-check -q --no-warn-script-location `
    --target (Join-Path $destino 'pacotes') pillow pyaudiowpatch
if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar Pillow/pyaudiowpatch na pasta do app' }

# ---- "Gravador de Tela Local.exe" = pythonw.exe copiado + DLLs + pyvenv.cfg -------------
$exe = Join-Path $destino "$nome.exe"
Copy-Item (Join-Path $home_py 'pythonw.exe') $exe
Get-ChildItem $home_py -Filter '*.dll' |
    Where-Object { $_.Name -like 'python3*.dll' -or $_.Name -like 'vcruntime140*.dll' } |
    ForEach-Object { Copy-Item $_.FullName $destino }
$ver = (& $python -c "import sys;print('%d.%d.%d'%sys.version_info[:3])").Trim()
@"
home = $home_py
include-system-site-packages = true
version = $ver
"@ | Out-File -Encoding ascii (Join-Path $destino 'pyvenv.cfg')
if ((Get-AuthenticodeSignature $exe).Status -ne 'Valid') {
    throw "Assinatura do $nome.exe não é válida (o Smart App Control bloquearia)"
}
# confere que o app acha tudo sozinho, sem os pacotes do usuário
$env:PYTHONNOUSERSITE = '1'
& $python -c "import sys;sys.path.insert(0,r'$destino\pacotes');import PIL.ImageTk,pyaudiowpatch"
$falhou = $LASTEXITCODE -ne 0
Remove-Item Env:\PYTHONNOUSERSITE
if ($falhou) { throw 'Pillow/pyaudiowpatch não carregam a partir da pasta do app' }

# ---- atalhos ---------------------------------------------------------------
$script = Join-Path $destino 'gravador.py'
$sh = New-Object -ComObject WScript.Shell
foreach ($lnk in @(
    (Join-Path ([Environment]::GetFolderPath('Desktop')) "$nome.lnk"),
    (Join-Path ([Environment]::GetFolderPath('Programs')) "$nome.lnk"))) {
    if (Test-Path $lnk) { Remove-Item $lnk -Force }
    $s = $sh.CreateShortcut($lnk)
    $s.TargetPath = $exe
    $s.Arguments = "`"$script`""
    $s.WorkingDirectory = $destino
    $s.IconLocation = (Join-Path $destino 'gravador.ico') + ',0'
    $s.Description = 'Gravador de tela (F2 grava/para, F3 pausa, F4 print)'
    $s.Save()
}
"Instalado em: $destino"
