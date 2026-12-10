# Offline only. Windows PowerShell 5.1+. Does not call adb/fastboot or write partitions.
# Preserve the exact tested APatch payload and existing signed metadata, not a new OEM signature.
param(
    [string]$Stock = 'ace3pro-apatch-boot_a-20261210.img',
    [string]$Candidate = 'boot-run31-apatch.img',
    [string]$Report = 'boot-layout-report.json',
    [string]$Output = 'boot-run31-apatch-envelope-HOLD.img'
)
$ErrorActionPreference = 'Stop'
function Assert-Layout([bool]$Condition,[string]$Message) {
    if (-not $Condition) { throw $Message }
}
function Hash-Range([byte[]]$Bytes,[int]$Offset,[int]$Length) {
    $sha=[Security.Cryptography.SHA256]::Create()
    try { [BitConverter]::ToString($sha.ComputeHash($Bytes,$Offset,$Length)).Replace('-','').ToLowerInvariant() }
    finally { $sha.Dispose() }
}
function U64-BE([byte[]]$Bytes,[int]$Offset) {
    [byte[]]$a=New-Object byte[] 8
    [Array]::Copy($Bytes,$Offset,$a,0,8)
    [Array]::Reverse($a)
    [BitConverter]::ToUInt64($a,0)
}
function Set-U64BE([byte[]]$Bytes,[int]$Offset,[uint64]$Value) {
    [byte[]]$a=[BitConverter]::GetBytes($Value)
    [Array]::Reverse($a)
    [Array]::Copy($a,0,$Bytes,$Offset,8)
}
function Check-BootHeader([byte[]]$Bytes,[int]$KernelSize) {
    Assert-Layout ([Text.Encoding]::ASCII.GetString($Bytes,0,8) -ceq 'ANDROID!') 'Invalid Android boot magic'
    Assert-Layout ([BitConverter]::ToUInt32($Bytes,8) -eq $KernelSize) 'Unexpected kernel size'
    Assert-Layout ([BitConverter]::ToUInt32($Bytes,12) -eq 0) 'Ramdisk must be empty'
    Assert-Layout ([BitConverter]::ToUInt32($Bytes,16) -eq 469762474) 'Unexpected OS version field'
    Assert-Layout ([BitConverter]::ToUInt32($Bytes,20) -eq 1584) 'Unexpected header size'
    Assert-Layout ([BitConverter]::ToUInt32($Bytes,40) -eq 4) 'Expected boot v4'
    Assert-Layout ([BitConverter]::ToUInt32($Bytes,1580) -eq 0) 'Boot signature field must be empty'
}
function New-Run31Envelope([string]$StockPath,[string]$CandidatePath,[string]$OutputPath,$Evidence,[string]$ExpectedMetadataSha) {
    $total=201326592; $oldEnd=36212736; $newEnd=36483072; $metaSize=2496
    $footerOffset=$total-64
    Assert-Layout ($Evidence.schema -eq 'pjx110-boot-layout-v1' -and $Evidence.read_only -eq $true) 'Wrong evidence schema'
    Assert-Layout ($Evidence.stock_apatch.file_size -eq $total -and $Evidence.stock_apatch.aligned_payload_end -eq $oldEnd) 'Stock evidence geometry mismatch'
    Assert-Layout ($Evidence.run31_apatch.file_size -eq $newEnd -and $Evidence.run31_apatch.aligned_payload_end -eq $newEnd) 'Candidate evidence geometry mismatch'
    Assert-Layout ($Evidence.stock_apatch.avb_footer.vbmeta.sha256 -ceq $ExpectedMetadataSha) 'Evidence metadata differs from expected'
    Assert-Layout ($Evidence.stock_apatch.avb_footer.vbmeta.descriptors[0].payload_hash_matches_descriptor -eq $false) 'Expected known stock APatch descriptor mismatch'
    Assert-Layout ($null -eq $Evidence.run31_apatch.avb_footer) 'Expected compact Run31 input without footer'
    $stockFile=Get-Item -LiteralPath $StockPath; $candidateFile=Get-Item -LiteralPath $CandidatePath
    Assert-Layout ($stockFile.Length -eq $total -and $candidateFile.Length -eq $newEnd) 'Unexpected file length'
    $target=[IO.Path]::GetFullPath((Join-Path (Get-Location).Path $OutputPath))
    if ([IO.Path]::IsPathRooted($OutputPath)) { $target=[IO.Path]::GetFullPath($OutputPath) }
    Assert-Layout (-not (Test-Path -LiteralPath $target)) 'Output already exists; refusing overwrite'
    [byte[]]$old=[IO.File]::ReadAllBytes($stockFile.FullName)
    [byte[]]$new=[IO.File]::ReadAllBytes($candidateFile.FullName)
    $oldHash=Hash-Range $old 0 $total; $newHash=Hash-Range $new 0 $newEnd
    Assert-Layout ($oldHash -ceq $Evidence.stock_apatch.file_sha256) 'Stock backup hash differs from report'
    Assert-Layout ($newHash -ceq $Evidence.run31_apatch.file_sha256) 'Tested APatch image hash differs from report'
    Check-BootHeader $old 36205152
    Check-BootHeader $new 36475488
    Assert-Layout ((Hash-Range $old 4096 36205152) -ceq $Evidence.stock_apatch.kernel_sha256) 'Stock kernel hash mismatch'
    Assert-Layout ((Hash-Range $new 4096 36475488) -ceq $Evidence.run31_apatch.kernel_sha256) 'Run31 kernel hash mismatch'
    Assert-Layout ([Text.Encoding]::ASCII.GetString($old,$footerOffset,12) -ceq ("AVBf"+[char]0+[char]0+[char]0+[char]1+[char]0+[char]0+[char]0+[char]0)) 'Unexpected AVB footer version'
    Assert-Layout ((U64-BE $old ($footerOffset+12)) -eq $oldEnd -and (U64-BE $old ($footerOffset+20)) -eq $oldEnd -and (U64-BE $old ($footerOffset+28)) -eq $metaSize) 'Unexpected original footer boundaries'
    Assert-Layout ([Text.Encoding]::ASCII.GetString($old,$oldEnd,4) -ceq 'AVB0') 'Missing existing VBMeta header'
    Assert-Layout ((Hash-Range $old $oldEnd $metaSize) -ceq $ExpectedMetadataSha) 'Existing metadata bytes differ'
    Assert-Layout ((Hash-Range $old ($oldEnd+$metaSize) ($footerOffset-$oldEnd-$metaSize)) -ceq '1fbf334480750cb38feadba814fd388e47aee27cefc1004a6dfabed9ee3bdad8') 'Unexpected original nonzero tail'
    # Exactly the previously tested compact bytes, existing metadata relocated, zero gap, existing footer.
    [byte[]]$out=New-Object byte[] $total
    [Array]::Copy($new,0,$out,0,$newEnd)
    [Array]::Copy($old,$oldEnd,$out,$newEnd,$metaSize)
    [Array]::Copy($old,$footerOffset,$out,$footerOffset,64)
    Set-U64BE $out ($footerOffset+12) ([uint64]$newEnd)
    Set-U64BE $out ($footerOffset+20) ([uint64]$newEnd)
    Assert-Layout ((Hash-Range $out 0 $newEnd) -ceq $newHash) 'Compact payload changed'
    Assert-Layout ((Hash-Range $out $newEnd $metaSize) -ceq $ExpectedMetadataSha) 'Metadata changed'
    Assert-Layout ((Hash-Range $out ($newEnd+$metaSize) ($footerOffset-$newEnd-$metaSize)) -ceq '711b7825e63ead92e8fa8589c928c0130ccdbff0bda425dd85650f45ace2f667') 'Unexpected output tail'
    Assert-Layout ((U64-BE $out ($footerOffset+12)) -eq $newEnd -and (U64-BE $out ($footerOffset+20)) -eq $newEnd -and (U64-BE $out ($footerOffset+28)) -eq $metaSize) 'Output footer mismatch'
    $expected=Hash-Range $out 0 $total
    $created=$false
    try {
        $fs=[IO.File]::Open($target,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
        $created=$true
        try { $fs.Write($out,0,$out.Length); $fs.Flush($true) } finally { $fs.Dispose() }
        Assert-Layout ((Get-Item -LiteralPath $target).Length -eq $total) 'Output readback length mismatch'
        Assert-Layout ((Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant() -ceq $expected) 'Output readback hash mismatch'
    } catch {
        if ($created) { Remove-Item -LiteralPath $target -ErrorAction SilentlyContinue }
        throw
    }
    [ordered]@{
        schema='pjx110-run31-envelope-hold-v1'; status='OFFLINE_ENVELOPE_HOLD'
        output_file=[IO.Path]::GetFileName($target); file_size=$total; file_sha256=$expected
        tested_compact_sha256=$newHash; compact_bytes_unchanged=$true
        kernel_sha256=(Hash-Range $out 4096 36475488)
        avb_footer=@{version='1.0'; original_image_size=$newEnd; vbmeta_offset=$newEnd; vbmeta_size=$metaSize}
        existing_vbmeta_sha256=$ExpectedMetadataSha; existing_vbmeta_bytes_unchanged=$true
        newly_signed=$false; valid_payload_authentication_claimed=$false
        flash_allowed=$false; temporary_boot_allowed=$false
        note='Existing stock AVB metadata preserved unchanged for an unlocked-device format experiment. It does not authenticate the modified payload. No partition or device accessed.'
    }
}
if ($MyInvocation.InvocationName -ne '.') {
    $evidence=Get-Content -LiteralPath $Report -Raw | ConvertFrom-Json
    New-Run31Envelope $Stock $Candidate $Output $evidence '87bfc36292750103a596bf8073b2d1f6a79872f80ad80cddfb059c0d577cd97c' | ConvertTo-Json -Depth 8
}
