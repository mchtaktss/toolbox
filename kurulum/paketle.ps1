# Toolbox.exe ve kurulum dosyasini uretir. Cikti: cikti\Toolbox-Kurulum-<surum>.exe
# -Imzala: dosya yollarini alip imzalayan bir PowerShell betigi (istege bagli).
param([string]$Imzala = '', [string]$Python = "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe")
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)
$disla = 'numpy','pandas','matplotlib','scipy','tkinter','IPython','pytest','torch','onnxruntime','pymupdf4llm','pymupdf.layout','PySide6.QtWebEngineCore','PySide6.QtQml','PySide6.QtQuick','PySide6.QtPdf'
$arg = @('-m','PyInstaller','--noconfirm','--clean','--windowed','--noupx','--log-level','WARN','--name','Toolbox','--icon','toolbox.ico','--version-file','kurulum\surum.txt','--specpath','build','--add-data',"$PWD\toolbox.ico;.",'--add-data',"$PWD\diller;diller")
$arg[($arg.IndexOf('--icon') + 1)] = "$PWD\toolbox.ico"
$arg[($arg.IndexOf('--version-file') + 1)] = "$PWD\kurulum\surum.txt"
# Medya denetimi ve ses alma, calisirken yuklenen parcalardir.
$arg += '--collect-all','winrt','--collect-all','pyaudiowpatch'
foreach ($d in $disla) { $arg += '--exclude-module', $d }
$ErrorActionPreference = 'Continue'
& $Python @arg toolbox.py
if ($LASTEXITCODE) { exit 1 }
if ($Imzala) { & $Imzala dist\Toolbox\Toolbox.exe }
$iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" | Where-Object { Test-Path $_ } | Select-Object -First 1
& $iscc /Q kurulum\toolbox.iss
if ($LASTEXITCODE) { exit 1 }
$kurulum = Get-ChildItem cikti\Toolbox-Kurulum-*.exe | Sort-Object LastWriteTime | Select-Object -Last 1
if ($Imzala) { & $Imzala $kurulum.FullName }
"HAZIR: $($kurulum.FullName) $([math]::Round($kurulum.Length/1MB,1)) MB"
