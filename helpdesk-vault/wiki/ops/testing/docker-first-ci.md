---
type: ops
tags: [ops, testing, ci, pytest]
updated: 2026-07-16
status: current
sources: ["Dockerfile"]
---

# Docker-First CI Principle

There is no separate CI script that runs tests; the Dockerfile **builder stage**
runs `python -m pytest -q`, so **image built = tests passed**. A broken test
fails the `docker build`, which fails the pipeline.

See [[wiki/ops/docker-and-ci/dockerfile-builder-stage]].

Part of [[wiki/ops/testing]].
