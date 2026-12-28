@echo off
rem h2agent rm shim (Windows cmd wrapper): forwards arguments to h2agent_rm.py.
setlocal
set "HERE=%~dp0"
if defined H2AGENT_RM_SCRIPT (
  set "RM_SCRIPT=%H2AGENT_RM_SCRIPT%"
) else (
  set "RM_SCRIPT=%HERE%h2agent_rm.py"
)
if defined H2AGENT_PYTHON (
  set "PY=%H2AGENT_PYTHON%"
) else (
  set "PY=python"
)
"%PY%" "%RM_SCRIPT%" %*
exit /b %ERRORLEVEL%
