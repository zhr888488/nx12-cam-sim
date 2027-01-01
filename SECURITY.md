# Security & privacy

- Process only trusted PRT files on a dedicated, licensed Windows account. The inbox, queue and export directory form one trust domain. They are not a sandbox or a multi-user authorization system.
- Prefer stdio or the CLI. HTTP is opt-in, loopback only, with a secret provided by the operator. Never expose the listening port directly. Remote access requires an authenticated, access-controlled HTTPS proxy. Do not commit actual tokens or generated configuration.
- A remote model may receive filenames, dimensions, toolpaths metadata and checksums. Use only the CLI when such data must stay local. Keep the complete runtime directory outside version control. Do not put models or logs in issues.
- Report sensitive issues privately to the maintainer via GitHub private vulnerability reporting if enabled; otherwise request a private channel without sharing technical details. Do not use generated parts for machine operation.
