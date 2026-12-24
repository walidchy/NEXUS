@echo off
rem Ends NEXUS and the programs it started, whether it was installed or started from its source code.
setlocal
set found=
for %%P in (NEXUS.exe nexus-service.exe nexus.exe) do (
  tasklist /fi "imagename eq %%P" 2>nul | find /i "%%P" >nul && (set found=1 & taskkill /im %%P /t /f >nul 2>nul)
)
if defined found (echo NEXUS has stopped.) else (echo NEXUS was not running.)
