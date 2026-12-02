// Build-time constant (vite.config.ts `define`): the default WebAgent backend origin.
declare const __WEBAGENT_DEFAULT_BACKEND__: string
// Bench build only: origins the bench drives (bench/origins.json); [] in production.
declare const __WEBAGENT_BENCH_ORIGINS__: string[]
// This build's version, baked into the code (the manifest on disk may already be a newer one).
declare const __WEBAGENT_VERSION__: string
