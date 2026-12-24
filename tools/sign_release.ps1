# Signs imurd.exe of a published Windows release with a code-signing certificate of this computer (Certum through
# SimplySign Desktop, or any certificate in the store) and replaces the archive and its .sha256 in the release.
# GitHub Actions checks and builds the release; the key never leaves this computer.
#
#   ./tools/sign_release.ps1 -Tag v0.1.0-alpha.1 [-Thumbprint <SHA-1 of the certificate>] [-DryRun]
#
# Without -Thumbprint the only code-signing certificate of the current user is used. -DryRun signs and checks the
# archive in dist/ but uploads nothing.
param(
    [Parameter(Mandatory = $true)][string]$Tag,
    [string]$Thumbprint = '',
    [string]$Timestamp = 'http://time.certum.pl',
    [string]$Python = 'python',
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$version = $Tag.TrimStart('v')
$name = "imurd-ai-$version-win64"
$work = Join-Path $root "dist\sign-$version"
if (Test-Path $work) { Remove-Item -Recurse -Force $work }
New-Item -ItemType Directory -Force $work | Out-Null

function Find-SignTool {
    $found = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if ($found) { return $found.Source }
    $kits = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\bin'
    $tool = Get-ChildItem $kits -Recurse -Filter signtool.exe -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -match '\\x64\\' } | Sort-Object FullName | Select-Object -Last 1
    if (-not $tool) { throw 'signtool.exe not found: install the Windows SDK "Signing Tools for Desktop Apps" (winget install Microsoft.WindowsSDK.10.0.26100)' }
    return $tool.FullName
}

# The certificate: the given one, or the only code-signing certificate of this user.
$certs = @(Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert | Where-Object { $_.NotAfter -gt (Get-Date) })
if ($Thumbprint) { $certs = @($certs | Where-Object Thumbprint -eq $Thumbprint.ToUpper()) }
if ($certs.Count -ne 1) {
    throw "Expected one valid code-signing certificate, found $($certs.Count). Start SimplySign Desktop and connect, or pass -Thumbprint."
}
$cert = $certs[0]
Write-Host "Certificate: $($cert.Subject), valid until $($cert.NotAfter.ToString('yyyy-MM-dd'))"

# The archive GitHub built, checked against its .sha256 before anything is changed.
gh release download $Tag --repo imurd/imurd-ai --dir $work --pattern "$name.zip" --pattern "$name.zip.sha256"
if ($LASTEXITCODE) { throw "Could not download $name.zip of $Tag" }
$zip = Join-Path $work "$name.zip"
$expected = (Get-Content -Raw (Join-Path $work "$name.zip.sha256")).Split(' ')[0].Trim()
if ((Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() -ne $expected) { throw 'The downloaded archive does not match its .sha256' }

$tree = Join-Path $work 'tree'
& $Python -c "import shutil,sys;shutil.unpack_archive(sys.argv[1],sys.argv[2])" $zip $tree
if ($LASTEXITCODE) { throw 'unzip failed' }
$exe = Join-Path $tree "$name\imurd.exe"
if ((Get-AuthenticodeSignature $exe).Status -eq 'Valid') { throw "imurd.exe of $Tag is already signed" }

$signtool = Find-SignTool
& $signtool sign /sha1 $cert.Thumbprint /fd sha256 /tr $Timestamp /td sha256 /d 'imurd AI' /du 'https://github.com/imurd/imurd-ai' $exe
if ($LASTEXITCODE) { throw 'signtool sign failed' }
& $signtool verify /pa /q $exe
if ($LASTEXITCODE) { throw 'signtool verify failed' }
$signature = Get-AuthenticodeSignature $exe
if ($signature.Status -ne 'Valid' -or -not $signature.TimeStamperCertificate) { throw "Signature not valid or without timestamp: $($signature.StatusMessage)" }
if ((& $exe --version) -ne "imurd AI $version") { throw 'The signed imurd.exe does not report its version' }

# The same layout as tools/build_portable.ps1: forward slashes, one top folder, one LF line in .sha256.
$signed = Join-Path $work "signed\$name.zip"
New-Item -ItemType Directory -Force (Split-Path $signed) | Out-Null
& $Python -c "import shutil,sys;shutil.make_archive(sys.argv[1][:-4],'zip',sys.argv[2],sys.argv[3])" $signed $tree $name
if ($LASTEXITCODE) { throw 'zip failed' }
$hash = (Get-FileHash $signed -Algorithm SHA256).Hash.ToLower()
[IO.File]::WriteAllText("$signed.sha256", "$hash  $name.zip`n")
Write-Host "Signed: $signed"
Write-Host "SHA-256 $hash"
if ($DryRun) { Write-Host 'Dry run: nothing uploaded'; exit 0 }
gh release upload $Tag --repo imurd/imurd-ai --clobber $signed "$signed.sha256"
if ($LASTEXITCODE) { throw 'Upload failed' }
Write-Host "Replaced $name.zip and its .sha256 in $Tag"
