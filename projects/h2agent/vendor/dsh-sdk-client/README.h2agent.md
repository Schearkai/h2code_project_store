# @deepseek-ai/dsh-sdk-client (vendored, patched)

- Upstream: https://github.com/deepseek-ai/deepseek-harness (packages/sdk/client)
- Package version: 0.3.0-rc.2 (MIT). Upstream package.json and LICENSE are kept intact.
- License: LICENSE in this directory; project copy at
  THIRD_PARTY_LICENSES/DeepSeek-Harness-SDK-Client-MIT.txt.
- Vendored files: package.json, LICENSE, lib/index.js. Local patch date: 2026-12-23.
- Patched file hash (SHA-256): lib/index.js
  b3d4516110312cf77e2ab7d2bf9d7b3132051e7eb67109710ed089bb164e5dbb.

## Local modification

lib/index.js is patched for the h2agent external-process subagent provider
(@deepseek-ai/dsh-subagent-dsh-sdk). H2agent starts provider children with the
Python SDK's bundled runtime (the packaged SEA runtime or, in development, a
Node runtime) instead of letting the SDK derive a JS CLI entrypoint from
process.execPath:

1. h2agent puts the runtime launch argv in the lane environment variable
   H2AGENT_DSH_RUNTIME_LAUNCH (JSON list, from
   deepseek_harness_runtime.resolve_bundled_launch_args()).
2. h2agentRuntimeLaunch() parses that env var and supplies its command + args.
3. The installedDshNodeLaunch() fast path returns early when the env var is set,
   so the SDK does not try to locate @deepseek-ai/dsh through the current
   Node/process.execPath.
4. When the env var is absent, existing upstream behavior remains.

Only the launch selection changes; the JSON-RPC session protocol is unchanged.
The provider/DSH host profile supplies its own @deepseek-ai/dsh and peer packages;
h2agent copies this package (plus h2agent-subagent-guidance) into the profile's
node_modules for the provider and does not reinstall the full Node dependency tree.
