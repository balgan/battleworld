# Battleworld Windows provisioning: resumable stage runner. Each stage runs once; a stage may ask for a reboot,
# after which the loader calls this script again and it continues with the next stage.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
. (Join-Path $PSScriptRoot 'common\lib.ps1')

$stages = Read-Json (Join-Path $PSScriptRoot 'config\stages.json')
foreach ($stage in $stages) {
    if (Test-StageDone $stage.name) { continue }
    Set-Status "step: $($stage.name)"
    Write-Log "stage $($stage.name): start"
    $Global:BwReboot = $false
    try {
        & (Join-Path $PSScriptRoot $stage.script)
    } catch {
        Write-Log "stage $($stage.name): FAILED: $($_.Exception.Message)"
        Write-Log $_.ScriptStackTrace
        # A failed stage is retried on the next boot, up to three times, then reported.
        $n = Add-StageFailure $stage.name
        if ($n -lt 3) {
            Set-Status "retrying step: $($stage.name) (attempt $($n + 1))"
            Start-Sleep -Seconds 30
            Restart-Computer -Force
            Start-Sleep -Seconds 600
        }
        Set-Status "failed: step $($stage.name): $($_.Exception.Message)"
        exit 1
    }
    Complete-Stage $stage.name
    Write-Log "stage $($stage.name): ok"
    if ($Global:BwReboot) {
        Set-Status "rebooting after step: $($stage.name)"
        Restart-Computer -Force
        Start-Sleep -Seconds 600
        exit 0
    }
}
New-Item -ItemType File -Force -Path (Join-Path $BwRoot 'state\done') | Out-Null
Unregister-ScheduledTask -TaskName 'Battleworld Provisioning' -Confirm:$false -ErrorAction SilentlyContinue
Remove-Item (Join-Path $BwRoot 'loader.ps1') -Force -ErrorAction SilentlyContinue
Set-Status 'ready'
Write-Log "provisioning complete for $($BW.host)"
