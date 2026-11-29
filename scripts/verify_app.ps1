# Rule 10 checks on the built EXE (DESKTOP-APP-MEMORANDUM): one copy, close to tray, five more opens,
# tray Exit, no port. Run with the app already open from its Desktop\TOOL BOX shortcut. Opens the app
# again from the same shortcut at the end, clean. Not part of the shipped app.
$ErrorActionPreference = 'Stop'
# The reopen at the end must be clean: a shell that just ran the smoke test still carries WebView2's debugging switch.
Remove-Item Env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS -ErrorAction SilentlyContinue
$exeName = 'LOC-Power-Search'
$lnk = Join-Path $env:USERPROFILE 'Desktop\TOOL BOX\LOC Power Search.lnk'
Add-Type -Namespace LPS -Name W -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
public delegate bool EnumProc(IntPtr h, IntPtr l);
[DllImport("user32.dll")] public static extern int GetWindowThreadProcessId(IntPtr h, out int pid);
[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, System.Text.StringBuilder s, int n);
[DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr FindWindow(string cls, string title);
[DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
'@
function AppPids { @(Get-Process $exeName -ErrorAction SilentlyContinue | ForEach-Object Id) }
function AppWindow {
    $pids = AppPids
    $found = [IntPtr]::Zero
    [LPS.W]::EnumWindows({ param($h, $l)
        $p = 0; [void][LPS.W]::GetWindowThreadProcessId($h, [ref]$p)
        $sb = New-Object System.Text.StringBuilder 256; [void][LPS.W]::GetWindowText($h, $sb, 256)
        if ($pids -contains $p -and $sb.ToString() -eq 'LOC Power Search') { $script:found = $h; return $false }
        return $true }, [IntPtr]::Zero) | Out-Null
    return $script:found
}
function Check($name, $ok) { "{0,-58} {1}" -f $name, $(if ($ok) { 'PASS' } else { 'FAIL' }) }

$pids = AppPids
Check "one copy running (one-file parent + child = 2 processes)" ($pids.Count -eq 2)
$listen = @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $pids -contains $_.OwningProcess })
Check "the EXE listens on no port" ($listen.Count -eq 0)
$script:found = [IntPtr]::Zero; $win = AppWindow
Check "the window is on screen" ($win -ne [IntPtr]::Zero -and [LPS.W]::IsWindowVisible($win))

[void][LPS.W]::PostMessage($win, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero)   # WM_CLOSE: the window's X
Start-Sleep -Seconds 2
Check "X hides the window" (-not [LPS.W]::IsWindowVisible($win))
Check "  and the app keeps running in the tray" ((AppPids).Count -eq 2)
# [NullString]::Value: PowerShell would hand FindWindow an empty title for $null, which matches nothing
$tray = [LPS.W]::FindWindow('Ringmast4r.LOCPowerSearch.Tray', [NullString]::Value)
Check "  with its tray window" ($tray -ne [IntPtr]::Zero)

$before = AppPids
1..5 | ForEach-Object { Start-Process $lnk; Start-Sleep -Milliseconds 400 }
# each extra launch unpacks itself, hands over to the running copy and exits: wait for them to go
$t0 = Get-Date
do { Start-Sleep -Milliseconds 500; $now = AppPids } while ($now.Count -gt 2 -and ((Get-Date) - $t0).TotalSeconds -lt 30)
Check "five more opens: still the same one copy" ($now.Count -eq 2 -and -not (Compare-Object $before $now))
Check "  and the same window is back on screen" ([LPS.W]::IsWindowVisible($win))
Check "  one tray window" (([LPS.W]::FindWindow('Ringmast4r.LOCPowerSearch.Tray', [NullString]::Value)) -eq $tray)

$t0 = Get-Date
[void][LPS.W]::PostMessage($tray, 0x0111, [IntPtr]1002, [IntPtr]::Zero)   # WM_COMMAND ID_EXIT: the tray's Exit
while ((AppPids).Count -gt 0 -and ((Get-Date) - $t0).TotalSeconds -lt 10) { Start-Sleep -Milliseconds 200 }
$secs = [math]::Round(((Get-Date) - $t0).TotalSeconds, 1)
Check "tray Exit ends the process ($secs s)" ((AppPids).Count -eq 0)
Check "  and its tray window is gone" (([LPS.W]::FindWindow('Ringmast4r.LOCPowerSearch.Tray', [NullString]::Value)) -eq [IntPtr]::Zero)
Start-Sleep -Seconds 1
$debug = @(Get-NetTCPConnection -State Listen -LocalPort 9338 -ErrorAction SilentlyContinue)
Check "  no debugging port left open" ($debug.Count -eq 0)

Start-Process $lnk
# a cold start unpacks the one-file EXE first (about 7 s on this PC) before the app's own process starts
$t0 = Get-Date
do { Start-Sleep -Milliseconds 500; $script:found = [IntPtr]::Zero; $win = AppWindow } while ($win -eq [IntPtr]::Zero -and ((Get-Date) - $t0).TotalSeconds -lt 30)
Start-Sleep -Seconds 1
Check "opened again from the shortcut: one copy, window on screen" ((AppPids).Count -eq 2 -and [LPS.W]::IsWindowVisible($win))
