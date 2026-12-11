@echo off
rem Connect to the lab MySQL (Docker) - practicum database
rem Credentials are read from bigdata-lab/.env (not committed; see .env.example)
setlocal
if not exist "%~dp0.env" (
    echo [!] 未能找到 %~dp0.env ，请复制 .env.example 为 .env 并填写密码
    exit /b 1
)
for /f "usebackq tokens=1,* delims==" %%a in ("%~dp0.env") do (
    if "%%a"=="MYSQL_PORT" set "DBPORT=%%b"
    if "%%a"=="MYSQL_PASSWORD" set "MYSQL_PWD=%%b"
)
if not defined MYSQL_PWD (
    echo [!] .env 中缺少 MYSQL_PASSWORD
    exit /b 1
)
if not defined DBPORT set "DBPORT=13316"
mysql -h127.0.0.1 -P%DBPORT% -ustudent --get-server-public-key practicum
endlocal
