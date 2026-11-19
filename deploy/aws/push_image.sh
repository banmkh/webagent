#!/usr/bin/env bash
# Build + test the runtime image HERE (the pytest builder stage is the CI gate), ship it to the
# EC2 host, sync code/config, and restart the stack there without building.
#   SSH_KEY=~/.ssh/key.pem HOST=ubuntu@1.2.3.4 bash deploy/aws/push_image.sh
set -euo pipefail
: "${SSH_KEY:?set SSH_KEY}" "${HOST:?set HOST}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
TAG="$(git -C "$ROOT" rev-parse --short HEAD)"
SSH=(ssh -i "$SSH_KEY" -o ConnectTimeout=30 "$HOST")

docker build --target runtime -t "webagent-copilot:$TAG" -t webagent-copilot:latest "$ROOT"
git -C "$ROOT" archive HEAD | "${SSH[@]}" 'mkdir -p ~/webagent && tar -x -C ~/webagent'
docker save "webagent-copilot:$TAG" | gzip -1 | "${SSH[@]}" "gunzip | sudo docker load && sudo docker tag webagent-copilot:$TAG webagent-copilot:latest"
"${SSH[@]}" "cd ~/webagent/deploy/aws && grep -q '^IMAGE_TAG=' .env.prod && sed -i 's/^IMAGE_TAG=.*/IMAGE_TAG=$TAG/' .env.prod || echo 'IMAGE_TAG=$TAG' >> .env.prod; NO_BUILD=1 sudo -E bash deploy.sh"
