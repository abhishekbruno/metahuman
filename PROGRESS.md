# MetaHuman bridge progress

Updated 2026-12-08 on Windows x64 with Unreal Engine 5.8.4.

| ARC | Status | Changes | Runtime evidence | Tests | Blockers | Commit |
| --- | --- | --- | --- | --- | --- | --- |
| 02.1 | PARTIAL | Existing line-scoped test suppression confirmed. Fixed doctor output on Windows legacy consoles. | Standalone stdio handshake and status call completed. | Baseline GitHub CI, CodeQL and Security & Hygiene Scan passed at e91ad33. Local regression suite, Ruff, Bandit and archetype SHA-256 check passed. | Actual Codex model tool invocation and dependency audit remain unverified. Runtime package declares zero dependencies. | e91ad33 and this update |
| 03 | PARTIAL | Parse UE 5.8 native toolset lists. Reject RPC results without matching IDs and bypass proxies. | Verified the UE 5.8.4 listener bound to IPv4 loopback. Native MCP initialized and listed toolsets. Native plugin queries reported MetaHumanCharacter and MetaHumanGenerator disabled. The connection reset during the class-filtered asset query, after which the editor processes were absent. | Catalog regression tests cover native markdown and error responses. | Core Data absent. Dedicated project and a successful live MetaHuman asset query pending. | This update |
| 04 | BLOCKED | Creation, assembly and persistence pending. | Pending | Pending | Requires active native MetaHuman tools and authorized mutations in a dedicated test project. | Pending |
| 05 | BLOCKED | Appearance editing pending. | Pending | Pending | Requires native tool registration and generated test characters. | Pending |
| 06 | BLOCKED | Rig and animation verification pending. | Pending | Pending | Requires assembled test character. | Pending |
| 07 | BLOCKED | Native optimization and export pending. | Pending | Pending | Requires assembled test character and supported engine operations. | Pending |
| 08 | BLOCKED | Authoring and recovery pipeline pending. | Pending | Pending | Requires verified native operation contracts. | Pending |
| 09 | BLOCKED | End-to-end certification pending. | Pending | Pending | Dependent on genuine creation, customization, assembly and persistence. | Pending |
| 10 | BLOCKED | Release candidate pending. Existing installer and doctor remain available. | Pending | Pending | Runtime certification pending. | Pending |

Historical audit reports document personal paths in earlier commits. Published history was preserved. The existing editor, bridge and Codex registration settings were preserved.

Resume by installing **MetaHuman Creator Core Data** for UE 5.8.4 using Epic Games Launcher → Library → engine tile → Options → MetaHuman Creator Core Data → Apply. Close open projects before installing. In a dedicated test project, enable MetaHuman Creator and MetaHumanGenerator, restart, and verify the project identity and native toolset registration before querying MetaHuman assets. This requires authorization for installation and project or asset changes.

[Epic's MetaHuman Creator setup instructions](https://dev.epicgames.com/documentation/metahuman/getting-started-with-metahuman-creator-in-unreal-engine?lang=en-US)
