@echo off
REM Emissor NFS-e ENTHUS - atalho para o _start.ps1 (UNICO script de inicializacao; nao coloque logica aqui).
REM Exemplos:  _start.bat                    (PRODUCAO, http://localhost:8081)
REM            _start.bat status
REM            _start.bat -Ambiente homologacao
REM            _start.bat -Dev
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0_start.ps1" %*
exit /b %ERRORLEVEL%
