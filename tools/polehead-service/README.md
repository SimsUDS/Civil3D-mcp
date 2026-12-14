# UDS pole head service (prototype)

Planners upload a pole head job in the browser. The service puts it in `UDS\Input\<TD>\`, copies the AI template in as `<TD> Poleheads.dwg`, has Claude draft it in a second Civil 3D, zips the result into `UDS\Output\<TD>.zip`, and emails the planner a download link.

```
Browser upload ──> Input\TD2564437\  (uploads + "TD2564437 Poleheads.dwg")
                     │  queue (one job at a time)
                     ▼
     worker: open drawing in service Civil 3D (port 8090)
             claude -p  (pole head skill, frozen tools, civil3d-service MCP)
             save drawing
                     ▼
Output\TD2564437.zip ──> download link + email
```

## Files

| File | What it does |
| --- | --- |
| `service.py` | Upload page, status pages, download links; starts the worker. `python service.py freeze` pins the tools. |
| `worker.py` | Runs each job: open drawing, run Claude headless, save, zip, email. |
| `prompt.md` | The instructions Claude gets for each job (service overrides to SKILL.md). Edit freely. |
| `civil3d_rpc.py` | Talks straight to the plugin's TCP port to open and save the drawing. |
| `notify.py` | Email through Outlook (`off` / `draft` / `outlook`). |
| `start-service-civil3d.cmd` | Starts the second Civil 3D with its listener pinned to 8090. |
| `config.example.json` | Copy to `config.json`. |

Service state lives in `UDS\_service\` (queue, logs, frozen tools, MCP config).

## First-time setup

1. Copy `config.example.json` to `config.json`. Set `passcode`. Leave `dry_run: true` and `email_mode: "off"` for the first runs.
2. Pin the tools the worker uses (a tested copy, so your skill-tuning edits never hit a live job):
   ```powershell
   python service.py freeze main
   ```
   Re-run it whenever a change on `main` is proven. `UDS\_service\tools\polehead\FROZEN_FROM.txt` shows the commit in use.
3. Start the service:
   ```powershell
   python service.py
   ```
   Open http://localhost:8765 and submit a test job. In dry-run mode it copies the template, writes a stub report and zips it, with no Civil 3D or Claude.

## Going live on your laptop

1. Start your everyday Civil 3D as usual (port 8080), then the service one with `start-service-civil3d.cmd` (port 8090). In the service Civil 3D, `C3DMCPPORT` should show 8090.
2. In `config.json` set `dry_run: false`. Jobs submitted while the service Civil 3D is closed wait in the queue (status `waiting`) and start when it's up.
3. Submit one real TD job you've already drafted by hand and compare.
4. Email: set `email_mode` to `draft` (emails land in your Outlook Drafts to check), then `outlook` to send for real.
5. Let coworkers in: set `host` to `0.0.0.0`, set `public_url` to `http://<your laptop IP>:8765`, and allow the port in Windows Firewall (run in an admin PowerShell):
   ```powershell
   New-NetFirewallRule -DisplayName "Pole head service" -Direction Inbound -Protocol TCP -LocalPort 8765 -Action Allow -Profile Domain
   ```

## How a job runs Claude

`claude -p --output-format json --mcp-config UDS\_service\service_mcp.json --strict-mcp-config --permission-mode dontAsk --add-dir <frozen tools> --allowedTools ...`, run in the job folder, with `prompt.md` on stdin. Only the `civil3d-service` MCP server (port 8090) is loaded, so it can never touch your everyday drawing. Tools outside `allowed_tools` are refused, not prompted. Claude's output goes to `UDS\_service\logs\<job>.claude.json`; the job log is beside it.

Claude must write `POLEHEAD_REPORT.md` starting with `STATUS: COMPLETE | NEEDS REVIEW | FAILED`. That line decides the job status and the email wording.

## Known limits (prototype)

- The worker opens each job drawing with the plugin's `openDrawing` command (handles intact) and closes the previous job's drawing with `closeDrawing` once the next one is open.
- The service Civil 3D loads its own plugin build from `Civil3D-MCP-Plugin\bin\Service\` (set by `CIVIL3D_MCP_DLL` in the launcher). Rebuild it with `dotnet build -c Release -p:OutDir=<repo>\Civil3D-MCP-Plugin\bin\Service\` while the service Civil 3D is closed.
- Single process, one job at a time. If the service stops mid-job, the job is marked failed on restart.
- The download link works only while the laptop is on and on the network.
- Every job uses your Claude plan's usage.
