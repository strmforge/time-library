# Time Library client: the notification-area icon on Windows (PowerShell; nothing to install).
#   powershell -File icon_win.ps1 -ClientHome <client home> [-Once]
# It reads status.json (written by the client) and asks for things by leaving files
# the client looks for: paused, verify-now, icon-off. -Once prints what it would show.
# The icon is one colour, as the system's own are: white on a dark taskbar, black on a
# light one, grey while paused, orange when something is wrong. A library front with a
# clock in its gable.
param(
    [Parameter(Mandatory = $true)][string]$ClientHome,
    [switch]$Once
)

$ErrorActionPreference = 'Stop'
$StaleAfter = 15 * 60
$Zh = (Get-UICulture).Name -like 'zh*'
$U = { param([string]$escaped) [regex]::Unescape($escaped) }  # Chinese kept as \u escapes: the file stays ASCII for PowerShell 5.1
if ($Zh) {
    $T = @{
        name = & $U '\u5fc6\u51e1\u5c18'; starting = & $U '\u6b63\u5728\u542f\u52a8\u2026'
        ok = & $U '\u5df2\u8fde\u4e0a \u00b7 \u4eca\u5929\u4f20\u4e86 {0} \u53e5'
        paused = & $U '\u91c7\u96c6\u5df2\u6682\u505c(\u67e5\u8bb0\u5fc6\u7167\u5e38)'
        unreachable = & $U '\u8fde\u4e0d\u4e0a\u670d\u52a1\u7aef,\u6062\u590d\u540e\u63a5\u7740\u4f20,\u4e0d\u4f1a\u4e22'
        revoked = & $U '\u8fd9\u53f0\u7535\u8111\u5df2\u88ab\u670d\u52a1\u7aef\u540a\u9500'
        refused = & $U '\u670d\u52a1\u7aef\u62d2\u7edd\u4e86:{0}'
        stale = & $U '\u5ba2\u6237\u7aef\u6ca1\u5728\u8fd0\u884c'
        pending = & $U '\u8fd8\u6709 {0} \u53e5\u5f85\u4f20'
        checking = & $U '\u6b63\u5728\u6838\u5bf9\u6709\u6ca1\u6709\u6f0f\u6536\u2026'
        checkedNone = & $U '{0}\u6838\u5bf9\u8fc7:\u6ca1\u6709\u6f0f\u6536'
        checkedSent = & $U '{0}\u6838\u5bf9\u8fc7:\u8865\u4f20\u4e86 {1} \u53e5'
        checkedHeld = & $U '{0}\u6838\u5bf9\u8fc7:{1} \u53e5\u592a\u591a\u6ca1\u81ea\u52a8\u8865(tl.py verify --repair)'
        open = & $U '\u6253\u5f00\u540e\u53f0'; pause = & $U '\u6682\u505c\u91c7\u96c6'; resume = & $U '\u7ee7\u7eed\u91c7\u96c6'
        verify = & $U '\u7acb\u5373\u6838\u5bf9\u6f0f\u6536'; log = & $U '\u6253\u5f00\u65e5\u5fd7'
        close = & $U '\u5173\u95ed\u56fe\u6807(\u91c7\u96c6\u7167\u5e38,\u4e0b\u6b21\u767b\u5f55\u518d\u51fa\u73b0)'
        now = & $U '\u521a\u521a'; minutes = & $U '{0} \u5206\u949f\u524d'; hours = & $U '{0} \u5c0f\u65f6\u524d'; days = & $U '{0} \u5929\u524d'
    }
} else {
    $T = @{
        name = 'Time Library'; starting = 'Starting...'; ok = 'Connected - {0} turns sent today'
        paused = 'Collecting paused (recall still works)'; unreachable = 'Server unreachable; nothing is lost, it carries on later'
        revoked = 'This computer was revoked on the server'; refused = 'The server refused: {0}'; stale = 'The client is not running'
        pending = '{0} turns still to send'; checking = 'Checking for missed turns...'; checkedNone = 'Checked {0}: nothing missed'
        checkedSent = 'Checked {0}: sent {1} missed turns'; checkedHeld = 'Checked {0}: {1} turns held back (tl.py verify --repair)'
        open = 'Open the admin page'; pause = 'Pause collecting'; resume = 'Resume collecting'; verify = 'Check for missed turns now'
        log = 'Open the log'; close = 'Close the icon (collecting goes on; back at next login)'
        now = 'just now'; minutes = '{0} min ago'; hours = '{0} h ago'; days = '{0} d ago'
    }
}

function Number-Text($n) { if ($null -eq $n) { $n = 0 }; return ([double]$n).ToString('N0') }

function Ago([double]$seconds) {
    if ($seconds -lt 90) { return $T.now }
    if ($seconds -lt 3600) { return $T.minutes -f [math]::Round($seconds / 60) }
    if ($seconds -lt 86400) { return $T.hours -f [math]::Round($seconds / 3600) }
    return $T.days -f [math]::Round($seconds / 86400)
}

function Now-Seconds { return [double]([DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()) / 1000 }

function Read-Status {
    $path = Join-Path $ClientHome 'status.json'
    try {
        $text = [System.IO.File]::ReadAllText($path, [System.Text.Encoding]::UTF8)
        return ($text | ConvertFrom-Json)
    } catch {
        return $null
    }
}

# What the menu shows, from the files alone.
function Look {
    $s = Read-Status
    $now = Now-Seconds
    $paused = Test-Path (Join-Path $ClientHome 'paused')
    $asked = Test-Path (Join-Path $ClientHome 'verify-now')
    $state = 'starting'
    if ($s -and $s.state) { $state = [string]$s.state }
    if (-not $s -or -not $s.at -or ($now - [double]$s.at) -gt $StaleAfter) { $state = 'stale' }
    elseif ($paused) { $state = 'paused' }
    $lines = New-Object System.Collections.ArrayList
    if ($state -eq 'ok') { [void]$lines.Add(($T.ok -f (Number-Text $s.sent_today))) }
    elseif ($state -eq 'refused') { [void]$lines.Add(($T.refused -f [string]$s.problem)) }
    elseif ($T.ContainsKey($state)) { [void]$lines.Add($T[$state]) }
    else { [void]$lines.Add($T.starting) }
    if ($state -eq 'ok' -and $s.pending) { [void]$lines.Add(($T.pending -f (Number-Text $s.pending))) }
    if ($asked -and $state -eq 'ok') { [void]$lines.Add($T.checking) }
    elseif ($s -and $s.verify -and $s.verify.at) {
        $when = Ago ($now - [double]$s.verify.at)
        if ($s.verify.held_back) { [void]$lines.Add(($T.checkedHeld -f $when, (Number-Text $s.verify.held_back))) }
        elseif ($s.verify.repaired) { [void]$lines.Add(($T.checkedSent -f $when, (Number-Text $s.verify.repaired))) }
        else { [void]$lines.Add(($T.checkedNone -f $when)) }
    }
    $tint = 'orange'
    if ($state -eq 'ok' -or $state -eq 'starting') { $tint = '' } elseif ($state -eq 'paused') { $tint = 'grey' }
    $server = ''; $log = Join-Path $ClientHome 'client.log'; $device = ''
    if ($s) {
        if ($s.server) { $server = [string]$s.server }
        if ($s.log) { $log = [string]$s.log }
        if ($s.device) { $device = [string]$s.device }
    }
    return [pscustomobject]@{
        state = $state; lines = @($lines); paused = $paused; can_verify = ($state -eq 'ok' -and -not $asked)
        tint = $tint; server = $server; log = $log; device = $device
    }
}

if ($Once) {
    Look | ConvertTo-Json -Compress
    exit 0
}

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$mutex = New-Object System.Threading.Mutex($false, 'Local\TimeLibraryClientIcon')
if (-not $mutex.WaitOne(0)) { exit 0 }  # one icon per signed-in user
[System.IO.File]::WriteAllText((Join-Path $ClientHome 'icon.pid'), "$PID`n")

function Light-Taskbar {
    try {
        $key = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize' -Name SystemUsesLightTheme -ErrorAction Stop
        return [bool]$key.SystemUsesLightTheme
    } catch {
        return $false
    }
}

# The library front with a clock in its gable, drawn on an 18-unit square (y down).
function Icon-With([string]$tint) {
    $size = [System.Windows.Forms.SystemInformation]::SmallIconSize
    $k = $size.Width / 18.0
    $colour = if ($tint -eq 'orange') { [System.Drawing.Color]::FromArgb(255, 247, 140, 30) }
              elseif ($tint -eq 'grey') { [System.Drawing.Color]::FromArgb(255, 140, 140, 140) }
              elseif (Light-Taskbar) { [System.Drawing.Color]::FromArgb(255, 20, 20, 20) }
              else { [System.Drawing.Color]::White }
    $bitmap = New-Object System.Drawing.Bitmap($size.Width, $size.Height)
    $g = [System.Drawing.Graphics]::FromImage($bitmap)
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.ScaleTransform($k, $k)
    $brush = New-Object System.Drawing.SolidBrush($colour)
    $roof = [System.Drawing.PointF[]]@((New-Object System.Drawing.PointF(1.2, 6.4)), (New-Object System.Drawing.PointF(16.8, 6.4)), (New-Object System.Drawing.PointF(9, 1)))
    $g.FillPolygon($brush, $roof)
    $g.FillRectangle($brush, 2.2, 6.8, 13.6, 1.0)
    foreach ($x in 3.1, 6.5, 9.8, 13.2) { $g.FillRectangle($brush, $x, 7.8, 1.7, 5.9) }
    $g.FillRectangle($brush, 2, 13.9, 14, 1.2)
    $g.FillRectangle($brush, 1, 15.7, 16, 1.3)
    # The clock: a round hole in the gable, with its hands left standing.
    $g.CompositingMode = [System.Drawing.Drawing2D.CompositingMode]::SourceCopy
    $clear = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::Transparent)
    $g.FillEllipse($clear, 7.15, 2.35, 3.7, 3.7)
    $g.CompositingMode = [System.Drawing.Drawing2D.CompositingMode]::SourceOver
    $g.FillRectangle($brush, 8.7, 2.75, 0.6, 1.5)
    $g.FillRectangle($brush, 8.7, 3.95, 1.3, 0.55)
    $g.Dispose()
    return [System.Drawing.Icon]::FromHandle($bitmap.GetHicon())
}

$script:current = Look
$script:shownTint = $null

$notify = New-Object System.Windows.Forms.NotifyIcon
$menu = New-Object System.Windows.Forms.ContextMenuStrip
$header = $menu.Items.Add($T.name); $header.Enabled = $false
$lineItems = @($menu.Items.Add(''), $menu.Items.Add(''), $menu.Items.Add(''))
foreach ($line in $lineItems) { $line.Enabled = $false }
[void]$menu.Items.Add('-')
$openItem = $menu.Items.Add($T.open)
$pauseItem = $menu.Items.Add($T.pause)
$verifyItem = $menu.Items.Add($T.verify)
$logItem = $menu.Items.Add($T.log)
[void]$menu.Items.Add('-')
$closeItem = $menu.Items.Add($T.close)

function Refresh-Icon {
    try {
        $script:current = Look
        $c = $script:current
        $header.Text = if ($c.device) { "$($T.name) - $($c.device)" } else { $T.name }
        for ($i = 0; $i -lt $lineItems.Count; $i++) {
            $text = if ($i -lt $c.lines.Count) { [string]$c.lines[$i] } else { '' }
            $lineItems[$i].Text = $text
            $lineItems[$i].Visible = [bool]$text
        }
        $pauseItem.Text = if ($c.paused) { $T.resume } else { $T.pause }
        $verifyItem.Enabled = [bool]$c.can_verify
        $openItem.Enabled = [bool]$c.server
        $tip = "$($T.name) - $($c.lines[0])"
        if ($tip.Length -gt 63) { $tip = $tip.Substring(0, 63) }
        $notify.Text = $tip
        $look = "$($c.tint)|$(Light-Taskbar)"  # drawn again when the state or the taskbar's colour changes
        if ($script:shownTint -ne $look) {
            $notify.Icon = Icon-With $c.tint
            $script:shownTint = $look
        }
    } catch {
        [Console]::Error.WriteLine("icon refresh: $_")
    }
}

$openItem.add_Click({ if ($script:current.server) { Start-Process ($script:current.server + '/') } })
$pauseItem.add_Click({
    $flag = Join-Path $ClientHome 'paused'
    if (Test-Path $flag) { Remove-Item $flag -Force } else { [System.IO.File]::WriteAllText($flag, (Get-Date -Format o) + "`n") }
    Refresh-Icon
})
$verifyItem.add_Click({ [System.IO.File]::WriteAllText((Join-Path $ClientHome 'verify-now'), ''); Refresh-Icon })
$logItem.add_Click({ if (Test-Path $script:current.log) { Start-Process notepad.exe -ArgumentList ('"' + $script:current.log + '"') } })
$closeItem.add_Click({
    [System.IO.File]::WriteAllText((Join-Path $ClientHome 'icon-off'), '')
    Remove-Item (Join-Path $ClientHome 'icon.pid') -Force -ErrorAction SilentlyContinue
    $notify.Visible = $false
    [System.Windows.Forms.Application]::Exit()
})
$menu.add_Opening({ Refresh-Icon })
$notify.ContextMenuStrip = $menu
$notify.add_MouseClick({ param($sender, $e) if ($e.Button -eq [System.Windows.Forms.MouseButtons]::Left) { Refresh-Icon } })

Refresh-Icon
$notify.Visible = $true
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 5000
$timer.add_Tick({ Refresh-Icon })
$timer.Start()
try {
    [System.Windows.Forms.Application]::Run()
} finally {
    $notify.Visible = $false
    $notify.Dispose()
    $mutex.ReleaseMutex()
}
