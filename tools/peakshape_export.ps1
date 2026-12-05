<#
.SYNOPSIS
    Export the "Profile optimizations" table of an INCA ProfileOptimizations.mdb
    into the peakshape.csv that newINCA's INCA-compatible quant uses.

.DESCRIPTION
    INCA stores, per line of a quant profile, the shift of the fitted peak
    centroid from the tabulated line energy ("Delta energy") and the fitted peak
    width ("Dispersion").  Those numbers are what makes a profile calibration
    reproducible: without them the peak width is a guess (the old code used
    120 eV for every line, while the real width runs from 23 eV at C K-alpha to
    122 eV at Fe K-alpha).

    Same limitation as mdb_export.ps1: the file is Access 97 (Jet 3) and only the
    32-bit Jet 4.0 provider opens it, so run this from 32-bit PowerShell --
    tools\mdb_export.cmd is the wrapper.

        tools\peakshape_export.cmd "D:\...\ProfileOptimizations.mdb" "calibration\profiles\msu\peakshape.csv"

.PARAMETER Mdb
    Path to "ProfileOptimizations.mdb" of the calibration folder.

.PARAMETER Out
    Destination CSV (usually <profile folder>\peakshape.csv).
#>
param(
    [Parameter(Mandatory = $true)][string]$Mdb,
    [Parameter(Mandatory = $true)][string]$Out,
    [string]$Table = "Profile optimizations"
)

$ErrorActionPreference = "Stop"

if ([IntPtr]::Size -ne 4) {
    throw ("this needs 32-bit PowerShell (the 64-bit Jet provider cannot read Access 97 files); " +
           "run tools\mdb_export.cmd instead")
}
if (-not (Test-Path -LiteralPath $Mdb)) { throw "no such file: $Mdb" }

$tmp = Join-Path $env:TEMP ("newinca_ps_" + [Guid]::NewGuid().ToString("N") + ".mdb")
Copy-Item -LiteralPath $Mdb -Destination $tmp -Force
try {
    $cs = "Provider=Microsoft.Jet.OLEDB.4.0;Data Source=$tmp;Mode=Read"
    $conn = New-Object System.Data.OleDb.OleDbConnection $cs
    $conn.Open()
    $cmd = $conn.CreateCommand()
    $cmd.CommandText = "SELECT * FROM [$Table]"
    $reader = $cmd.ExecuteReader()

    $sb = New-Object System.Text.StringBuilder
    $cols = @()
    for ($i = 0; $i -lt $reader.FieldCount; $i++) { $cols += $reader.GetName($i) }
    [void]$sb.AppendLine(($cols -join ";"))
    $n = 0
    while ($reader.Read()) {
        $vals = @()
        for ($i = 0; $i -lt $reader.FieldCount; $i++) {
            if ($reader.IsDBNull($i)) { $vals += "" }
            else {
                $v = $reader.GetValue($i)
                if ($v -is [datetime]) { $vals += $v.ToString("yyyy-MM-dd HH:mm:ss") }
                else { $vals += ([string]$v).Replace(";", ",") }
            }
        }
        [void]$sb.AppendLine(($vals -join ";"))
        $n++
    }
    $reader.Close()
    $conn.Close()

    $dir = Split-Path -Parent $Out
    if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
    [IO.File]::WriteAllText($Out, $sb.ToString(), (New-Object System.Text.UTF8Encoding $true))
    "wrote $n rows -> $Out"
}
finally {
    Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath ($tmp -replace "\.mdb$", ".ldb") -Force -ErrorAction SilentlyContinue
}
