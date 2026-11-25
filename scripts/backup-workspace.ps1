<#
.SYNOPSIS
  Reproducible, verified backup of the Voicebox workspace and its unique user data.

.DESCRIPTION
  Creates one timestamped ZIP outside the repository containing:

    source/        every tracked + untracked (non-ignored) working-tree file,
                   including uncommitted changes
    git/           a full `git bundle --all` (all branches, tags, unpushed work),
                   status, stash list, and a binary working-tree patch
    repo-local/    ignored-but-unique repository data (reference recordings in
                   `test data/`, benchmark records, local DB snapshots, and any
                   ignored path the classifier does not recognise)
    userdata/      Voicebox user data from AppData: profiles + reference samples,
                   generations/history audio, captures, Podcast job snapshots,
                   flagged outputs, and consistent SQLite snapshots
    MANIFEST.json  git state, included areas, exclusions + recovery sources,
                   redactions, warnings
    CHECKSUMS.sha256  one SHA-256 per archived file
    RESTORE.md     restore procedure

  SQLite databases are snapshotted with the SQLite online-backup API (safe while
  the backend is running), integrity-checked, and secret-like columns
  (api_key/token/secret/password) are nulled with secure_delete + VACUUM. Files
  that look like secrets (.env, *.pem, *.key, ...) are never archived; .env key
  NAMES are recorded without values.

  Reproducible bulk is excluded and documented in the manifest: downloaded
  models, Python/ROCm venvs, node_modules, build output, caches, temp trees,
  downloaded GPU runtime backends, and derived Podcast export mixes (unless
  -IncludeExports).

  The archive is written as *.partial, then re-opened and every entry is
  re-hashed and compared. DB snapshots are re-extracted and integrity-checked,
  and the git bundle is verified. Only a fully verified archive gets its final
  name; otherwise it is kept as *.INCOMPLETE.zip and the script exits 1.

.PARAMETER Destination
  Folder that receives the ZIP. Must be outside the repository.

.PARAMETER IncludeExports
  Also archive derived Podcast export mixes (studio-exports, ~GBs).

.PARAMETER IncludeBenchmarkAudio
  Also archive WAV files under backend/tests/results (benchmark audio evidence).

.PARAMETER Full
  Shorthand for -IncludeExports -IncludeBenchmarkAudio.

.PARAMETER DryRun
  Classify and report sizes without writing an archive.

.EXAMPLE
  pwsh -File scripts\backup-workspace.ps1
.EXAMPLE
  pwsh -File scripts\backup-workspace.ps1 -Full
.EXAMPLE
  pwsh -File scripts\backup-workspace.ps1 -DryRun

.NOTES
  Restore: see RESTORE.md inside the archive (also generated below in
  New-RestoreText). Not covered: Studio browser localStorage (drafts, Podcast
  series/format presets kept only in the browser) - export those from the
  Studio UI separately.
#>
[CmdletBinding()]
param(
  [string]$Destination = 'E:\_Backup\Git Backups\VoiceBox',
  [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path,
  [string[]]$DataDirs = @(
    (Join-Path $env:APPDATA 'sh.voicebox.app'),
    (Join-Path $env:LOCALAPPDATA 'Voicebox\data')
  ),
  [switch]$IncludeExports,
  [switch]$IncludeBenchmarkAudio,
  [switch]$Full,
  [switch]$DryRun
)

Set-StrictMode -Version 3
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$ScriptVersion = '1.0.0'
if ($Full) { $IncludeExports = $true; $IncludeBenchmarkAudio = $true }
$RepoRoot = (Resolve-Path $RepoRoot).Path.TrimEnd('\')
$started = Get-Date

# ---------------------------------------------------------------- helpers ---
$warnings = [System.Collections.Generic.List[string]]::new()
$errors = [System.Collections.Generic.List[string]]::new()
function Warn([string]$m) { $warnings.Add($m); Write-Warning $m }
function Fail([string]$m) { $errors.Add($m); Write-Host "ERROR: $m" -ForegroundColor Red }
function Info([string]$m) { Write-Host $m -ForegroundColor Cyan }

function Invoke-Git([string[]]$GitArgs) {
  $out = & git -C $RepoRoot -c core.quotepath=off @GitArgs 2>$null
  if ($LASTEXITCODE -ne 0) { throw "git $($GitArgs -join ' ') failed ($LASTEXITCODE)" }
  return $out
}
function GitZ([string[]]$GitArgs) {
  # NUL-separated output -> string[]
  $raw = (& git -C $RepoRoot -c core.quotepath=off @GitArgs 2>$null) -join "`n"
  if ($LASTEXITCODE -ne 0) { throw "git $($GitArgs -join ' ') failed ($LASTEXITCODE)" }
  return @($raw -split "`0" | Where-Object { $_ -ne '' } | ForEach-Object { $_.Trim("`n") })
}

function Test-IsUnder([string]$Child, [string]$Parent) {
  $c = [IO.Path]::GetFullPath($Child).TrimEnd('\') + '\'
  $p = [IO.Path]::GetFullPath($Parent).TrimEnd('\') + '\'
  return $c.StartsWith($p, [StringComparison]::OrdinalIgnoreCase)
}

function New-RestoreText([string]$Branch, [string]$Head) {
@"
# Restoring a Voicebox workspace backup

Branch at backup: ``$Branch`` @ ``$Head``

1. Extract this ZIP to a scratch folder.
2. Code and history: ``git clone git/repo.bundle voicebox`` then
   ``git -C voicebox checkout $Branch``. To recover uncommitted work, copy
   ``source/`` over the checkout (or ``git apply git/working-tree.patch``).
   Re-add remotes from MANIFEST.json ``git.remotes``.
3. Repo-local unique data: copy ``repo-local/*`` into the checkout root
   (``test data/``, benchmark records, local DB snapshot).
4. Environments: recreate ``backend/venv-rocm714`` / ``backend/venv`` per the
   ROCm docs in the repository, then ``bun install`` (or npm) for the frontend.
5. Models: re-download every id in MANIFEST.json ``models.repos_present`` into
   ``data/models`` (Voicebox model manager or huggingface_hub).
6. User data: stop the Voicebox backend, then copy
   ``userdata/<prefix>/*`` back to the folder listed in ``data_dirs`` (for
   example ``%APPDATA%\sh.voicebox.app``). ``voicebox.db`` is a consistent,
   secret-redacted snapshot; re-enter any redacted settings afterwards.
7. Verify: ``CHECKSUMS.sha256`` lists SHA-256 per archived file.
"@
}

# Files that must never be archived (secrets). .env.example/.sample are allowed.
$SecretNamePattern = '(?i)^(\.env(\..+)?|.*\.(pem|key|pfx|p12|keystore|jks)|id_(rsa|ed25519|ecdsa)(\.pub)?|credentials(\.json)?|\.netrc|\.npmrc-auth)$'
$SecretAllowPattern = '(?i)\.(example|sample|template)$'
function Test-SecretFile([string]$Name) {
  return ($Name -match $SecretNamePattern) -and -not ($Name -match $SecretAllowPattern)
}

# Ignored repository paths: classify as reproducible (exclude, with recovery
# source) or unique (include). Anything unmatched is "unclassified" and is
# included conservatively.
$ReproducibleIgnored = [ordered]@{
  '(^|/)node_modules/'                 = 'bun install / npm install from lockfiles'
  '(^|/)__pycache__/'                  = 'Python bytecode cache, regenerated automatically'
  '(^|/)\.pytest_cache/'               = 'pytest cache'
  '(^|/)\.ruff_cache/'                 = 'ruff cache'
  '^backend/venv[^/]*/'                = 'Python/ROCm virtual environments: recreate per README/ROCM docs and backend/requirements*.txt'
  '^(app|tauri|web|landing)/dist/'     = 'frontend build output: rebuild with vite/bun'
  '^backend/(build|dist)/'             = 'PyInstaller build output: rebuild via voicebox-server*.spec'
  '^tauri/src-tauri/(target|binaries|gen)/' = 'Tauri/Rust build output and bundled sidecar binaries: rebuild'
  '^tmp/'                              = 'scratch/build temp (cargo home, build tools, smoke data)'
  '^app/tmp/'                          = 'frontend scratch output'
  '^backend/tests/\.tmp-'              = 'test temp directories'
  '^data/models/'                      = 'Hugging Face model cache: re-download (repo ids listed in manifest.models)'
  '^data/cache/'                       = 'derived voice-prompt cache, rebuilt on demand'
  '^data/backends/'                    = 'downloaded GPU runtime backends'
}
$UniqueIgnored = [ordered]@{
  '^test data/'                        = 'local reference recordings + exact transcripts (benchmark corpus)'
  '^backend/tests/results/'            = 'benchmark/qualification records (WAV only with -IncludeBenchmarkAudio)'
  '^data/[^/]+\.db$'                   = 'repo-local SQLite database (snapshotted)'
  '^data/studio-lab/'                  = 'Studio Lab store: Voice Lab sessions, experiments, listening feedback (owner judgements; not reproducible)'
  '^data/studio-creator/'              = 'Creator store: works, casts, directions, takes, cuts and exports (owner decisions; not reproducible)'
  '^(backend/)?voicebox-[a-z-]+\.spec$' = 'local PyInstaller spec variants (ignored by *.spec)'
}

# AppData data-dir top-level classification.
$DataExclude = @{
  'backends'         = 'downloaded GPU runtime backend (re-download from Voicebox settings)'
  'cache'            = 'derived voice-prompt/combined-reference cache, rebuilt on demand'
  'studio-downloads' = 'derived MP3/download copies of generations'
}
if (-not $IncludeExports) {
  $DataExclude['studio-exports'] = 'derived Podcast export mixes/ZIPs; recompose from generations + studio-podcast-jobs (rerun with -IncludeExports to archive)'
}

# ------------------------------------------------------------ preflight ---
if (-not (Test-Path (Join-Path $RepoRoot '.git'))) { throw "RepoRoot '$RepoRoot' is not a git checkout" }
if (Test-IsUnder $Destination $RepoRoot) { throw "Destination must be outside the repository" }
if (-not $DryRun) { New-Item -ItemType Directory -Force -Path $Destination | Out-Null }

$branch = (Invoke-Git @('rev-parse', '--abbrev-ref', 'HEAD')) | Select-Object -First 1
$head = (Invoke-Git @('rev-parse', 'HEAD')) | Select-Object -First 1
$short = $head.Substring(0, 9)
$statusLines = @(Invoke-Git @('status', '--porcelain=v1', '--branch'))
$stashList = @(Invoke-Git @('stash', 'list'))
$remotes = @(Invoke-Git @('remote', '-v'))
$upstreamInfo = $statusLines | Select-Object -First 1
$dirtyCount = @($statusLines | Select-Object -Skip 1).Count

# Python with stdlib sqlite3 for consistent DB snapshots.
$python = $null
foreach ($cand in @(
    (Join-Path $RepoRoot 'backend\venv\Scripts\python.exe'),
    (Join-Path $RepoRoot 'backend\venv-rocm714\Scripts\python.exe'))) {
  if (Test-Path $cand) { $python = @($cand); break }
}
if (-not $python) {
  if (Get-Command py -ErrorAction SilentlyContinue) { $python = @('py', '-3') }
  elseif (Get-Command python -ErrorAction SilentlyContinue) { $python = @('python') }
}

$work = Join-Path ([IO.Path]::GetTempPath()) ("voicebox-backup-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force -Path $work | Out-Null

$sqliteHelper = Join-Path $work 'sqlite_snapshot.py'
@'
import json, re, sqlite3, sys
SECRET = re.compile(r"(api_?key|token|secret|password|passwd|credential)", re.I)

def counts(conn):
    out = {}
    for (name,) in conn.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'"):
        out[name] = conn.execute(f'select count(*) from "{name}"').fetchone()[0]
    return out

def snapshot(src, dst):
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=30)
    d = sqlite3.connect(dst)
    s.backup(d)                      # online backup API: consistent snapshot
    s.close()
    d.execute("PRAGMA secure_delete=ON")
    redactions = []
    for (table,) in d.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'").fetchall():
        for col in d.execute(f'pragma table_info("{table}")').fetchall():
            name = col[1]
            if SECRET.search(name):
                had = d.execute(f'select count(*) from "{table}" where "{name}" is not null and "{name}" != \'\'').fetchone()[0]
                if had:
                    d.execute(f'update "{table}" set "{name}" = NULL')
                redactions.append({"table": table, "column": name, "rows_with_value": had})
    d.commit()
    d.execute("VACUUM")
    integ = d.execute("PRAGMA integrity_check").fetchone()[0]
    res = {"integrity": integ, "tables": counts(d), "redactions": redactions}
    d.close()
    return res

def verify(path):
    d = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    res = {"integrity": d.execute("PRAGMA integrity_check").fetchone()[0], "tables": counts(d)}
    d.close()
    return res

if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "snapshot":
        print(json.dumps(snapshot(sys.argv[2], sys.argv[3])))
    else:
        print(json.dumps(verify(sys.argv[2])))
'@ | Set-Content -Encoding UTF8 -Path $sqliteHelper

function Invoke-Sqlite([string[]]$SqlArgs) {
  if (-not $python) { throw 'No Python with sqlite3 found for consistent DB snapshots' }
  $exe = $python[0]; $pre = @($python | Select-Object -Skip 1)
  $out = & $exe @pre -I $sqliteHelper @SqlArgs 2>&1
  if ($LASTEXITCODE -ne 0) { throw "sqlite helper failed: $out" }
  return ($out | Select-Object -Last 1 | ConvertFrom-Json)
}

# ------------------------------------------------------------- plan ---
# Each planned item: Source (absolute), Entry (zip path), Area, Kind (file|db)
$plan = [System.Collections.Generic.List[object]]::new()
$areas = [ordered]@{}
$excluded = [System.Collections.Generic.List[object]]::new()
$secretsSkipped = [System.Collections.Generic.List[object]]::new()
$dbResults = [ordered]@{}

function Add-PlanItem([string]$Source, [string]$Entry, [string]$Area, [string]$Kind = 'file') {
  $name = [IO.Path]::GetFileName($Source)
  if ($Kind -eq 'file' -and (Test-SecretFile $name)) {
    $rec = [ordered]@{ path = $Entry; reason = 'secret-like filename, never archived' }
    if ($name -match '(?i)^\.env') {
      try {
        $rec.keys = @(Get-Content -LiteralPath $Source -ErrorAction Stop |
            Where-Object { $_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=' } |
            ForEach-Object { $Matches[1] })
      } catch { $rec.keys = @('<unreadable>') }
    }
    $secretsSkipped.Add($rec); return
  }
  $plan.Add([pscustomobject]@{ Source = $Source; Entry = ($Entry -replace '\\', '/'); Area = $Area; Kind = $Kind })
  if (-not $areas.Contains($Area)) { $areas[$Area] = [ordered]@{ files = 0; bytes = [int64]0 } }
  $areas[$Area].files++
  if ($Kind -eq 'file') { $areas[$Area].bytes += (Get-Item -LiteralPath $Source -Force).Length }
}

function Add-Tree([string]$Dir, [string]$EntryPrefix, [string]$Area, [scriptblock]$Filter = $null) {
  Get-ChildItem -LiteralPath $Dir -Recurse -File -Force -ErrorAction SilentlyContinue | ForEach-Object {
    $rel = $_.FullName.Substring($Dir.TrimEnd('\').Length + 1)
    if ($Filter -and -not (& $Filter $_ $rel)) { return }
    if ($_.Name -match '\.(db|sqlite3?)-(wal|shm|journal)$') { return }  # covered by snapshot
    if ($_.Extension -in '.db', '.sqlite', '.sqlite3') {
      Add-PlanItem $_.FullName "$EntryPrefix/$($rel -replace '\\','/')" $Area 'db'
    } else {
      Add-PlanItem $_.FullName "$EntryPrefix/$($rel -replace '\\','/')" $Area 'file'
    }
  }
}

Info "Voicebox backup $ScriptVersion  repo=$RepoRoot  branch=$branch  head=$short"

# 1) source: tracked + untracked non-ignored working-tree files
foreach ($rel in (GitZ @('ls-files', '-z', '--cached', '--others', '--exclude-standard'))) {
  $abs = Join-Path $RepoRoot $rel
  if (Test-Path -LiteralPath $abs -PathType Leaf) { Add-PlanItem $abs "source/$rel" 'source' }
}

# 2) ignored repository paths
$ignoredUnclassifiedBytes = [int64]0
foreach ($rel in (GitZ @('ls-files', '-z', '--others', '--ignored', '--exclude-standard', '--directory'))) {
  $relN = $rel -replace '\\', '/'
  $abs = Join-Path $RepoRoot $relN
  $repro = $ReproducibleIgnored.Keys | Where-Object { $relN -match $_ } | Select-Object -First 1
  if ($repro) { $excluded.Add([ordered]@{ path = $relN; recovery = $ReproducibleIgnored[$repro] }); continue }
  $uniq = $UniqueIgnored.Keys | Where-Object { $relN -match $_ } | Select-Object -First 1
  $area = if ($uniq) { 'repo-local' } else { 'repo-local-unclassified' }
  if (-not $uniq) { Warn "Unclassified ignored path archived conservatively: $relN" }
  if (Test-Path -LiteralPath $abs -PathType Container) {
    $filter = $null
    if ($relN -match '^backend/tests/results/' -and -not $IncludeBenchmarkAudio) {
      $filter = { param($f, $r) $f.Extension -ne '.wav' }
      $excluded.Add([ordered]@{ path = "$relN**/*.wav"; recovery = 'benchmark audio evidence; rerun with -IncludeBenchmarkAudio to archive' })
    }
    Add-Tree $abs "repo-local/$($relN.TrimEnd('/'))" $area $filter
  } elseif (Test-Path -LiteralPath $abs -PathType Leaf) {
    $kind = if ($relN -match '\.(db|sqlite3?)$') { 'db' } else { 'file' }
    if ($relN -match '\.(db|sqlite3?)-(wal|shm|journal)$') { continue }
    Add-PlanItem $abs "repo-local/$relN" $area $kind
  }
}

# 3) AppData user data
$dataDirsReport = @()
foreach ($dd in $DataDirs) {
  if (-not (Test-Path -LiteralPath $dd)) { $dataDirsReport += [ordered]@{ path = $dd; present = $false }; continue }
  $label = (Split-Path (Split-Path $dd -Parent) -Leaf) + '-' + (Split-Path $dd -Leaf)
  $label = $label -replace '[^A-Za-z0-9._-]', '_'
  $dataDirsReport += [ordered]@{ path = $dd; present = $true; archive_prefix = "userdata/$label" }
  foreach ($child in Get-ChildItem -LiteralPath $dd -Force) {
    if ($child.PSIsContainer) {
      if ($DataExclude.ContainsKey($child.Name)) {
        $excluded.Add([ordered]@{ path = $child.FullName; recovery = $DataExclude[$child.Name] }); continue
      }
      Add-Tree $child.FullName "userdata/$label/$($child.Name)" "userdata:$($child.Name)"
    } else {
      if ($child.Name -match '\.(db|sqlite3?)-(wal|shm|journal)$') { continue }
      $kind = if ($child.Extension -in '.db', '.sqlite', '.sqlite3') { 'db' } else { 'file' }
      Add-PlanItem $child.FullName "userdata/$label/$($child.Name)" "userdata:files" $kind
    }
  }
}

# Models present (recovery list only, never archived)
$models = @()
$modelDir = Join-Path $RepoRoot 'data\models'
if (Test-Path $modelDir) {
  $models = @(Get-ChildItem $modelDir -Directory -Filter 'models--*' | ForEach-Object { ($_.Name -replace '^models--', '') -replace '--', '/' })
}

$plannedBytes = ($plan | Where-Object Kind -eq 'file' | ForEach-Object { (Get-Item -LiteralPath $_.Source -Force).Length } | Measure-Object -Sum).Sum
Info ("Planned: {0} files/DBs, {1:N1} MB raw (excluding DB snapshots)" -f $plan.Count, ($plannedBytes / 1MB))
foreach ($k in $areas.Keys) { Write-Host ("  {0,-34} {1,7} items {2,10:N1} MB" -f $k, $areas[$k].files, ($areas[$k].bytes / 1MB)) }

if ($DryRun) {
  Write-Host "`nExcluded (reproducible):"; $excluded | ForEach-Object { Write-Host "  - $($_.path)  ->  $($_.recovery)" }
  if ($secretsSkipped.Count) { Write-Host "`nSecret-like files skipped:"; $secretsSkipped | ForEach-Object { Write-Host "  - $($_.path)" } }
  Remove-Item -Recurse -Force $work
  return
}

$destDrive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot([IO.Path]::GetFullPath($Destination)))
if ($destDrive.AvailableFreeSpace -lt ($plannedBytes * 1.1 + 200MB)) {
  throw ("Not enough free space on {0}: need ~{1:N0} MB, have {2:N0} MB" -f $destDrive.Name, ($plannedBytes * 1.1 / 1MB), ($destDrive.AvailableFreeSpace / 1MB))
}

# ---------------------------------------------------- snapshots & git ---
$snapDir = Join-Path $work 'db'; New-Item -ItemType Directory -Force $snapDir | Out-Null
$i = 0
foreach ($item in @($plan | Where-Object Kind -eq 'db')) {
  $i++
  $snap = Join-Path $snapDir ("{0:D3}-{1}" -f $i, [IO.Path]::GetFileName($item.Source))
  try {
    $r = Invoke-Sqlite @('snapshot', $item.Source, $snap)
    if ($r.integrity -ne 'ok') { Fail "SQLite integrity_check failed for snapshot of $($item.Source): $($r.integrity)" }
    $dbResults[$item.Entry] = [ordered]@{ source = $item.Source; integrity = $r.integrity; tables = $r.tables; redactions = $r.redactions }
    $item.Source = $snap; $item.Kind = 'file'
  } catch {
    Fail "Could not snapshot $($item.Source): $_"
    $item.Kind = 'skip'
  }
}

$gitDir = Join-Path $work 'git'; New-Item -ItemType Directory -Force $gitDir | Out-Null
$bundle = Join-Path $gitDir 'repo.bundle'
& git -C $RepoRoot bundle create $bundle --all 2>$null
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $bundle)) { Fail 'git bundle create failed' } else { Add-PlanItem $bundle 'git/repo.bundle' 'git' }
[IO.File]::WriteAllText((Join-Path $gitDir 'status.txt'), ($statusLines -join "`n")); Add-PlanItem (Join-Path $gitDir 'status.txt') 'git/status.txt' 'git'
[IO.File]::WriteAllText((Join-Path $gitDir 'stash-list.txt'), ($stashList -join "`n")); Add-PlanItem (Join-Path $gitDir 'stash-list.txt') 'git/stash-list.txt' 'git'
$patch = Join-Path $gitDir 'working-tree.patch'
& git -C $RepoRoot diff HEAD --binary "--output=$patch" 2>$null
if (-not (Test-Path -LiteralPath $patch)) { [IO.File]::WriteAllText($patch, '') }
Add-PlanItem $patch 'git/working-tree.patch' 'git'

# ------------------------------------------------------------- write ---
$stamp = $started.ToString('yyyy-MM-dd_HHmmss')
$safeBranch = $branch -replace '[^A-Za-z0-9._-]', '-'
$baseName = "voicebox-backup_${stamp}_${safeBranch}_${short}"
$partial = Join-Path $Destination "$baseName.zip.partial"
$final = Join-Path $Destination "$baseName.zip"

$noCompress = @('.mp3', '.zip', '.gz', '.bundle', '.png', '.jpg', '.jpeg', '.webp', '.flac', '.ogg', '.m4a', '.mp4', '.7z')
$fast = @('.wav', '.db', '.prompt', '.pt', '.safetensors')
$checksums = [System.Collections.Generic.List[string]]::new()
$expected = @{}
$buffer = New-Object byte[] (4MB)

Info "Writing $partial"
$fs = [IO.File]::Open($partial, [IO.FileMode]::Create, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
$zip = [IO.Compression.ZipArchive]::new($fs, [IO.Compression.ZipArchiveMode]::Create, $false)
try {
  $n = 0; $total = @($plan | Where-Object Kind -eq 'file').Count
  foreach ($item in $plan) {
    if ($item.Kind -ne 'file') { continue }
    $n++
    if ($n % 500 -eq 0) { Write-Progress -Activity 'Archiving' -Status "$n / $total" -PercentComplete ([int](100 * $n / $total)) }
    $ext = [IO.Path]::GetExtension($item.Source).ToLowerInvariant()
    $level = if ($noCompress -contains $ext) { [IO.Compression.CompressionLevel]::NoCompression }
             elseif ($fast -contains $ext) { [IO.Compression.CompressionLevel]::Fastest }
             else { [IO.Compression.CompressionLevel]::Optimal }
    try {
      $src = [IO.File]::Open($item.Source, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete)
    } catch {
      Fail "Unreadable (locked?) file skipped: $($item.Source): $($_.Exception.Message)"; continue
    }
    try {
      $entry = $zip.CreateEntry($item.Entry, $level)
      $lw = (Get-Item -LiteralPath $item.Source -Force).LastWriteTime
      if ($lw.Year -lt 1980 -or $lw.Year -gt 2107) { $lw = [datetime]::new(1980, 1, 1) }  # ZIP timestamp range
      $entry.LastWriteTime = [DateTimeOffset]$lw
      $sha = [Security.Cryptography.SHA256]::Create()
      $dst = $entry.Open()
      $len = [int64]0
      while (($read = $src.Read($buffer, 0, $buffer.Length)) -gt 0) {
        [void]$sha.TransformBlock($buffer, 0, $read, $null, 0)
        $dst.Write($buffer, 0, $read); $len += $read
      }
      [void]$sha.TransformFinalBlock($buffer, 0, 0)
      $dst.Dispose()
      $hex = [BitConverter]::ToString($sha.Hash).Replace('-', '').ToLowerInvariant()
      $expected[$item.Entry] = @{ sha = $hex; len = $len }
      $checksums.Add("$hex  $($item.Entry)")
    } finally { $src.Dispose() }
  }
  Write-Progress -Activity 'Archiving' -Completed

  $manifest = [ordered]@{
    schema            = 'voicebox-workspace-backup/1'
    script_version    = $ScriptVersion
    created           = $started.ToString('o')
    duration_seconds  = $null
    host              = $env:COMPUTERNAME
    repo_root         = $RepoRoot
    git               = [ordered]@{
      branch = $branch; head = $head; tracking = $upstreamInfo
      uncommitted_entries = $dirtyCount; stashes = $stashList.Count
      remotes = $remotes; bundle = 'git/repo.bundle (all refs)'
    }
    options           = [ordered]@{ include_exports = [bool]$IncludeExports; include_benchmark_audio = [bool]$IncludeBenchmarkAudio }
    areas             = $areas
    data_dirs         = $dataDirsReport
    sqlite_snapshots  = $dbResults
    excluded          = $excluded
    secret_files_skipped = $secretsSkipped
    models            = [ordered]@{ cache_dir = 'data/models'; repos_present = $models; recovery = 'huggingface_hub.snapshot_download(<repo>) with HF_HUB_CACHE=data/models, or the Voicebox model manager' }
    not_covered       = @(
      'Studio browser localStorage (drafts, Podcast series/format presets, speaker mappings). Export from the Studio UI if needed.',
      'Redacted secret values (see sqlite_snapshots.*.redactions and secret_files_skipped): re-enter after restore.'
    )
    warnings          = $warnings
    errors            = $errors
  }
  $manifest.duration_seconds = [int]((Get-Date) - $started).TotalSeconds

  foreach ($pair in @(
      @('MANIFEST.json', ($manifest | ConvertTo-Json -Depth 8)),
      @('CHECKSUMS.sha256', ($checksums -join "`n")),
      @('RESTORE.md', (New-RestoreText $branch $head))
    )) {
    $text = $pair[1]
    $bytes = [Text.Encoding]::UTF8.GetBytes($text)
    $e = $zip.CreateEntry($pair[0], [IO.Compression.CompressionLevel]::Optimal)
    $s = $e.Open(); $s.Write($bytes, 0, $bytes.Length); $s.Dispose()
  }
} finally {
  $zip.Dispose(); $fs.Dispose()
}
$manifest | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 (Join-Path $Destination "$baseName.manifest.json")


# ------------------------------------------------------------ verify ---
Info 'Verifying archive (re-hashing every entry)...'
$verifyFail = 0
$zr = [IO.Compression.ZipFile]::OpenRead($partial)
try {
  $seen = @{}
  foreach ($e in $zr.Entries) {
    $seen[$e.FullName] = $true
    if (-not $expected.ContainsKey($e.FullName)) { continue }
    $sha = [Security.Cryptography.SHA256]::Create()
    $s = $e.Open(); $len = [int64]0
    try {
      while (($read = $s.Read($buffer, 0, $buffer.Length)) -gt 0) { [void]$sha.TransformBlock($buffer, 0, $read, $null, 0); $len += $read }
    } finally { $s.Dispose() }
    [void]$sha.TransformFinalBlock($buffer, 0, 0)
    $hex = [BitConverter]::ToString($sha.Hash).Replace('-', '').ToLowerInvariant()
    $exp = $expected[$e.FullName]
    if ($hex -ne $exp.sha -or $len -ne $exp.len) { $verifyFail++; Fail "Checksum mismatch: $($e.FullName)" }
  }
  foreach ($k in $expected.Keys) { if (-not $seen.ContainsKey($k)) { $verifyFail++; Fail "Missing entry: $k" } }
  foreach ($m in 'MANIFEST.json', 'CHECKSUMS.sha256', 'RESTORE.md') { if (-not $seen.ContainsKey($m)) { $verifyFail++; Fail "Missing $m" } }

  # DB snapshots: extract and re-check integrity + row counts
  $vdir = Join-Path $work 'verify'; New-Item -ItemType Directory -Force $vdir | Out-Null
  foreach ($entryName in $dbResults.Keys) {
    $e = $zr.GetEntry($entryName)
    $tmp = Join-Path $vdir ([guid]::NewGuid().ToString('N') + '.db')
    [IO.Compression.ZipFileExtensions]::ExtractToFile($e, $tmp)
    $v = Invoke-Sqlite @('verify', $tmp)
    $same = ($v.tables | ConvertTo-Json -Compress) -eq ($dbResults[$entryName].tables | ConvertTo-Json -Compress)
    if ($v.integrity -ne 'ok' -or -not $same) { $verifyFail++; Fail "DB snapshot verification failed: $entryName" }
  }
  # git bundle
  $be = $zr.GetEntry('git/repo.bundle')
  if ($be) {
    $tb = Join-Path $vdir 'repo.bundle'
    [IO.Compression.ZipFileExtensions]::ExtractToFile($be, $tb)
    & git -C $RepoRoot bundle verify $tb *> $null
    if ($LASTEXITCODE -ne 0) { $verifyFail++; Fail 'git bundle verify failed' }
  }
} finally { $zr.Dispose() }

Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue

$ok = ($verifyFail -eq 0 -and $errors.Count -eq 0)
$target = if ($ok) { $final } else { Join-Path $Destination "$baseName.INCOMPLETE.zip" }
Move-Item -LiteralPath $partial -Destination $target -Force
$sizeMb = (Get-Item $target).Length / 1MB

Write-Host ''
Write-Host ('Archive : {0}' -f $target)
Write-Host ('Size    : {0:N1} MB   entries: {1}' -f $sizeMb, ($expected.Count + 3))
Write-Host ('Git     : {0} @ {1}  ({2} uncommitted entries, {3} stashes)' -f $branch, $short, $dirtyCount, $stashList.Count)
Write-Host ('Duration: {0:N0} s' -f ((Get-Date) - $started).TotalSeconds)
foreach ($k in $dbResults.Keys) {
  $red = @($dbResults[$k].redactions | Where-Object { $_.rows_with_value -gt 0 } | ForEach-Object { "$($_.table).$($_.column)" }) -join ', '
  Write-Host ("SQLite  : {0}  integrity={1}  redacted=[{2}]" -f $k, $dbResults[$k].integrity, $red)
}
if ($warnings.Count) { Write-Host "Warnings: $($warnings.Count)" -ForegroundColor Yellow }
if ($ok) {
  Write-Host 'Status  : VERIFIED' -ForegroundColor Green
  exit 0
} else {
  Write-Host ("Status  : INCOMPLETE ({0} errors) - see manifest" -f ($errors.Count)) -ForegroundColor Red
  exit 1
}
