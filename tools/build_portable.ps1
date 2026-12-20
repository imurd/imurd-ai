# Portable build: the app with an embedded Python 3.12 and its dependencies. Unpack and run start.bat,
# no Python, PATH or venv needed. Requires a host Python 3.12 with pip to fetch the wheels.
param(
    [string]$Out = "dist",
    [string]$Python = "python"
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$version = (& $Python -c "import ast,sys;print(next(n.value.value for n in ast.parse(open('core.py',encoding='utf8').read()).body if isinstance(n,ast.Assign) and n.targets[0].id=='VERSION'))")
$name = "imurd-ai-$version-win64"
$dist = Join-Path $root $Out
$app = Join-Path $dist $name
if (Test-Path $app) { Remove-Item -Recurse -Force $app }
New-Item -ItemType Directory -Force $app | Out-Null

# Embedded Python, pinned version and checksum.
$embedUrl = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip'
$embedSha = '4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3'
$zip = Join-Path $dist 'python-embed.zip'
if (-not (Test-Path $zip) -or (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() -ne $embedSha) {
    Invoke-WebRequest -Uri $embedUrl -OutFile $zip -UseBasicParsing
}
if ((Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() -ne $embedSha) { throw 'SHA-256 of the embedded Python does not match' }
Expand-Archive -Path $zip -DestinationPath (Join-Path $app 'python')

# site-packages for the wheels and the app folder on sys.path.
$pth = Join-Path $app 'python\python312._pth'
Set-Content -Path $pth -Encoding ascii -Value @('python312.zip', '.', 'Lib\site-packages', '..', 'import site')
& $Python -m pip install --disable-pip-version-check --quiet --only-binary=:all: --platform win_amd64 --python-version 3.12 `
    --target (Join-Path $app 'python\Lib\site-packages') -r requirements.txt
if ($LASTEXITCODE) { throw 'pip install failed' }

# The app without development files.
$skip = '^(check.*\.py|run-checks\.bat|bench/|tools/|\.github/|\.git)'
git ls-files | Where-Object { $_ -notmatch $skip } | ForEach-Object {
    $dest = Join-Path $app $_
    New-Item -ItemType Directory -Force (Split-Path -Parent $dest) | Out-Null
    Copy-Item -LiteralPath $_ -Destination $dest
}
$archive = Join-Path $dist "$name.zip"
if (Test-Path $archive) { Remove-Item -Force $archive }
# zipfile writes forward slashes; Compress-Archive of PowerShell 5.1 writes backslashes that other tools misread.
& $Python -c "import shutil,sys;shutil.make_archive(sys.argv[1][:-4],'zip',sys.argv[2],sys.argv[3])" $archive $dist $name
if ($LASTEXITCODE) { throw 'zip failed' }
$hash = (Get-FileHash $archive -Algorithm SHA256).Hash.ToLower()
# One line with LF: sha256sum -c reads CR as part of the file name.
[IO.File]::WriteAllText("$archive.sha256", "$hash  $name.zip`n")
Write-Host "$archive"
Write-Host "SHA-256 $hash"
