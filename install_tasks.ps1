# Adds the one schedule for the whole team, Inbox included, and removes the inbox digest's old one.
# Use -Remove to take it away, or -Morning 07:30 -Evening 21:00 to change the times.
param([string]$Morning = '08:00', [string]$Evening = '22:00', [switch]$Remove)
$ErrorActionPreference = 'Stop'

$names = 'Work manager morning', 'Work manager evening', 'Inbox reply check'
$old = 'Email digest', 'Email digest replies'
function Remove-Jobs($list) {
    foreach ($n in $list) {
        if (Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $n -Confirm:$false
            "Removed: $n"
        }
    }
}
if ($Remove) { Remove-Jobs $names; return }

$scripts = Join-Path $PSScriptRoot '.venv\Scripts'
$python = Join-Path $scripts 'pythonw.exe'   # no console window
if (-not (Test-Path $python)) { throw "Missing $python" }
& (Join-Path $scripts 'python.exe') -c "import keyring,sys; sys.exit(not keyring.get_password('work-manager','app-password'))"
if ($LASTEXITCODE) { throw 'Set up the work manager first: .\.venv\Scripts\python.exe agent.py setup. Nothing was changed.' }

$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$common = @{ StartWhenAvailable = $true; AllowStartIfOnBatteries = $true; DontStopIfGoingOnBatteries = $true; MultipleInstances = 'IgnoreNew' }
$daily = New-ScheduledTaskSettingsSet @common -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Hours 3) -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 15)
# Never wakes the PC. Long enough to read a reply when one has come in (it asks you first with a pop-up).
$light = New-ScheduledTaskSettingsSet @common -ExecutionTimeLimit (New-TimeSpan -Hours 2)

$half = New-TimeSpan -Minutes 30
$jobs = @(
    @($names[0], 'morning', (New-ScheduledTaskTrigger -Daily -At $Morning), $daily),
    @($names[1], 'evening', (New-ScheduledTaskTrigger -Daily -At $Evening), $daily),
    @($names[2], 'check', (New-ScheduledTaskTrigger -Once -At ([datetime]$Morning).AddMinutes(15) -RepetitionInterval $half), $light)
)
foreach ($j in $jobs) {
    $action = New-ScheduledTaskAction -Execute $python -Argument "agent.py $($j[1])" -WorkingDirectory $PSScriptRoot
    Register-ScheduledTask -TaskName $j[0] -Action $action -Trigger $j[2] -Principal $principal -Settings $j[3] -Force | Out-Null
}
Remove-Jobs $old
"Installed: the whole team daily at $Morning, the night run at $Evening, and a check for your replies (and the inbox's) every 30 minutes."
