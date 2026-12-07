# Deploy the committed app to Heroku, plus the generated sample audio that .gitignore keeps out of GitHub.
# Run from anywhere:   powershell -ExecutionPolicy Bypass -File tools\deploy_heroku.ps1
# Commit your code first: this deploys the last commit (not uncommitted code), plus every sample .wav on disk.
# Nothing in your branch changes; it builds a one-off commit on top of HEAD and pushes only that to the "heroku" remote.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$idx = Join-Path $env:TEMP "imago-heroku-index"
if (Test-Path $idx) { Remove-Item $idx }
$env:GIT_INDEX_FILE = $idx
try {
    git read-tree HEAD
    $wavs = git ls-files --others --ignored --exclude-standard -- data | Where-Object { $_ -match '/samples/.*\.wav$' }
    if ($wavs) {
        $list = Join-Path $env:TEMP "imago-heroku-wavs.txt"
        [IO.File]::WriteAllLines($list, [string[]]$wavs)     # UTF-8 without BOM; piping into git loses paths in Windows PowerShell
        git add -f --pathspec-from-file="$list"
        if ($LASTEXITCODE -ne 0) { throw "git add of the sample files failed" }
        Remove-Item $list
    }
    $tree = git write-tree
    $added = @(git ls-files -- data | Where-Object { $_ -match '/samples/.*\.wav$' }).Count
    if ($added -lt @($wavs).Count) { throw "only $added of $(@($wavs).Count) sample files made it into the deploy" }
    $head = git rev-parse --short HEAD
    $commit = git commit-tree $tree -p HEAD -m "Heroku deploy of $head with $(@($wavs).Count) sample files"
} finally {
    Remove-Item Env:GIT_INDEX_FILE
    if (Test-Path $idx) { Remove-Item $idx }
}
Write-Host "Deploying $head plus $(@($wavs).Count) sample files to Heroku..."
git push heroku "${commit}:refs/heads/main" --force
if ($LASTEXITCODE -ne 0) { throw "git push to heroku failed" }
