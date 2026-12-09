#!/usr/bin/env bash
set -euo pipefail

# Give tests and their children a disposable home and no inherited secrets.
test_home="$(mktemp -d)"
trap 'rm -rf -- "$test_home"' EXIT
test_env=(env -i "HOME=$test_home" "PATH=$PATH" "TMPDIR=${TMPDIR:-/tmp}"
  "LANG=C.UTF-8" FRIDAY_TEST_MODE=1 PYTHON_DOTENV_DISABLED=1
  PYTHONDONTWRITEBYTECODE=1)

case "$(uname -s)" in
  Darwin)
    /usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' "${test_env[@]}" "$@"
    ;;
  Linux)
    sudo -n unshare --net --setgid "$(id -g)" --setuid "$(id -u)" -- "${test_env[@]}" "$@"
    ;;
  *)
    printf '%s\n' 'No network isolation backend for this platform.' >&2
    exit 1
    ;;
esac
