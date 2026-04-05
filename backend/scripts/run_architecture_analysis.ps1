[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$GitLabUrl,
    [Parameter(Mandatory = $true)][string]$GitLabToken,
    [Parameter(Mandatory = $true)][string]$RepoName,
    [Parameter(Mandatory = $true)][string]$Branch,
    [Parameter(Mandatory = $true)][string]$RepoDir,
    [Parameter(Mandatory = $true)][string]$PromptFile,
    [Parameter(Mandatory = $true)][string]$OutputFile,
    [Parameter(Mandatory = $true)][string]$ClaudeCommand,
    [Parameter(Mandatory = $true)][string]$ClaudeModel,
    [string]$ClaudeExtraArgs = ""
)

$ErrorActionPreference = "Stop"

function Get-CloneUrl {
    param(
        [string]$BaseUrl,
        [string]$Token,
        [string]$Repository
    )

    $normalized = $BaseUrl.TrimEnd("/")
    if ($normalized -notmatch "^https?://") {
        $normalized = "https://$normalized"
    }

    $uri = [System.Uri]$normalized
    $basePath = $uri.AbsolutePath.TrimEnd("/")
    $withAuth = "{0}://oauth2:{1}@{2}{3}" -f $uri.Scheme, $Token, $uri.Authority, $basePath
    return "$withAuth/$Repository.git"
}

function Format-Argument {
    param([string]$Value)

    if ($null -eq $Value) {
        return '""'
    }

    if ($Value -notmatch '[\s"]') {
        return $Value
    }

    return '"' + ($Value -replace '(\\*)"', '$1$1\"') + '"'
}

function Invoke-NativeCommand {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$Arguments,
        [string]$WorkingDirectory,
        [string]$StdInText = ""
    )

    $psi = [System.Diagnostics.ProcessStartInfo]::new()
    $psi.FileName = $FilePath
    $psi.WorkingDirectory = $WorkingDirectory
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.RedirectStandardInput = $true
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.Arguments = (($Arguments | ForEach-Object { Format-Argument $_ }) -join " ")

    $process = [System.Diagnostics.Process]::new()
    $process.StartInfo = $psi

    try {
        $null = $process.Start()
        if ($StdInText) {
            $process.StandardInput.Write($StdInText)
        }
        $process.StandardInput.Close()
        $stdout = $process.StandardOutput.ReadToEnd()
        $stderr = $process.StandardError.ReadToEnd()
        $process.WaitForExit()
        $exitCode = $process.ExitCode
    } finally {
        $process.Dispose()
    }

    return [PSCustomObject]@{
        ExitCode = $exitCode
        StdOut = $stdout
        StdErr = $stderr
    }
}

function Invoke-Git {
    param(
        [string[]]$Arguments,
        [string]$WorkingDirectory
    )

    $result = Invoke-NativeCommand -FilePath "git" -Arguments $Arguments -WorkingDirectory $WorkingDirectory
    if ($result.ExitCode -ne 0) {
        $details = ($result.StdErr, $result.StdOut | Where-Object { $_ }) -join [Environment]::NewLine
        throw "Git command failed: git $($Arguments -join ' ')`n$details"
    }

    return (($result.StdOut, $result.StdErr | Where-Object { $_ }) -join [Environment]::NewLine).Trim()
}

function Read-ClaudeMarkdown {
    param([string]$RawOutput)

    try {
        $payload = $RawOutput | ConvertFrom-Json -ErrorAction Stop
    } catch {
        return $RawOutput.Trim()
    }

    if ($payload.is_error) {
        throw "Claude CLI returned an error: $($payload.result)"
    }
    if ($payload.result) {
        return [string]$payload.result
    }

    throw "Claude CLI JSON output does not contain a result field."
}

$repoDir = [System.IO.Path]::GetFullPath($RepoDir)
$promptFile = [System.IO.Path]::GetFullPath($PromptFile)
$outputFile = [System.IO.Path]::GetFullPath($OutputFile)
$cloneUrl = Get-CloneUrl -BaseUrl $GitLabUrl -Token $GitLabToken -Repository $RepoName

New-Item -ItemType Directory -Force -Path ([System.IO.Path]::GetDirectoryName($repoDir)) | Out-Null

if (Test-Path (Join-Path $repoDir ".git")) {
    Invoke-Git -Arguments @("fetch", "--prune", "origin") -WorkingDirectory $repoDir | Out-Null

    try {
        Invoke-Git -Arguments @("checkout", $Branch) -WorkingDirectory $repoDir | Out-Null
    } catch {
        Invoke-Git -Arguments @("checkout", "-B", $Branch, "origin/$Branch") -WorkingDirectory $repoDir | Out-Null
    }

    Invoke-Git -Arguments @("pull", "--ff-only", "origin", $Branch) -WorkingDirectory $repoDir | Out-Null
} else {
    Invoke-Git -Arguments @("clone", "--branch", $Branch, "--single-branch", $cloneUrl, $repoDir) -WorkingDirectory (Split-Path -Parent $repoDir) | Out-Null
}

New-Item -ItemType Directory -Force -Path ([System.IO.Path]::GetDirectoryName($outputFile)) | Out-Null

$prompt = Get-Content -LiteralPath $promptFile -Raw -Encoding UTF8
$claudeArgs = @(
    "-p",
    "--output-format",
    "json",
    "--model",
    $ClaudeModel,
    "--dangerously-skip-permissions"
)

if ($ClaudeExtraArgs.Trim()) {
    $claudeArgs += ($ClaudeExtraArgs -split "\s+" | Where-Object { $_ })
}

$claudeResult = Invoke-NativeCommand -FilePath $ClaudeCommand -Arguments $claudeArgs -WorkingDirectory $repoDir -StdInText $prompt
if ($claudeResult.ExitCode -ne 0) {
    $details = ($claudeResult.StdErr, $claudeResult.StdOut | Where-Object { $_ }) -join [Environment]::NewLine
    throw "Claude CLI failed: $details"
}

$rawClaudeOutput = ($claudeResult.StdOut, $claudeResult.StdErr | Where-Object { $_ }) -join [Environment]::NewLine
$markdown = Read-ClaudeMarkdown -RawOutput $rawClaudeOutput
[System.IO.File]::WriteAllText($outputFile, $markdown, [System.Text.UTF8Encoding]::new($false))

Write-Output $outputFile
