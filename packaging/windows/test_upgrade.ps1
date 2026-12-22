# Oppgradering fra en ekte, tidligere installer (brukes av windows.yml): den gamle versjonen
# installeres, brukeren har lister og valg, og den nye installeres over. Sjekker at det blir én
# installasjon, at det gamle programnavnet er borte, og at innstillingene er beholdt og leses.
# Til slutt avinstalleres alt, så neste steg begynner på en ren maskin.
param([Parameter(Mandatory)][string]$OldSetup)
$ErrorActionPreference = "Stop"
$data = Join-Path $env:APPDATA "xlent-scanner-light"
$settings = Join-Path $data "innstillinger.json"
$info = Join-Path $data "kjorer.json"
$uninstall = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall"
function Install([string]$setup) {
  $p = Start-Process -FilePath $setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER" -Wait -PassThru
  if ($p.ExitCode -ne 0) { throw "Installasjon av $setup feilet med kode $($p.ExitCode)" }
}
function Entries { @(Get-ChildItem $uninstall | Where-Object { $_.GetValue("DisplayName") -match "Redaction Scanner|XLENT scanner light" }) }

Install $OldSetup
$e = Entries
if ($e.Count -ne 1) { throw "Den gamle versjonen ble ikke installert" }
$oldDir = $e[0].GetValue("InstallLocation").TrimEnd("\")
Write-Host "OK: $($e[0].GetValue('DisplayName')) $($e[0].GetValue('DisplayVersion')) installert i $oldDir"

# Slik innstillingene ser ut hos en bruker av den gamle versjonen (etnisitet var et eget valg til og med 0.6.0).
New-Item -ItemType Directory -Force $data | Out-Null
$before = @{ version = 1; allow = @("Prosjekt Lysglimt"); deny = @("Kodenavn Nordstjerne"); ignore = @("*.tmp")
  clients = @("Eksempelkunden"); patterns = @(@{ name = "Saksnummer"; regex = "SAK-\d{4}"; severity = "rød"; ignore_case = $false })
  disabled = @("ethnicity", "url"); redact_possible = $false; redact_companies = $true } | ConvertTo-Json -Depth 4
[IO.File]::WriteAllText($settings, $before, [Text.UTF8Encoding]::new($false))

Install (Get-ChildItem dist\installer\*.exe | Select-Object -First 1).FullName
$e = Entries
if ($e.Count -ne 1) { throw "Feil antall installasjoner etter oppgradering: $($e.Count)" }
if ($e[0].GetValue("DisplayName") -ne "Redaction Scanner") { throw "Feil navn etter oppgradering: $($e[0].GetValue('DisplayName'))" }
$dir = $e[0].GetValue("InstallLocation").TrimEnd("\")
$exe = Join-Path $dir "Redaction Scanner.exe"
if (-not (Test-Path $exe)) { throw "Finner ikke $exe" }
if (Test-Path (Join-Path $dir "XLENT scanner light.exe")) { throw "Den gamle exe-filen ligger igjen" }
Write-Host "OK: én installasjon, nytt navn, i $dir"

# Programmet leser de gamle innstillingene.
Start-Process -FilePath $exe
$end = (Get-Date).AddSeconds(60)
while (-not (Test-Path $info)) { if ((Get-Date) -gt $end) { throw "Programmet startet ikke" }; Start-Sleep -Milliseconds 300 }
Start-Sleep -Seconds 1
$i = Get-Content $info -Raw | ConvertFrom-Json
$s = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$($i.port)/settings-get" -Headers @{ "X-Token" = $i.token } -ContentType "application/json" -Body "{}"
if ($s.deny -notcontains "Kodenavn Nordstjerne" -or $s.allow -notcontains "Prosjekt Lysglimt" -or $s.clients -notcontains "Eksempelkunden") { throw "Listene ble ikke med" }
if ($s.patterns_text -notmatch "Saksnummer") { throw "Egne mønstre ble ikke med" }
if (($s.disabled -join ",") -ne "special,url") { throw "Av/på-valgene ble ikke med: $($s.disabled -join ',')" }
if ($s.redact_possible -ne $false -or $s.redact_companies -ne $true) { throw "Sladdevalgene ble ikke med" }
Write-Host "OK: lister, mønstre og valg fra den gamle versjonen er beholdt"

Start-Process -FilePath $exe -ArgumentList "--avslutt" -Wait | Out-Null
$p = Start-Process -FilePath (Join-Path $dir "unins000.exe") -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait -PassThru
$end = (Get-Date).AddSeconds(60)
while ((Entries).Count -ne 0 -or (Test-Path $exe)) { if ((Get-Date) -gt $end) { throw "Avinstalleringen ble ikke ferdig" }; Start-Sleep -Milliseconds 300 }
Remove-Item -Recurse -Force $data
Write-Host "OK: oppgraderingsprøven er ryddet bort"
