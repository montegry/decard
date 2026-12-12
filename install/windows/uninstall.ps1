# Decard — удаление клиента Windows
$AppDir = Join-Path $env:LOCALAPPDATA "Decard"
Remove-Item -Force "$env:USERPROFILE\Desktop\Decard.lnk" -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force $AppDir -ErrorAction SilentlyContinue
Write-Host "Decard удалён." -ForegroundColor Green
