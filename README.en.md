# NX12 CAM Sim · v0.2.0-beta.3

[中文说明](README.md) · [Client setup](bridge/README.md) · [Verification](docs/validation.md)

Generate a separate, editable NX12 CAM part and a review report from a supported, unprogrammed metric PRT. No Codex installation, model key, agent team or external HTTP service is required by the local engine. Choose **one** client or run the CLI alone.

An empty REST or BLEND path is not proof that the stock is clear. With a valid previous path and input IPW, the engine retries the same operation once. Background builds can also restart once from an unchanged source if nothing was saved. Persistent failure blocks delivery. Install from this release into a fresh directory and submit the original unprogrammed part.

## Interface language and progress

This version removes the separate CAM progress window. All NX launches now inherit `UGII_LANG`, defaulting to `simpl_chinese` if unset. `NX12_CAM_LANG` is an optional local override for this tool only. `nx_doctor` reports the requested `nx_language`. No Windows or NX language preferences are written. Install from the new source tree to a fresh integration directory and point your client to the new configuration.

## Watch a build

Add `-Live` to the install command below on a logged-in Windows desktop with .NET Framework 4.x and Python Tk. Double-click `前台自动编程.cmd` to select a trusted local part or run the usual CLI. NX opens a separate copy, displays the stock and operation tree, changes camera direction, generates each path and uses native replay. Do not interact with that instance. The foreground simulation copy does not request embedded CGM drawing previews. Keep the original for drawing archival. Wait for independent background regeneration, simulation and verification after the window closes. After replay, NX displays the actual remaining workpiece for each operation. Follow progress via the console or `nx_status`; `display/live.log` records path lengths and removed volumes. This is per-operation stock removal, not continuous motion or machine simulation. Clients cannot enable this option remotely. The new rotated six-flat strategy is limited to a specific combination of axial and radial features. Rounded internal corners remain subject to drawing review.

## Windows quick start

Use PowerShell 7, Python 3.11 x64, and a licensed local NX 12 CAM installation with the standard milling/hole templates and sim01/sim06 libraries. Run from the extracted source directory and keep it in place. Pick a new runtime directory outside the source tree. Adjust both paths below.

```powershell
./bridge/install.ps1 -Client CLI -Directory D:\NXCam -NX 'D:\Program Files\Siemens\NX 12.0'
cd D:\NXCam
# Copy the trusted input into the 收件 subdirectory first.
./program.ps1 'example.prt'
```

Read `交付/<export-job-id>/` for the PRT and Chinese report. The CLI waits for planning, programming, independent simulation, evidence verification and export in order. A timeout does not cancel a running job. Never publish working copies or runtime files.

Instead of `CLI`, use `DeepSeek` for a local DeepSeek Harness patch (`./DeepSeek.ps1 --profile tui`), `WorkBuddy` or `Antigravity` for a single named JSON configuration, or `MCP` for generic stdio. Merge only the `nx12cam` entry. For short-lived clients, leave `./nx12.ps1 worker` running in another terminal. `Doubao` only generates a remote template: it requires an approved authenticated HTTPS deployment and platform validation.

Call `nx_doctor`, then `nx_plan(filename)`, then `nx_program(filename)` if requested. Poll each submitted job with `nx_status(job_id)` until `done`; stop on failure. Pass the **original program ID** to `nx_simulate`, `nx_verify` and `nx_export` in that order, waiting for each new job separately. `nx_analyze` is an optional geometry preview.

Only a limited set of prismatic, indexed and bore features is supported. Stock checks are sampled. `accepted=false` means human review is outstanding. **No G-code, machine control or production approval.** Siemens products, commercial licenses, physical tooling, proprietary geometry and client accounts are not provided. See [NOTICE](NOTICE.md).
