@echo off
rem Starts a SECOND Civil 3D 2026 for the pole head service.
rem Its MCP listener is pinned to port 8090 so it never takes 8080 from your everyday session.
rem Start your everyday Civil 3D as usual; start this one with this file.

set CIVIL3D_MCP_PORT=8090
rem Import/export roots override your user-level ones for this Civil 3D only.
set CIVIL3D_FILE_ROOTS=C:\civ3dmcp\jobs
set CIVIL3D_IMPORT_ROOTS=C:\civ3dmcp\jobs
set CIVIL3D_EXPORT_ROOTS=C:\civ3dmcp\jobs
rem Its own copy of the plugin (bin\Service), so a rebuild never fights your everyday Civil 3D for the DLL.
rem C:\civ3dmcp\load-civil3d-mcp.lsp loads this DLL instead of the Release one when it is set.
set CIVIL3D_MCP_DLL=C:/civ3dmcp/Civil3D-mcp/Civil3D-MCP-Plugin/bin/Service/Civil3DMcpPlugin.dll

start "" "C:\Program Files\Autodesk\AutoCAD 2026\acad.exe" /ld "C:\Program Files\Autodesk\AutoCAD 2026\AecBase.dbx" /p "<<C3D_Imperial>>" /product C3D /language en-US
