#Requires -Version 5.1
# Install the Windows x64 preview in a new directory without changing PATH.
& {
    $ErrorActionPreference = 'Stop'
    $version = '0.3.0'
    $release = "https://github.com/Mentioum/decision-mcp/releases/download/v$version"
    $dest = Join-Path $PWD "decision-mcp-$version"
    $name = 'decision-mcp-windows-x86_64'
    $file = "$name.zip"
    if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64' -and $env:PROCESSOR_ARCHITEW6432 -ne 'AMD64') {
        throw 'The Windows preview requires x64 Windows.'
    }
    if (Test-Path -LiteralPath $dest) {
        throw "$dest already exists. Start it from there or install in a new directory."
    }

    $stage = New-Item -ItemType Directory -Path (Join-Path $PWD ".decision-mcp.$([guid]::NewGuid())")
    try {
        Write-Host "Downloading Decision MCP $version for Windows x64"
        $zip = Join-Path $stage.FullName $file
        $sums = Join-Path $stage.FullName 'SHA256SUMS'
        Invoke-WebRequest -UseBasicParsing "$release/SHA256SUMS" -OutFile $sums
        Invoke-WebRequest -UseBasicParsing "$release/$file" -OutFile $zip
        $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $zip).Hash
        if ((Get-Content -LiteralPath $sums) -notcontains "$hash  $file") {
            throw "SHA-256 verification failed for $file"
        }
        Expand-Archive -LiteralPath $zip -DestinationPath $stage.FullName
        $root = Join-Path $stage.FullName $name
        if (!(Test-Path -LiteralPath "$root/decision-mcp.exe") -or
            !(Test-Path -LiteralPath "$root/examples/support-v1.json")) {
            throw 'Missing executable or sample rubric.'
        }
        Move-Item -LiteralPath $root -Destination $dest
        Write-Host "Installed in $dest"
        Write-Host "Set-Location .\decision-mcp-$version"
        Write-Host '.\decision-mcp.exe --rubrics examples'
    } finally {
        Remove-Item -LiteralPath $stage.FullName -Recurse -Force
    }
}
