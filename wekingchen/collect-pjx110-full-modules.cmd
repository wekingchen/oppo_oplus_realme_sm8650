@echo off
setlocal EnableExtensions DisableDelayedExpansion
where adb.exe >nul 2>&1 || (echo ERROR: adb.exe not found. Run from platform-tools. & exit /b 1)
where powershell.exe >nul 2>&1 || (echo ERROR: Windows PowerShell not found. & exit /b 1)
adb get-state || goto fail
set "OUT=ace3pro-full-modules-%RANDOM%-%RANDOM%"
mkdir "%OUT%" || goto fail
adb shell getprop ro.product.model > "%OUT%\model.txt" || goto fail
adb shell uname -r > "%OUT%\kernelrelease.txt" || goto fail
findstr /x /c:"PJX110" "%OUT%\model.txt" >nul || goto wrong
findstr /x /c:"6.1.157-android14-11-o-g00d81d97d759" "%OUT%\kernelrelease.txt" >nul || goto wrong
adb shell getprop ro.build.version.ota > "%OUT%\ota.txt" || goto fail
adb shell "cat /proc/modules | cut -d ' ' -f 1" > "%OUT%\loaded-names.txt" || goto fail
adb shell "sha256sum /vendor_dlkm/lib/modules/*.ko /system_dlkm/lib/modules/*.ko" > "%OUT%\device-sha256.txt" || goto fail
adb pull /vendor_dlkm/lib/modules "%OUT%\vendor_dlkm" || goto fail
adb pull /system_dlkm/lib/modules "%OUT%\system_dlkm" || goto fail
powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $r=$env:OUT; Compress-Archive -LiteralPath $r -DestinationPath ($r+'.zip') -CompressionLevel Optimal" || goto fail
echo.
echo READ-ONLY collection complete: %OUT%.zip
echo No phone writes, root changes, reboots or flash operations.
echo Keep the directory and ZIP until the audit has passed.
exit /b 0
:wrong
echo ERROR: model or kernel release does not match the known stock baseline.
goto fail
:fail
echo ERROR: collection stopped. No completion claim. Keep any partial local files.
exit /b 1
