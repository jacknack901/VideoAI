# VideoAI installer / updater
#   irm https://raw.githubusercontent.com/jacknack901/VideoAI/main/install.ps1 | iex
# Optional, set before running:
#   $env:VIDEOAI_DIR = 'D:\VideoAI'   install location
#   $env:VIDEOAI_NO_AI = '1'          skip the local text AI (saves about 11 GB)
#   $env:VIDEOAI_NO_START = '1'       do not open VideoAI when finished
& {
  $ErrorActionPreference = 'Stop'
  $ProgressPreference = 'SilentlyContinue'
  [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
  $env:PYTHONIOENCODING = 'utf-8'
  try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

  $dst = $env:VIDEOAI_DIR
  if (-not $dst) {
    # already installed somewhere else? follow the desktop shortcut so we update that copy
    try {
      $sh = New-Object -ComObject WScript.Shell
      foreach ($l in Get-ChildItem -LiteralPath ([Environment]::GetFolderPath('Desktop')) -Filter 'VideoAI*.lnk' -ErrorAction SilentlyContinue) {
        $w = $sh.CreateShortcut($l.FullName).WorkingDirectory
        if ($w -and (Test-Path -LiteralPath (Join-Path $w 'hub.py'))) { $dst = $w; break }
      }
    } catch {}
  }
  if (-not $dst) { $dst = Join-Path ([Environment]::GetFolderPath('MyVideos')) 'VideoAI' }
  Write-Host "VideoAI -> $dst"

  if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    throw 'winget not found. Install "App Installer" from the Microsoft Store, then run this command again.'
  }

  function Find-Python {
    foreach ($p in @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe", "$env:ProgramFiles\Python312\python.exe")) {
      if (Test-Path $p) { return $p }
    }
    return $null
  }

  $py = Find-Python
  if (-not $py) {
    Write-Host 'Installing Python 3.12 ...'
    winget install -e --id Python.Python.3.12 --scope user --silent --accept-source-agreements --accept-package-agreements | Out-Host
    $py = Find-Python
    if (-not $py) { throw 'Python 3.12 was not installed. Please run this command again.' }
  }

  $env:PATH = "$env:LOCALAPPDATA\Microsoft\WinGet\Links;$env:PATH"
  if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    Write-Host 'Installing FFmpeg ...'
    winget install -e --id Gyan.FFmpeg --silent --accept-source-agreements --accept-package-agreements | Out-Host
    $env:PATH = [Environment]::GetEnvironmentVariable('PATH', 'User') + ';' + $env:PATH
  }

  $tmp = Join-Path ([IO.Path]::GetTempPath()) ('videoai_' + [Guid]::NewGuid().ToString('N'))
  New-Item -ItemType Directory -Path $tmp | Out-Null
  try {
    Write-Host 'Downloading VideoAI ...'
    $zip = Join-Path $tmp 'videoai.zip'
    Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/jacknack901/VideoAI/archive/refs/heads/main.zip' -OutFile $zip
    Expand-Archive -LiteralPath $zip -DestinationPath $tmp -Force
    $src = Get-ChildItem -LiteralPath $tmp -Directory | Select-Object -First 1
    $setupArgs = @((Join-Path $src.FullName 'setup_all.py'), '--dst', $dst)
    if ($env:VIDEOAI_NO_AI) { $setupArgs += '--no-ai' }
    if ($env:VIDEOAI_NO_START) { $setupArgs += '--no-start' }
    & $py @setupArgs
    if ($LASTEXITCODE -ne 0) { throw 'VideoAI setup did not finish. See the message above, then run this command again.' }
  }
  finally {
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
  }
}
