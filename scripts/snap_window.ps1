# A picture of the real app window (PrintWindow), without clicking or focusing anything.
#   powershell -File scripts\snap_window.ps1 <out.png>
# Not part of the shipped app.
param([Parameter(Mandatory = $true)][string]$Out)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type -Namespace LPSShot -Name W -MemberDefinition @'
public delegate bool EnumProc(IntPtr h, IntPtr l);
[DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
[DllImport("user32.dll")] public static extern int GetWindowThreadProcessId(IntPtr h, out int pid);
[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, System.Text.StringBuilder s, int n);
[DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
[DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
[DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
public struct RECT { public int Left, Top, Right, Bottom; }
public static IntPtr Find(int[] pids, string title) {
  IntPtr found = IntPtr.Zero;
  EnumWindows((h, l) => { int p; GetWindowThreadProcessId(h, out p);
    var t = new System.Text.StringBuilder(256); GetWindowText(h, t, 256);
    if (System.Array.IndexOf(pids, p) >= 0 && t.ToString() == title && IsWindowVisible(h)) { found = h; return false; }
    return true; }, IntPtr.Zero);
  return found; }
'@
[void][LPSShot.W]::SetProcessDPIAware()
$pids = [int[]]@(Get-Process LOC-Power-Search -ErrorAction SilentlyContinue | ForEach-Object Id)
if (-not $pids) { throw 'LOC Power Search is not running' }
$h = [LPSShot.W]::Find($pids, 'LOC Power Search')
if ($h -eq [IntPtr]::Zero) { throw 'the window is not on screen (hidden in the tray?)' }
$r = New-Object LPSShot.W+RECT
[void][LPSShot.W]::GetWindowRect($h, [ref]$r)
$bmp = New-Object System.Drawing.Bitmap ($r.Right - $r.Left), ($r.Bottom - $r.Top)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$dc = $g.GetHdc()
[void][LPSShot.W]::PrintWindow($h, $dc, 2)   # PW_RENDERFULLCONTENT: WebView2 content included
$g.ReleaseHdc($dc); $g.Dispose()
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()
"saved $Out ($($r.Right - $r.Left) x $($r.Bottom - $r.Top))"
