# Remove provisioning material (it holds every credential this host was built with) and ship the first logs.
$bundle = $BwBundle
Set-Location $BwRoot
try { & (Join-Path $BwBin 'bw-ship-logs.ps1') } catch { Write-Warn "first log shipment failed: $($_.Exception.Message)" }
Get-ChildItem -Path $bundle -Force | Where-Object { $_.Name -ne 'run.ps1' } | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
Set-Content -Path (Join-Path $bundle 'run.ps1') -Value '# provisioning finished' -Encoding ascii
Get-ChildItem $BwRoot -Filter 'BwProvision-*' -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
Write-Log 'bundle removed'
