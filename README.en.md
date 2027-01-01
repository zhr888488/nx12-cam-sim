# NX12 CAM Sim · v0.1.0-beta.1

[中文说明](README.md) · [Client setup](bridge/README.md) · [Verification](docs/validation.md)

Generate a separate, editable NX12 CAM part and a review report from a supported, unprogrammed metric PRT. No Codex installation, model key, agent team or external HTTP service is required by the local engine. Choose **one** client or run the CLI alone.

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
