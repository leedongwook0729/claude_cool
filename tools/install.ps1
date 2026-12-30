# 쿨메신저 대시보드 설치 (다른 PC용)
# install.bat 을 더블클릭하면 이 스크립트가 실행됩니다. 관리자 권한은 필요 없습니다.
# 하는 일: 쿨메신저 확인 → 파이썬 확인(없으면 설치 여부 묻기) → 프로그램 복사 → 바탕화면 바로가기 → Claude 커넥터·스킬 등록 → 대시보드 열기
param([string]$Target = '', [switch]$Test)   # -Target·-Test 는 시험용 (다른 폴더에 복사, 바로가기·실행 생략)
$ErrorActionPreference = 'Stop'
$Src = Split-Path $PSScriptRoot      # tools 의 윗폴더
$Dst = if ($Target) { $Target } else { Join-Path $env:LOCALAPPDATA 'CoolMessenger\bot' }
$Memo = Join-Path $env:LOCALAPPDATA 'CoolMessenger\Memo'

function Say($msg, $color = 'Gray') { Write-Host $msg -ForegroundColor $color }
function Step($n, $msg) { Write-Host ""; Write-Host "[$n/6] $msg" -ForegroundColor Cyan }

Say "=========================================" White
Say "  쿨메신저 대시보드 설치" White
Say "=========================================" White

# ── 1. 쿨메신저 ──────────────────────────────
Step 1 '쿨메신저 확인'
$udb = @(Get-ChildItem $Memo -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -eq '.udb' })
if ($udb.Count -gt 0) {
    Say ("  쪽지 DB를 찾았습니다: " + (($udb | ForEach-Object Name) -join ', ')) Green
} else {
    Say "  쿨메신저 쪽지 DB를 찾지 못했습니다 ($Memo)." Yellow
    Say "  쿨메신저 PC 프로그램을 설치하고 한 번 로그인한 뒤 다시 실행하면 됩니다." Yellow
    Say "  (계속 설치하고 나중에 대시보드 설정 탭에서 골라도 됩니다)" Yellow
}

# ── 2. 파이썬 (3.10 이상) ─────────────────────
Step 2 '파이썬 확인'
function Find-Python {
    foreach ($c in @(@('py', '-3'), @('python'))) {
        try {
            $exe = & $c[0] $c[1..9] -c "import sys;print(sys.executable if sys.version_info>=(3,10) else '')" 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe -and (Test-Path $exe)) { return $exe.Trim() }
        } catch {}
    }
    foreach ($p in Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending) {
        return $p.FullName
    }
    return $null
}
$py = Find-Python
if (-not $py) {
    Say "  파이썬 3.10 이상이 없습니다." Yellow
    $ans = Read-Host "  지금 Python 3.12 를 설치할까요? (winget 사용, 관리자 권한 불필요) [Y/N]"
    if ($ans -match '^[Yy]') {
        winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
        $env:Path = [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + [Environment]::GetEnvironmentVariable('Path', 'Machine')
        $py = Find-Python
    }
    if (-not $py) {
        Say "  파이썬을 찾지 못했습니다. https://www.python.org/downloads/ 에서 설치한 뒤 install.bat 을 다시 실행해 주세요." Red
        exit 1
    }
}
$pyw = Join-Path (Split-Path $py) 'pythonw.exe'
if (-not (Test-Path $pyw)) { $pyw = $py }
Say "  사용할 파이썬: $py" Green

# ── 3. 프로그램 복사 ─────────────────────────
Step 3 "프로그램 복사 → $Dst"
# 이미 켜져 있는 대시보드는 먼저 끈다 (업데이트할 때)
if (-not $Test) {
    Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
        Where-Object { $_.CommandLine -match 'CoolMessenger\\bot\\(.*\\)?server\.py' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
}
if ((Resolve-Path $Src).Path.TrimEnd('\') -ieq $Dst.TrimEnd('\')) {
    Say "  이미 설치 위치에서 실행 중이라 복사는 건너뜁니다." Gray
} else {
    New-Item -ItemType Directory -Force $Dst | Out-Null
    # 코드만 복사한다. 설정·요약·로그인 정보 같은 이 PC의 데이터는 덮어쓰지 않는다.
    foreach ($f in @('README.md', 'install.bat', '.gitignore')) { Copy-Item (Join-Path $Src $f) $Dst -Force -ErrorAction SilentlyContinue }
    foreach ($dir in @('app', 'skills', 'guide', 'tools')) {
        if (Test-Path (Join-Path $Src $dir)) { Copy-Item (Join-Path $Src $dir) $Dst -Recurse -Force }
    }
    # 같이 받은 구글 연결 파일: 이 PC에 아직 없을 때만 넣는다 (이미 쓰던 것은 그대로)
    $key = Join-Path $Src 'google_client.json'
    if ((Test-Path $key) -and -not (Test-Path (Join-Path $Dst 'google_client.json'))) {
        Copy-Item $key $Dst
        Say "  구글 연결 파일을 넣었습니다. 설정 → 계정 연결 → 구글 태스크에서 [로그인]만 누르면 됩니다." Green
    }
    Say "  복사했습니다." Green
}
# 예전 버전(파일이 한 폴더에 모여 있던 때)의 프로그램 파일을 치운다. 이름이 정해진 프로그램 파일만 지우고 설정·기록은 그대로 둔다.
if (Test-Path (Join-Path $Dst 'app\server.py')) {
    $old = @('agent', 'chat', 'cool_window', 'coolmsg', 'gtasks', 'history', 'localfiles', 'matcher', 'mcp_server', 'newmarks',
             'notices', 'planner', 'server', 'setup_claude', 'special', 'tasksync' | ForEach-Object { "$_.py" }) +
           @('AGENT.md', 'AGENT_PLAN.md', 'INSTALL.md', 'TASKS_SETUP.md', 'install.ps1', 'make_zip.bat', 'start_dashboard.bat',
             'stop_dashboard.bat', 'web\index.html', 'web\agent.html', 'chat-skill', 'code-skill', 'agy_skills\hwpx',
             'agy_skills\humanizer', '__pycache__')
    foreach ($f in $old) { Remove-Item (Join-Path $Dst $f) -Recurse -Force -ErrorAction SilentlyContinue }
    $own = Join-Path $Dst 'agy_skills'          # 직접 넣어 둔 스킬은 새 자리로 옮긴다
    if (Test-Path $own) {
        Get-ChildItem $own | Where-Object { -not (Test-Path (Join-Path $Dst "skills\agy\$($_.Name)")) } |
            ForEach-Object { Move-Item $_.FullName (Join-Path $Dst 'skills\agy') }
    }
    foreach ($d in @('agy_skills', 'web')) {    # 비었을 때만
        $p = Join-Path $Dst $d
        if ((Test-Path $p) -and -not (Get-ChildItem $p -Force)) { Remove-Item $p -Force }
    }
}
Get-ChildItem $Dst -Recurse -File | Unblock-File -ErrorAction SilentlyContinue

# ── 4. 바로가기 ──────────────────────────────
Step 4 '바탕화면 바로가기 만들기'
if ($Test) { Say "  (시험 실행: 바로가기·실행 생략)"; exit 0 }
$sh = New-Object -ComObject WScript.Shell
$desk = [Environment]::GetFolderPath('Desktop')
foreach ($lnkPath in @((Join-Path $desk '쿨메신저 대시보드.lnk'),
                       (Join-Path ([Environment]::GetFolderPath('Programs')) '쿨메신저 대시보드.lnk'))) {
    $s = $sh.CreateShortcut($lnkPath)
    $s.TargetPath = $pyw
    $s.Arguments = '-I "' + (Join-Path $Dst 'app\server.py') + '"'
    $s.WorkingDirectory = $Dst
    $s.Description = '쿨메신저 대시보드 (http://127.0.0.1:8765)'
    $s.IconLocation = "$env:SystemRoot\System32\imageres.dll,15"
    $s.Save()
}
$auto = Join-Path ([Environment]::GetFolderPath('Startup')) '쿨메신저 대시보드.lnk'   # 자동 실행을 켜 둔 경우 새 위치로
if (Test-Path $auto) {
    $s = $sh.CreateShortcut($auto)
    $s.TargetPath = $pyw
    $s.Arguments = '-I "' + (Join-Path $Dst 'app\server.py') + '" --no-browser'
    $s.WorkingDirectory = $Dst
    $s.Save()
}
Say "  바탕화면과 시작 메뉴에 '쿨메신저 대시보드'를 만들었습니다." Green

# ── 5. Claude 커넥터·스킬 ────────────────────
# Claude 데스크톱 앱 설정에 커넥터 한 줄을 더하고(백업 남김), Claude Code 스킬을 설치한다. 실패해도 대시보드 설치는 계속한다.
Step 5 'Claude에 커넥터와 스킬 등록'
$claudeOk = $false
try { & $py -I (Join-Path $Dst 'app\setup_claude.py'); $claudeOk = ($LASTEXITCODE -eq 0) } catch { Say "  $_" Yellow }
if ($claudeOk) { Say "  Claude 앱을 완전히 종료(작업 표시줄 오른쪽 트레이 아이콘 → 종료)했다가 다시 열면 적용됩니다." Green }
else { Say "  일부를 등록하지 못했습니다. 대시보드는 그대로 쓸 수 있습니다 (guide\INSTALL.md 참고)." Yellow }

# ── 6. Claude 확인 후 실행 ───────────────────
Step 6 'Claude 확인'
$claude = (Get-Command claude -ErrorAction SilentlyContinue).Source
if (-not $claude -and (Test-Path "$env:USERPROFILE\.local\bin\claude.exe")) { $claude = "$env:USERPROFILE\.local\bin\claude.exe" }
if (-not $claude) { $claude = Get-ChildItem "$env:APPDATA\Claude\claude-code" -Recurse -Filter claude.exe -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName }
if ($claude) {
    Say "  Claude 프로그램을 찾았습니다. 로그인은 대시보드 설정 탭에서 확인합니다." Green
} else {
    Say "  Claude 프로그램이 없습니다. 요약·답장 초안·캘린더 등록에 필요합니다." Yellow
    Say "  https://claude.ai/download 에서 Claude 데스크톱 앱을 설치하고, 로그인 후 'Code' 탭을 한 번 열어 주세요." Yellow
}

Start-Process -FilePath $pyw -ArgumentList '-I', ('"' + (Join-Path $Dst 'app\server.py') + '"') -WorkingDirectory $Dst
Say ""
Say "설치가 끝났습니다. 브라우저에 대시보드가 열리면 [설정] 탭에서 이름·학교·계정을 입력해 주세요." White
Say "다음부터는 바탕화면의 '쿨메신저 대시보드'를 더블클릭하면 됩니다." White
