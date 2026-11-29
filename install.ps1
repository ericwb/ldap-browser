# Installs the LDAP Browser native helper for Firefox, Chrome and other
# Chromium-based browsers (Chromium, Edge, Brave, Vivaldi) on Windows.
#   powershell -ExecutionPolicy Bypass -File install.ps1                      install / update
#   powershell -ExecutionPolicy Bypass -File install.ps1 -ExtensionId <id>    also allow another
#                                                                             Chrome extension ID (e.g.
#                                                                             the Chrome Web Store build)
#   powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall
#   ... -Python <path to python.exe>    use this Python (3.11+) instead of searching
#   ... -Quiet                          skip the "Next:" hints (used by get-helper.ps1)
param([switch]$Uninstall, [string[]]$ExtensionId = @(), [string]$Python = "", [switch]$Quiet)
$ErrorActionPreference = "Stop"

$Name = "ldap_browser_host"
# Chrome: ID of the unpacked extension, fixed by the "key" in
# platforms\chrome\manifest.json.
$ExtIds = @("nafnjcbgakncgbjkadbdonfdpkhcjddf")
# Firefox: the add-on ID in platforms\firefox\manifest.json.
$FirefoxId = "ldap-browser@ericwb.github.io"
foreach ($id in $ExtensionId) {
  if ($id -cnotmatch '^[a-p]{32}$') { Write-Error "-ExtensionId needs a 32-letter Chrome extension ID (a-p): $id"; exit 1 }
  if ($ExtIds -notcontains $id) { $ExtIds += $id }
}
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$HostDir = Join-Path $Root "host"
$Venv = Join-Path $HostDir ".venv"
$Launcher = Join-Path $HostDir "$Name.bat"
$Manifest = Join-Path $HostDir "$Name.json"
$FirefoxManifest = Join-Path $HostDir "$Name.firefox.json"
$FirefoxKey = "HKCU:\Software\Mozilla\NativeMessagingHosts\$Name"
# Each Chromium-based browser looks up native hosts under its own key.
# (Brave reads Google Chrome's key.)
$RegKeys = @(
  "HKCU:\Software\Google\Chrome\NativeMessagingHosts\$Name",
  "HKCU:\Software\Chromium\NativeMessagingHosts\$Name",
  "HKCU:\Software\Microsoft\Edge\NativeMessagingHosts\$Name",
  "HKCU:\Software\Vivaldi\NativeMessagingHosts\$Name"
)

if ($Uninstall) {
  Remove-Item -Force -ErrorAction SilentlyContinue $Launcher, $Manifest, $FirefoxManifest
  Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $Venv
  foreach ($k in $RegKeys + $FirefoxKey) { Remove-Item -Force -ErrorAction SilentlyContinue $k }
  Write-Host "Uninstalled."
  exit 0
}

# Oldest Python still supported upstream (3.10 reached end-of-life 2026-10-01).
# Bump as releases age out: https://devguide.python.org/versions/
$MinMinor = 11

# Candidate interpreters, best first: the py launcher (newest installed
# Python 3), then whatever `python` is on PATH.
$Candidates = @()
if (Get-Command py -ErrorAction SilentlyContinue) { $Candidates += ,@("py", "-3") }
if (Get-Command python -ErrorAction SilentlyContinue) { $Candidates += ,@("python") }

$PyExe = $null
$PyArgs = @()
if ($Python) { $Candidates = @(,@($Python)) }
foreach ($c in $Candidates) {
  $exe = $c[0]
  $extra = @($c | Select-Object -Skip 1)
  & $exe @extra -c "import sys; sys.exit(not (sys.version_info[0] == 3 and sys.version_info[1] >= $MinMinor))" 2>$null
  if ($LASTEXITCODE -eq 0) { $PyExe = $exe; $PyArgs = $extra; break }
}
if (-not $PyExe) {
  if ($Python) { Write-Error "$Python is not Python 3.$MinMinor or newer." ; exit 1 }
  Write-Error "Python 3.$MinMinor or newer is required; older releases are end-of-life. Install a current Python from python.org."
  exit 1
}
$Info = & $PyExe @PyArgs -c "import sys; print(sys.version.split()[0], 'at', sys.executable)"
Write-Host "Using Python $Info"

if (Test-Path $Venv) { Remove-Item -Recurse -Force $Venv }
& $PyExe @PyArgs -m venv $Venv
if ($LASTEXITCODE -ne 0) { Write-Error "Creating the virtualenv in $Venv failed."; exit 1 }
$VenvPython = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
  Get-ChildItem -Recurse $Venv | Select-Object -First 40 | ForEach-Object { Write-Host $_.FullName }
  Write-Error "The virtualenv has no $VenvPython."
  exit 1
}
& $VenvPython -m pip install --quiet --disable-pip-version-check -r (Join-Path $HostDir "requirements.txt")
if ($LASTEXITCODE -ne 0) { Write-Error "Installing the helper's Python packages failed."; exit 1 }

# Browsers parse these manifests as plain JSON, which may not start with a
# byte-order mark; Windows PowerShell 5.1's "-Encoding UTF8" writes one.
function Write-Utf8NoBom([string]$Path) {
  [System.IO.File]::WriteAllText($Path, ($input | Out-String), (New-Object System.Text.UTF8Encoding $false))
}

Set-Content -Encoding ASCII -Path $Launcher -Value "@echo off`r`n`"$VenvPython`" -I `"$HostDir\ldap_browser_host.py`" %*"

@{
  name = $Name
  description = "LDAP Browser native helper"
  path = $Launcher
  type = "stdio"
  allowed_origins = @($ExtIds | ForEach-Object { "chrome-extension://$_/" })
} | ConvertTo-Json | Write-Utf8NoBom $Manifest

# Firefox uses the same format, but lists add-on IDs in allowed_extensions.
@{
  name = $Name
  description = "LDAP Browser native helper"
  path = $Launcher
  type = "stdio"
  allowed_extensions = @($FirefoxId)
} | ConvertTo-Json | Write-Utf8NoBom $FirefoxManifest

foreach ($k in $RegKeys) {
  New-Item -Force -Path $k | Out-Null
  Set-ItemProperty -Path $k -Name "(Default)" -Value $Manifest
}
New-Item -Force -Path $FirefoxKey | Out-Null
Set-ItemProperty -Path $FirefoxKey -Name "(Default)" -Value $FirefoxManifest
Write-Host "Registered $Manifest for Chrome, Chromium, Edge, Brave and Vivaldi"
Write-Host "Registered $FirefoxManifest for Firefox"
Write-Host "Allowed extensions: Firefox $FirefoxId; Chrome $($ExtIds -join ', ')"
if ($Quiet) { exit 0 }
if (Test-Path (Join-Path $Root "platforms")) {
  Write-Host "Next: run scripts\build.sh (e.g. in Git Bash), then load the extension:"
  Write-Host "  Chrome:  chrome://extensions -> Developer mode -> Load unpacked -> $Root\build\chrome"
  Write-Host "  Firefox: about:debugging#/runtime/this-firefox -> Load Temporary Add-on -> $Root\build\firefox\manifest.json"
} else {
  Write-Host "Next: install the LDAP Browser extension (Firefox: from addons.mozilla.org;"
  Write-Host "  Chrome: unzip ldap-browser-chrome-<version>.zip from the same release, then"
  Write-Host "  chrome://extensions -> Developer mode -> Load unpacked)."
}
