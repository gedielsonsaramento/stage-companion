# Stage Companion - diagnostico do atualizador (nao instala nem altera o Spresenter).
param(
 [string]$ManifestUrl='https://raw.githubusercontent.com/gedielsonsaramento/stage-companion/main/updates/plugin-test.json',
 [string]$OutputDirectory=(Join-Path $env:TEMP 'StageCompanion-Diagnostico'),
 [switch]$Download
)
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol=[Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
$reportPath=Join-Path $OutputDirectory ('plugin-updater-'+(Get-Date -Format 'yyyyMMdd-HHmmss')+'.json')
$report=[ordered]@{timestamp=(Get-Date).ToString('o');computer=$env:COMPUTERNAME;manifest=$ManifestUrl;downloadRequested=[bool]$Download;steps=@();result='UNKNOWN'}
function LogStep([string]$step,[string]$status,[string]$message){
 $report.steps+=@{step=$step;status=$status;message=$message}
 Write-Host "[$status] $step - $message"
}
try {
 $m=Invoke-RestMethod -Uri $ManifestUrl -TimeoutSec 20 -Headers @{'Cache-Control'='no-cache';'User-Agent'='StageCompanion-Diagnostic'}
 if($m.product -ne 'stage-companion' -or $m.channel -ne 'plugin-test'){throw 'Manifesto de produto/canal incorreto'}
 LogStep 'manifesto' 'OK' ("Estado: "+$m.state)
 if($m.state -ne 'available'){throw ('Canal indisponivel: '+$m.state)}
 $url=[string]$m.plugin.asset_url
 $hash=[string]$m.plugin.sha256
 $size=[long]$m.plugin.bytes
 $report.pluginVersion=[string]$m.plugin.version
 if($url -notmatch '^https://github\.com/gedielsonsaramento/stage-companion/releases/download/[^/]+/[^/]+\.zip$'){throw 'URL de release nao permitida'}
 if($hash -notmatch '^[0-9a-fA-F]{64}$' -or $size -le 0){throw 'SHA-256 ou tamanho invalido'}
 LogStep 'pacote' 'OK' ("Versao "+$m.plugin.version+"; bytes "+$size)
 if(-not $Download) {
  $report.result='MANIFEST_OK_DOWNLOAD_NOT_TESTED'
  LogStep 'download' 'PENDENTE' 'Execute com -Download para validar o ZIP, sem instalar'
 } else {
  $dest=Join-Path $OutputDirectory ([IO.Path]::GetFileName(([uri]$url).AbsolutePath))
  $part=$dest+'.part'
  if(Test-Path $part){Remove-Item $part -Force}
  try {
   Invoke-WebRequest -Uri $url -OutFile $part -UseBasicParsing -TimeoutSec 120 -Headers @{'User-Agent'='StageCompanion-Diagnostic'}
   $actual=(Get-Item $part).Length
   if($actual -ne $size){throw ("Tamanho incorreto: "+$actual+" esperado "+$size)}
   $actualHash=(Get-FileHash -Algorithm SHA256 -Path $part).Hash.ToLowerInvariant()
   if($actualHash -ne $hash.ToLowerInvariant()){throw 'Falha na verificacao SHA-256'}
   Add-Type -AssemblyName System.IO.Compression.FileSystem
   $z=[IO.Compression.ZipFile]::OpenRead($part)
   try {if($z.Entries.Count -eq 0){throw 'ZIP vazio'};$count=$z.Entries.Count} finally {$z.Dispose()}
   Move-Item $part $dest -Force
   $report.result='PACKAGE_VERIFIED_INSTALL_NOT_TESTED'
   $report.file=$dest
   LogStep 'download+sha256+zip' 'OK' ("Validado, "+$count+" entradas. NAO instalado")
  } finally {if(Test-Path $part){Remove-Item $part -Force}}
 }
} catch {
 $report.result='FAILED'
 LogStep 'erro' 'FALHOU' $_.Exception.Message
} finally {
 $report | ConvertTo-Json -Depth 8 | Set-Content -Path $reportPath -Encoding UTF8
 Write-Host ("Relatorio: "+$reportPath)
}
if($report.result -eq 'FAILED'){exit 1}
