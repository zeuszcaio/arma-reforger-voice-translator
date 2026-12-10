# Installs the program silently, opens it twice and uninstalls it, checking each step.
# Used by .github/workflows/test.yml (needs a clean Windows user, like GitHub's runner).
param([string]$Setup = "dist/Setup.exe")
$ErrorActionPreference = "Stop"
$failed = 0
function Check($ok, $name) {
    if ($ok) { Write-Host "PASS $name"; Write-Host "::notice title=PASS::$name" }
    else { Write-Host "FAIL $name"; Write-Host "::error title=FAIL::$name"; $script:failed++ }
}

$app = Join-Path $env:LOCALAPPDATA "Programs\ReforgerVoiceTranslator"
$exe = Join-Path $app "ReforgerVoiceTranslator.exe"
$data = Join-Path $env:APPDATA "ReforgerVoiceTranslator"
$desktop = [Environment]::GetFolderPath("Desktop")
$startMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"

# 1. Silent install in Brazilian Portuguese
$p = Start-Process $Setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LANG=brazilianportuguese" -Wait -PassThru
Check ($p.ExitCode -eq 0) "installer finished (exit code $($p.ExitCode))"
Check (Test-Path $exe) "program installed in %LOCALAPPDATA%\Programs\ReforgerVoiceTranslator"
Check (Test-Path (Join-Path $app "unins000.exe")) "uninstaller created"
Check (Test-Path (Join-Path $desktop "Reforger Voice Translator.lnk")) "Desktop icon created"
Check (Test-Path (Join-Path $startMenu "Reforger Voice Translator.lnk")) "Start menu icon created"
Check ((Get-Content (Join-Path $app "install_language.txt") -Raw).Trim() -eq "brazilianportuguese") "installer language saved"

# 2. First run: creates the data folder and opens the installation check
$proc = Start-Process $exe -PassThru
Start-Sleep -Seconds 25
Check (-not $proc.HasExited) "program is running 25 s after opening (first run)"
Check (Test-Path (Join-Path $data "config.ini")) "config.ini created in %APPDATA%\ReforgerVoiceTranslator"
Check (Test-Path (Join-Path $data "vocabulary.txt")) "vocabulary.txt created in %APPDATA%"
$cfg = Get-Content (Join-Path $data "config.ini") -Raw
Check ($cfg -match "(?m)^menu_language = portuguese") "menu language set from the installer (portuguese)"
Check ($cfg -match "(?m)^output_language = portuguese") "subtitle language set from the installer (portuguese)"
$log = Get-Content (Join-Path $data "log.txt") -Raw
Check ($log -match "Opening the installation check") "installation check opened on first run"
Check (-not ($log -match "===== ERROR")) "no error in the log (first run)"
Write-Host "----- log.txt (first run) -----"; Write-Host $log
Stop-Process -Id $proc.Id -Force
Start-Sleep -Seconds 2

# 3. Second run with a (fake) key: the translator starts its threads
Set-Content -Path (Join-Path $data "groq_key.txt") -Value "gsk_fake_key_for_test" -Encoding utf8
(Get-Content (Join-Path $data "config.ini")) -replace "^setup_check_done = .*", "setup_check_done = yes" |
    Set-Content (Join-Path $data "config.ini") -Encoding utf8
$proc = Start-Process $exe -PassThru
Start-Sleep -Seconds 25
Check (-not $proc.HasExited) "program is running 25 s after opening (normal run)"
$log = Get-Content (Join-Path $data "log.txt") -Raw
Check ($log -match "Settings loaded") "settings loaded"
Check ($log -match "4 threads") "capture, analysis, transcription and translation started"
Write-Host "----- log.txt (normal run) -----"; Write-Host $log
# The runner has no sound card: an audio error here is expected and only reported.
if ($log -match "===== ERROR") { Write-Host "::notice title=INFO::error in the normal run log (the test machine has no sound card)" }
Get-Process | Where-Object { $_.Path -eq $exe } | Stop-Process -Force
Get-Process cmd, powershell -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -like "*Reforger*" } | Stop-Process -Force
Start-Sleep -Seconds 2

# 4. Silent uninstall
$p = Start-Process (Join-Path $app "unins000.exe") -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait -PassThru
Start-Sleep -Seconds 3
Check (-not (Test-Path $exe)) "uninstall removed the program"
Check (-not (Test-Path (Join-Path $desktop "Reforger Voice Translator.lnk"))) "uninstall removed the Desktop icon"
Check (Test-Path (Join-Path $data "config.ini")) "silent uninstall kept the settings (it only asks when not silent)"

Write-Host "`n$failed failed"
exit $failed
