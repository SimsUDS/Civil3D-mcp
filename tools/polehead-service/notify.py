"""Email the planner through the Outlook installed on this laptop.

email_mode in config.json:
  off     - write the email to the job log only (default, for testing)
  draft   - put it in Outlook's Drafts folder, unsent, to check by hand
  outlook - send it
Values go to PowerShell through environment variables, never pasted into the
script text, so a project name or address cannot change what the script does.
"""

from __future__ import annotations

import os
import subprocess

PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$outlook = New-Object -ComObject Outlook.Application
$mail = $outlook.CreateItem(0)
$mail.To = $env:PH_TO
if ($env:PH_CC) { $mail.CC = $env:PH_CC }
$mail.Subject = $env:PH_SUBJECT
$mail.Body = $env:PH_BODY
if ($env:PH_MODE -eq 'outlook') { $mail.Send() } else { $mail.Save() }
"""


def send(cfg: dict, to: str, subject: str, body: str, log) -> str:
    mode = (cfg.get("email_mode") or "off").lower()
    log(f"EMAIL ({mode}) to {to}: {subject}\n{body}")
    if mode == "off" or not to:
        return "logged"
    env = dict(os.environ, PH_TO=to, PH_CC=cfg.get("email_cc") or "", PH_SUBJECT=subject,
               PH_BODY=body, PH_MODE=mode)
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", PS_SCRIPT],
        env=env, capture_output=True, text=True, timeout=120,
    )
    if result.returncode != 0:
        log(f"EMAIL FAILED: {result.stderr.strip()}")
        return "failed"
    return "sent" if mode == "outlook" else "drafted"
