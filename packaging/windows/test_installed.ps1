# Prøver det installerte programmet på en Windows-maskin (brukes av windows.yml):
# menyvalget i registeret, at filer åpnes i vinduet som kjører, mappevakten, og ryddig avinstallering.
$ErrorActionPreference = "Stop"
$dir = Join-Path $env:LOCALAPPDATA "Programs\Redaction Scanner"
$exe = Join-Path $dir "Redaction Scanner.exe"
$data = Join-Path $env:APPDATA "xlent-scanner-light"
$info = Join-Path $data "kjorer.json"
$classes = "HKCU:\Software\Classes"
$run = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
$verbs = @(".docx", ".xlsx", ".pptx", ".pdf", ".eml", ".txt", ".md", ".csv", ".zip" |
  ForEach-Object { "$classes\SystemFileAssociations\$_\shell\XlentScannerLight" }) + "$classes\Directory\shell\XlentScannerLight"

function Wait-For([string]$what, [scriptblock]$check, [int]$seconds = 60) {
  $end = (Get-Date).AddSeconds($seconds)
  while (-not (& $check)) {
    if ((Get-Date) -gt $end) { throw "Tidsavbrudd: $what" }
    Start-Sleep -Milliseconds 300
  }
  Write-Host "OK: $what"
}
function Api([string]$path, $body = @{}) {
  $i = Get-Content $info -Raw | ConvertFrom-Json
  Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$($i.port)$path" -Headers @{ "X-Token" = $i.token } `
    -ContentType "application/json" -Body ([Text.Encoding]::UTF8.GetBytes(($body | ConvertTo-Json)))
}
function Running { @(Get-Process -Name "Redaction Scanner" -ErrorAction SilentlyContinue) }

foreach ($v in $verbs) {
  $cmd = (Get-Item -LiteralPath "$v\command").GetValue("")
  if ($cmd -ne "`"$exe`" `"%1`"") { throw "Feil kommando i ${v}: $cmd" }
}
Write-Host "OK: menyvalget er registrert for $($verbs.Count) typer"

$work = Join-Path $env:TEMP "xlent test mappe"
New-Item -ItemType Directory -Force $work | Out-Null
$one = Join-Path $work "første notat.txt"
Set-Content -LiteralPath $one -Value "Kontaktperson: Kari Nordmann, tlf. 912 34 567." -Encoding utf8

# Slik Utforsker gjør det: kommandoen med stien som ett argument, uten at programmet kjører fra før.
Start-Process -FilePath $exe -ArgumentList "`"$one`""
Wait-For "vinduet startet" { (Test-Path $info) -and (Running).Count -eq 1 -and (Running)[0].MainWindowHandle -ne 0 }

# Ingen krasjrapporter til Microsoft, verken fra programmet eller fra vinduskomponenten.
$wer = "HKCU:\Software\Microsoft\Windows\Windows Error Reporting\ExcludedApplications"
if ((Get-Item $wer).GetValue("Redaction Scanner.exe") -ne 1) { throw "Programmet er ikke unntatt fra feilrapportering" }
Write-Host "OK: unntatt fra feilrapportering"

# En ny oppstart skal levere stien til vinduet som kjører, og avslutte.
$second = Start-Process -FilePath $exe -ArgumentList "`"$work`"" -PassThru
if (-not $second.WaitForExit(30000)) { throw "Den andre prosessen avsluttet ikke" }
if ((Running).Count -ne 1) { throw "Det er mer enn ett vindu" }
Wait-For "siden i vinduet skannet mappen" { $s = Api "/job-status"; $s.kind -eq "scan" -and $s.state -eq "done" }

# Mappevakten: krysset skjuler vinduet, og nye filer skannes mens det er skjult.
$w = Api "/watch-set" @{ enabled = $true; folder = $work; redact = $true }
if (-not $w.tray -or -not $w.autostart_available) { throw "Ikon eller autostart mangler" }
Wait-For "mappevakten er klar" { (Api "/watch-get").ready }
$auto = Api "/autostart-set" @{ on = $true }
if (-not $auto.autostart) { throw "Start med Windows ble ikke slått på" }
# WM_SYSCOMMAND/SC_CLOSE er det krysset sender. (CloseMainWindow sender WM_CLOSE, som Windows Forms
# regner som at Oppgavebehandling lukker programmet, og da skal det avslutte.)
Add-Type -Namespace Win -Name Api -MemberDefinition '[DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);'
[Win.Api]::PostMessage((Running)[0].MainWindowHandle, 0x0112, [IntPtr]0xF060, [IntPtr]::Zero) | Out-Null
Wait-For "krysset skjuler vinduet" { $q = Running; $q.Count -eq 0 -or $q[0].MainWindowHandle -eq 0 }
Start-Sleep -Seconds 3
if ((Running).Count -ne 1) { throw "Krysset avsluttet programmet selv om mappevakten er på" }
Set-Content -LiteralPath (Join-Path $work "nytt.txt") -Value "Kontaktperson: Kari Nordmann, fødselsnummer 14038540069." -Encoding utf8
Wait-For "ny fil skannet og sladdet mens vinduet var skjult" {
  $r = (Api "/watch-get").results; $r.Count -ge 1 -and $r[0].risk -eq "svart" -and $r[0].copy.ok }
$copy = Get-Content -LiteralPath (Join-Path $work "redacted\nytt_sladdet.txt") -Raw
if ($copy -match "14038540069|Nordmann") { throw "Kopien er ikke sladdet" }

# Et nytt høyreklikk henter vinduet frem igjen.
Start-Process -FilePath $exe -ArgumentList "`"$one`""
Wait-For "vinduet kom frem igjen" { $q = Running; $q.Count -eq 1 -and $q[0].MainWindowHandle -ne 0 }

# Menyteksten i Utforsker følger språket i programmet.
if ((Get-Item -LiteralPath $verbs[0]).GetValue("") -ne "Skann med Redaction Scanner") { throw "Feil menytekst på norsk" }
Api "/language-set" @{ language = "en" } | Out-Null
foreach ($v in $verbs) { if ((Get-Item -LiteralPath $v).GetValue("") -ne "Scan with Redaction Scanner") { throw "Menyteksten fulgte ikke språket: $v" } }
Write-Host "OK: menyteksten følger språket"

# Rester etter en versjon med det gamle navnet, slik de ligger hos dem som oppgraderer.
$old = "XLENT scanner light"
$programs = [Environment]::GetFolderPath("Programs")
$desktop = [Environment]::GetFolderPath("DesktopDirectory")
New-Item -ItemType Directory -Force (Join-Path $programs $old) | Out-Null
$leftovers = @((Join-Path $dir "$old.exe"), (Join-Path $programs "$old\$old.lnk"), (Join-Path $desktop "$old.lnk"))
foreach ($f in $leftovers) { Set-Content -LiteralPath $f -Value "x" }
Remove-ItemProperty -Path $run -Name "Redaction Scanner"
Set-ItemProperty -Path $run -Name $old -Value "`"$(Join-Path $dir "$old.exe")`" --minimert"

# Oppgradering mens programmet kjører: installasjonen skal avslutte det selv.
$setup = Get-ChildItem dist\installer\*.exe | Select-Object -First 1
$u = Start-Process -FilePath $setup.FullName -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER" -Wait -PassThru
if ($u.ExitCode -ne 0) { throw "Ny installasjon over programmet som kjører, feilet: $($u.ExitCode)" }
Wait-For "programmet ble avsluttet av installasjonen" { (Running).Count -eq 0 }
foreach ($f in $leftovers + (Join-Path $programs $old)) { if (Test-Path -LiteralPath $f) { throw "Rest etter det gamle navnet: $f" } }
if ((Get-Item $run).GetValue($old)) { throw "Autostart under det gamle navnet ligger igjen" }
if ((Get-Item $run).GetValue("Redaction Scanner") -ne "`"$exe`" --minimert") { throw "Autostart ble ikke med til det nye navnet" }
if (-not (Get-ChildItem $programs -Recurse -Filter "Redaction Scanner.lnk")) { throw "Snarveien i startmenyen mangler" }
if ((Get-Content (Join-Path $data "sprak.json") -Raw | ConvertFrom-Json).language -ne "en") { throw "Språkvalget ble ikke med" }
$entries = @(Get-ChildItem "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall" | Where-Object { $_.GetValue("DisplayName") -match "Redaction Scanner|$old" })
if ($entries.Count -ne 1 -or $entries[0].GetValue("DisplayName") -ne "Redaction Scanner") { throw "Feil antall installasjoner i Windows: $($entries.Count)" }
Write-Host "OK: oppgraderingen ryddet bort det gamle navnet"

# Som ved pålogging: starter skjult, med mappevakten på.
Start-Process -FilePath $exe -ArgumentList "--minimert"
Wait-For "startet skjult med mappevakten på" { (Test-Path $info) -and (Api "/watch-get").ready }
if ((Running)[0].MainWindowHandle -ne 0) { throw "Vinduet er synlig etter skjult start" }

# «Avslutt» skal virke også når vinduet aldri har vært vist.
$q = Start-Process -FilePath $exe -ArgumentList "--avslutt" -Wait -PassThru
if ($q.ExitCode -ne 0) {
  (Running) | Format-List Id, Responding, MainWindowHandle, MainWindowTitle, Threads | Out-String | Write-Host
  # Vis hvor hver tråd står, så en feil her kan forstås uten Windows-maskin.
  (Running) | ForEach-Object { uvx py-spy dump --pid $_.Id | Out-String | Write-Host }
  throw "--avslutt ga kode $($q.ExitCode) etter skjult start"
}
Wait-For "avsluttet etter skjult start" { (Running).Count -eq 0 }

# Avinstallering mens programmet kjører skjult.
Start-Process -FilePath $exe -ArgumentList "--minimert"
Wait-For "startet skjult igjen" { (Test-Path $info) -and (Api "/watch-get").ready }
$x = Start-Process -FilePath (Join-Path $dir "unins000.exe") -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait -PassThru
Write-Host "Avinstallering: kode $($x.ExitCode), prosesser $((Running).Count), exe finnes: $(Test-Path $exe)"
Wait-For "avinstallert" { -not (Test-Path $exe) -and (Running).Count -eq 0 }
foreach ($v in $verbs) { if (Test-Path -LiteralPath $v) { throw "Menyvalget ligger igjen: $v" } }
if ((Get-Item $run).GetValue("Redaction Scanner")) { throw "Start med Windows ligger igjen" }
Write-Host "OK: menyvalg og autostart er fjernet"
if ((Test-Path $wer) -and $null -ne (Get-Item $wer).GetValue("Redaction Scanner.exe")) { throw "Unntaket for feilrapportering ligger igjen" }
