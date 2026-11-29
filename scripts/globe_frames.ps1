# Pictures of the real app window (PrintWindow), n of them ms apart, without clicking or focusing anything.
# For scripts\globe_check.py: the globe in the rail must differ between pictures while the wordmark does not.
#   powershell -File scripts\globe_frames.ps1 <folder> [n] [ms]
# Not part of the shipped app.
param([Parameter(Mandatory = $true)][string]$Folder, [int]$N = 28, [int]$Ms = 110)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type -Namespace LPSSnap -Name W -MemberDefinition @'
public delegate bool EnumProc(IntPtr h, IntPtr l);
[DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
[DllImport("user32.dll")] public static extern int GetWindowThreadProcessId(IntPtr h, out int pid);
[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, System.Text.StringBuilder s, int n);
[DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
[DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
[DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr h, out RECT r);
[DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
[DllImport("user32.dll")] public static extern uint GetDpiForWindow(IntPtr h);
public struct RECT { public int Left, Top, Right, Bottom; }
public static IntPtr Find(int[] pids, string title) {
  IntPtr found = IntPtr.Zero;
  EnumWindows((h, l) => { int p; GetWindowThreadProcessId(h, out p);
    var t = new System.Text.StringBuilder(256); GetWindowText(h, t, 256);
    if (System.Array.IndexOf(pids, p) >= 0 && t.ToString() == title && IsWindowVisible(h)) { found = h; return false; }
    return true; }, IntPtr.Zero);
  return found; }
'@
[void][LPSSnap.W]::SetProcessDPIAware()
$pids = [int[]]@(Get-Process LOC-Power-Search -ErrorAction SilentlyContinue | ForEach-Object Id)
if (-not $pids) { throw 'LOC Power Search is not running' }
$h = [LPSSnap.W]::Find($pids, 'LOC Power Search')
if ($h -eq [IntPtr]::Zero) { throw 'the window is not on screen (hidden in the tray?)' }
New-Item -ItemType Directory -Force $Folder | Out-Null
$r = New-Object LPSSnap.W+RECT
[void][LPSSnap.W]::GetWindowRect($h, [ref]$r)
$w = $r.Right - $r.Left; $hh = $r.Bottom - $r.Top
for ($i = 0; $i -lt $N; $i++) {
  $bmp = New-Object System.Drawing.Bitmap $w, $hh
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $dc = $g.GetHdc()
  [void][LPSSnap.W]::PrintWindow($h, $dc, 2)   # PW_RENDERFULLCONTENT: WebView2 draws on the GPU
  $g.ReleaseHdc($dc); $g.Dispose()
  $bmp.Save((Join-Path $Folder ('f{0:D3}.png' -f $i)), [System.Drawing.Imaging.ImageFormat]::Png)
  $bmp.Dispose()
  Start-Sleep -Milliseconds $Ms
}
$dpi = [LPSSnap.W]::GetDpiForWindow($h)
"saved $N pictures ($w x $hh, $dpi dpi) to $Folder"
