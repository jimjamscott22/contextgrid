<#
.SYNOPSIS
    Summarize local GitHub clones using ContextGrid's GitHub preview endpoint.

.DESCRIPTION
    For each git repository directly under -Path (or -Path itself, if it is a
    repository), reads the "origin" remote, calls
    GET /api/github/preview?url=<remote> on a running ContextGrid API, and
    emits one object per repository with the suggested name, language, stack
    and package manager.

    Output is objects, not text, so it can be piped into Format-Table,
    Export-Csv, Where-Object, and so on.

    GitHub allows about 60 unauthenticated requests per hour per IP and a
    preview uses up to 6, so without GITHUB_TOKEN set in ContextGrid's .env
    only about 10 repositories can be previewed per hour. The script stops
    calling the API after a rate-limit (429) or auth (401) response and marks
    the remaining repositories as Skipped.

    Works in Windows PowerShell 5.1 and PowerShell 7+. Requires git on PATH.

.PARAMETER Path
    A folder containing git clones (one level deep), or a single repository.
    Defaults to the current directory.

.PARAMETER ApiBase
    Base URL of the ContextGrid API. Defaults to $env:CONTEXTGRID_API_URL,
    or http://localhost:8003 if that is unset. Check API_PORT in your .env.

.PARAMETER ApiToken
    ContextGrid API token (the API_TOKEN from .env), if the API requires one.
    Defaults to $env:API_TOKEN. This is not the GitHub token.

.EXAMPLE
    .\scripts\Get-RepoPreview.ps1 -Path ~\code | Format-Table Folder, Status, Stack, PackageManager

.EXAMPLE
    .\scripts\Get-RepoPreview.ps1 ~\code | Where-Object Status -eq 'OK' | Export-Csv repos.csv -NoTypeInformation

.EXAMPLE
    .\scripts\Get-RepoPreview.ps1 ~\code -Verbose | Group-Object PackageManager | Sort-Object Count -Descending
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string]$Path = '.',

    [string]$ApiBase,

    [string]$ApiToken = $env:API_TOKEN
)

if (-not $ApiBase) {
    if ($env:CONTEXTGRID_API_URL) { $ApiBase = $env:CONTEXTGRID_API_URL } else { $ApiBase = 'http://localhost:8003' }
}
$ApiBase = $ApiBase.TrimEnd('/')

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw 'git was not found on PATH.'
}

$root = Resolve-Path -LiteralPath $Path -ErrorAction Stop
$rootPath = $root.ProviderPath

# A single repository, or every repository one level below the folder.
if (Test-Path -LiteralPath (Join-Path $rootPath '.git')) {
    $repoDirs = @(Get-Item -LiteralPath $rootPath)
} else {
    $repoDirs = @(
        Get-ChildItem -LiteralPath $rootPath -Directory |
            Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName '.git') } |
            Sort-Object Name
    )
}

if ($repoDirs.Count -eq 0) {
    Write-Warning "No git repositories found in $rootPath"
    return
}
Write-Verbose ("Found {0} repositories under {1}; API: {2}" -f $repoDirs.Count, $rootPath, $ApiBase)

$headers = @{ Accept = 'application/json' }
if ($ApiToken) { $headers['Authorization'] = "Bearer $ApiToken" }

# GitHub forms the API's URL parser accepts (https or scp-style SSH).
$githubRemote = '^(https?://github\.com/|git@github\.com:)'

$stopReason = $null

function New-Result {
    param([string]$Folder, [string]$Status, [string]$Remote, [string]$Detail, $Preview)
    [pscustomobject]@{
        Folder         = $Folder
        Status         = $Status
        Name           = if ($Preview) { $Preview.name } else { $null }
        Language       = if ($Preview) { $Preview.primary_language } else { $null }
        Stack          = if ($Preview) { $Preview.stack } else { $null }
        StackSource    = if ($Preview) { $Preview.stack_source } else { $null }
        PackageManager = if ($Preview) { $Preview.package_manager } else { $null }
        RepoUrl        = if ($Preview -and $Preview.repo_url) { $Preview.repo_url } else { $Remote }
        Detail         = $Detail
    }
}

$i = 0
foreach ($dir in $repoDirs) {
    $i++
    Write-Progress -Activity 'Previewing repositories' -Status $dir.Name -PercentComplete ($i * 100 / $repoDirs.Count)

    $remote = (& git -C $dir.FullName remote get-url origin 2>$null | Select-Object -First 1)
    if ($LASTEXITCODE -ne 0 -or -not $remote) {
        New-Result -Folder $dir.Name -Status 'Skipped' -Detail 'No origin remote'
        continue
    }
    $remote = $remote.Trim()

    if ($remote -notmatch $githubRemote) {
        New-Result -Folder $dir.Name -Status 'Skipped' -Remote $remote -Detail 'Origin is not a GitHub https or git@ URL'
        continue
    }

    if ($stopReason) {
        New-Result -Folder $dir.Name -Status 'Skipped' -Remote $remote -Detail $stopReason
        continue
    }

    $uri = '{0}/api/github/preview?url={1}' -f $ApiBase, [uri]::EscapeDataString($remote)
    Write-Verbose "GET $uri"

    try {
        $preview = Invoke-RestMethod -Uri $uri -Method Get -Headers $headers -TimeoutSec 60 -ErrorAction Stop
        New-Result -Folder $dir.Name -Status 'OK' -Remote $remote -Preview $preview
    }
    catch {
        # Keep the HTTP error: inside the nested catch below, $_ is the JSON error.
        $err = $_
        $statusCode = $null
        if ($err.Exception.Response) { $statusCode = [int]$err.Exception.Response.StatusCode }

        # FastAPI errors look like {"detail": "..."}; fall back to the raw text.
        $detail = $err.Exception.Message
        if ($err.ErrorDetails -and $err.ErrorDetails.Message) {
            $detail = $err.ErrorDetails.Message
            try {
                $body = $err.ErrorDetails.Message | ConvertFrom-Json -ErrorAction Stop
                if ($body.detail) { $detail = [string]$body.detail }
            } catch { }
        }
        if ($statusCode) { $detail = "HTTP ${statusCode}: $detail" }

        New-Result -Folder $dir.Name -Status 'Error' -Remote $remote -Detail $detail

        if ($statusCode -eq 429) {
            $stopReason = 'Not attempted: GitHub rate limit reached earlier in this run'
            Write-Warning 'GitHub rate limit reached; skipping the remaining repositories. Set GITHUB_TOKEN in ContextGrid''s .env for a higher limit.'
        }
        elseif ($statusCode -eq 401) {
            $stopReason = 'Not attempted: ContextGrid API rejected the API token'
            Write-Warning 'ContextGrid returned 401. Pass -ApiToken or set $env:API_TOKEN to the API_TOKEN from .env.'
        }
        elseif (-not $statusCode) {
            $stopReason = "Not attempted: could not reach $ApiBase"
            Write-Warning "Could not reach the ContextGrid API at $ApiBase. Is the server running? (bash start.sh / start.bat)"
        }
    }
}
Write-Progress -Activity 'Previewing repositories' -Completed
