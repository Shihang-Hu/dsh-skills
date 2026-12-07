<#
.SYNOPSIS
  侧边栏常驻 SSH 会话：主通道，断线自动重连（失败退避）；可选等健康窗口 / GUI 认证。

.DESCRIPTION
  在 DSH 侧边栏终端里运行本脚本，保持一条长连 `ssh -t`：远端依次尝试
  tmux → screen → 普通登录 shell（有 tmux/screen 时本地断线不丢远端工作），
  本地连接断开后自动重连，直到用户 Ctrl+C 或关闭终端。

  这是该主机**所有远端命令的主通道**（SKILL.md §2）：任何命令都发进这个会话，
  不要为单条命令另开 `ssh_run.py run` / `scp` 等新连接（例外见 SKILL.md §4）。
  连续连接失败时按指数退避（默认 10s 起，上限 120s，避免反复重试打爆服务器）。

  两种认证分支：
    1) Track A 密钥主机（SKILL.md §2）：默认用法；
    2) Track B 密码 + 二次验证主机（SKILL.md §3）：加 -Askpass，认证走 GUI 弹窗。

  -WaitHealthy 用于“新连接会被服务器间歇阻塞”的主机（如 Linux_new 的 sshd
  会话建立故障）：每次连接前先用 ssh_run.py check 等到健康窗口。
  它依赖密钥探测，不能与 -Askpass 同用。

  调用方式：DSH 侧边栏终端是 Windows PowerShell 5.1（默认执行策略 Restricted），
  直接 `& 脚本.ps1` 会被拒绝；请用 pwsh 7 调用：
    pwsh -NoProfile -ExecutionPolicy Bypass -File <本脚本>.ps1 -HostName <别名>

.PARAMETER HostName
  ~/.ssh/config 中的别名或主机名；不能以 "-" 开头。

.PARAMETER Session
  远端 tmux/screen 会话名，默认 dsh。

.PARAMETER Askpass
  GUI 认证（密码/二次验证主机）。脚本会设置 SSH_ASKPASS/SSH_ASKPASS_REQUIRE，
  认证后终端仍归 agent 控制。只使用本技能 askpass_setup.py 编译的助手。

.PARAMETER WaitHealthy
  连接前循环 `ssh_run.py check`，直到主机可建立新会话。仅用于已知会间歇阻塞
  新连接的主机；普通主机不要开，会多一次 check 连接。不能与 -Askpass 同用。

.PARAMETER CheckTimeout
  -WaitHealthy 时 check 的连接超时秒数（check 本地总超时 = 该值 + 20 s），默认 8。

.PARAMETER RetrySeconds
  断开/失败后的基础重试间隔秒数；连续失败时按 2 倍指数退避（上限 120 s），
  成功连接或正常退出后重置。默认 10。

.PARAMETER DryRun
  只打印将执行的 ssh 命令，不连接。

.EXAMPLE
  pwsh -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\.dsh\skills\ssh-remote-ops\scripts\keepalive_ssh.ps1" -HostName Linux_new -WaitHealthy

.EXAMPLE
  pwsh -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\.dsh\skills\ssh-remote-ops\scripts\keepalive_ssh.ps1" -HostName Linux_ustc -Askpass
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidatePattern('^[^-]\S*$')]
    [string]$HostName,

    [ValidatePattern('^[A-Za-z0-9_.-]+$')]
    [string]$Session = 'dsh',

    [switch]$Askpass,
    [switch]$WaitHealthy,
    [switch]$DryRun,

    [ValidateRange(1, 300)]
    [int]$CheckTimeout = 8,

    [ValidateRange(1, 3600)]
    [int]$RetrySeconds = 10
)

$ErrorActionPreference = 'Continue'
$sshRun = Join-Path $PSScriptRoot 'ssh_run.py'
$askpassExe = Join-Path (Join-Path $env:LOCALAPPDATA 'dsh\ssh-askpass') 'askpass.exe'

function Write-Status {
    param([string]$Text, [string]$Color = 'Gray')
    Write-Host ('[dsh {0}] {1}' -f (Get-Date -Format 'HH:mm:ss'), $Text) -ForegroundColor $Color
}

# -WaitHealthy 用 check（BatchMode 密钥探测）判断窗口，密码主机永远判定失败。
if ($Askpass -and $WaitHealthy) {
    Write-Status '-Askpass 与 -WaitHealthy 不能同用：健康探测走密钥认证；去掉 -WaitHealthy 后重试' 'Red'
    exit 2
}

# 远端启动命令：tmux → screen → 普通登录 shell。
# 用 sh -lc 再 exec，避免登录 shell 的 .bashrc/.bash_profile 干扰启动；
# 只有“命令不存在/启动失败”才回退下一层，正常退出（detach/退出）交给 keepalive 重连。
$remoteCommand = "sh -lc 'if command -v tmux >/dev/null 2>&1; then tmux new -A -s $Session 2>/dev/null || exec bash -l; elif command -v screen >/dev/null 2>&1; then screen -xRR $Session 2>/dev/null || exec bash -l; else exec bash -l; fi'"

$sshOptions = @(
    '-o', 'StrictHostKeyChecking=accept-new',
    '-o', 'ConnectTimeout=10',
    '-o', 'ServerAliveInterval=15',
    '-o', 'ServerAliveCountMax=4'
)
if (-not $Askpass) {
    $sshOptions = @('-o', 'BatchMode=yes') + $sshOptions
}
$sshArguments = @($sshOptions) + @('-t', $HostName, $remoteCommand)

if ($DryRun) {
    # 只做参数/命令检查，不连接、不要求凭证；供测试与人工核对。
    Write-Status 'DryRun（不连接）'
    Write-Output ('ssh ' + ($sshArguments -join ' '))
    exit 0
}

if (-not (Get-Command ssh -ErrorAction SilentlyContinue)) {
    Write-Status '未找到 ssh 客户端（OpenSSH）' 'Red'
    exit 2
}
if ($WaitHealthy -and -not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Status '未找到 python：-WaitHealthy 需要 ssh_run.py check' 'Red'
    exit 2
}
if ($Askpass) {
    if (-not (Test-Path -LiteralPath $askpassExe)) {
        Write-Status ('缺少 askpass.exe：先运行 ' + (Join-Path $PSScriptRoot 'askpass_setup.py')) 'Red'
        exit 2
    }
    $env:SSH_ASKPASS = $askpassExe
    $env:SSH_ASKPASS_REQUIRE = 'force'
}

$attempt = 0
$failures = 0
$delayCap = [Math]::Max(120, $RetrySeconds)
while ($true) {
    $attempt += 1

    if ($WaitHealthy) {
        Write-Status '等待健康窗口（ssh_run.py check）...' 'Cyan'
        while ($true) {
            python $sshRun check $HostName --connect-timeout $CheckTimeout | Out-Null
            if ($LASTEXITCODE -eq 0) { break }
            Write-Status ('新连接仍不可用（check exit=' + $LASTEXITCODE + '），' + $RetrySeconds + 's 后重试') 'Yellow'
            Start-Sleep -Seconds $RetrySeconds
        }
        Write-Status '健康窗口：开始连接' 'Green'
    }

    Write-Status ('连接 ' + $HostName + '（第 ' + $attempt + ' 次）...') 'Green'
    & ssh @sshArguments
    $exitCode = $LASTEXITCODE

    if ($exitCode -eq 0) {
        # 正常退出（用户 exit、tmux detach 等）不算失败，下轮恢复基础间隔。
        $failures = 0
    } else {
        $failures += 1
    }
    if ($exitCode -eq 255) {
        Write-Status 'ssh 自身失败（连接/认证/主机密钥）：见 SKILL.md §8；known_hosts 不一致时停手报告' 'Red'
    }

    $delay = $RetrySeconds
    if ($failures -ge 2) {
        $delay = [Math]::Min([int]($RetrySeconds * [Math]::Pow(2, $failures - 2)), $delayCap)
        if ($delay -lt $RetrySeconds) { $delay = $RetrySeconds }
        Write-Status ('连续失败 ' + $failures + ' 次：' + $delay + 's 后重连（持续失败见 SKILL.md §8；Ctrl+C 停止本脚本）') 'Red'
    }
    Write-Status ('连接结束 exit=' + $exitCode + '，' + $delay + 's 后重连；关闭该终端停止') 'Red'
    Start-Sleep -Seconds $delay
}
