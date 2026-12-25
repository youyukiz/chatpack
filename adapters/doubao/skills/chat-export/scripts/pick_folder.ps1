# 在 Windows 本地电脑上弹出「选择文件夹」对话框，把选中的目录路径打印到 stdout。
# 用在「对话导出」技能里：让用户自己选对话包的保存位置。
# 用法：powershell -NoProfile -STA -ExecutionPolicy Bypass -File pick_folder.ps1
#
# 注意：直接用 FolderBrowserDialog.ShowDialog() 时，对话框可能出现在豆包 / WorkBuddy
# 主窗口后面且不抢焦点，用户以为没弹窗。这里创建 TopMost 宿主窗体，并用一次
# AppActivate 把对话框带到前台，确保用户能看到。

Add-Type -AssemblyName System.Windows.Forms | Out-Null
Add-Type -AssemblyName System.Drawing | Out-Null

$owner = New-Object System.Windows.Forms.Form
$owner.Text = '选择对话包的保存位置'
$owner.StartPosition = [System.Windows.Forms.FormStartPosition]::CenterScreen
$owner.Size = New-Object System.Drawing.Size(1, 1)
$owner.ShowInTaskbar = $false
$owner.TopMost = $true
$owner.Opacity = 0
$owner.Show()
$owner.Activate()

$dialog = New-Object System.Windows.Forms.FolderBrowserDialog
$dialog.Description = '选择对话包的保存位置'
$dialog.ShowNewFolderButton = $true

$activate = New-Object System.Windows.Forms.Timer
$activate.Interval = 250
$tries = 0
$activate.Add_Tick({
    $script:tries++
    $ok = $false
    try {
        $ws = New-Object -ComObject WScript.Shell
        $ok = $ws.AppActivate($PID)
    } catch { }
    if ($ok -or $script:tries -ge 12) {
        $this.Stop()
    }
})
$activate.Start()

$exitCode = 1
try {
    if ($dialog.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) {
        Write-Output $dialog.SelectedPath
        $exitCode = 0
    }
} finally {
    $activate.Stop()
    $activate.Dispose()
    $owner.Close()
    $owner.Dispose()
}
exit $exitCode