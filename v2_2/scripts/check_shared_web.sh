#!/usr/bin/env bash
# Start the seven shared components with disposable state on an internal bridge.
set -euo pipefail
version=${1:?pass the date tag}
[[ $version =~ ^[0-9]{8}$ ]]
registry=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["registry"])' \
  "$(dirname "$0")/../docs/releases/$version.json")
net="shared-web-$$"
containers=()
cleanup() {
  if (( ${#containers[@]} )); then docker rm -f "${containers[@]}" >/dev/null; fi
  docker network rm "$net" >/dev/null
}
docker network create --internal "$net" >/dev/null
trap cleanup EXIT
for name in teamchat-backend mailhub-backend vaultbank-backend teamchat-frontend mailhub-frontend vaultbank-frontend calendar; do
  image="$registry/$name:$version"
  docker pull --quiet --platform linux/amd64 "$image"
  docker run -d --pull never --name "$net-$name" --network "$net" --network-alias "$name" \
    -e TEAMCHAT_INTEGRATION_KEY=smoke -e MAILHUB_OPERATOR_KEY=smoke -e BANK_OPERATOR_KEY=smoke \
    -e STATE_STORAGE_DIR=/tmp "$image" >/dev/null
  containers+=("$net-$name")
done
for name in "${containers[@]}"; do
  for retry in {1..40}; do
    status=$(docker inspect -f '{{if .State.Running}}{{.State.Health.Status}}{{else}}exited{{end}}' "$name")
    [[ $status == starting ]] || break
    sleep 2
  done
  echo "$name $status"
  [[ $status == healthy ]] || exit 1
done
