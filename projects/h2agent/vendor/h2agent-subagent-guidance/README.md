# h2agent-subagent-guidance (first-party host plugin)

This is h2agent-original code (Apache-2.0, author Schear.kai), not an upstream
dependency. It is copied from this directory into a DSH profile's node_modules
by the h2agent profile initialization.

- Package version: 0.1.0, private ESM.
- Purpose: register the host-scoped system prompt section
  "h2agent:subagent-routing" with the delegation routing guidance for the
  dsh-sdk independent-process subagent provider.
- Why host-scoped: each DSH agent preset can install its own persona plugin with
  a scoped suffix, which shadows the root system-prompt personaSuffix. A
  host-scoped section is visible to the root/parent session without changing
  child tool availability.
- Files: package.json, lib/index.js. No third-party code or assets.
