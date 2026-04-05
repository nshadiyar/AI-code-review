#!/usr/bin/env bash
set -euo pipefail

GITLAB_URL=""
GITLAB_TOKEN=""
REPO_NAME=""
BRANCH=""
REPO_DIR=""
PROMPT_FILE=""
OUTPUT_FILE=""
CLAUDE_COMMAND=""
CLAUDE_MODEL=""
CLAUDE_EXTRA_ARGS=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --gitlab-url) GITLAB_URL="$2"; shift 2 ;;
    --gitlab-token) GITLAB_TOKEN="$2"; shift 2 ;;
    --repo-name) REPO_NAME="$2"; shift 2 ;;
    --branch) BRANCH="$2"; shift 2 ;;
    --repo-dir) REPO_DIR="$2"; shift 2 ;;
    --prompt-file) PROMPT_FILE="$2"; shift 2 ;;
    --output-file) OUTPUT_FILE="$2"; shift 2 ;;
    --claude-command) CLAUDE_COMMAND="$2"; shift 2 ;;
    --claude-model) CLAUDE_MODEL="$2"; shift 2 ;;
    --claude-extra-args) CLAUDE_EXTRA_ARGS="$2"; shift 2 ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 1
      ;;
  esac
done

required_values=(
  "$GITLAB_URL"
  "$GITLAB_TOKEN"
  "$REPO_NAME"
  "$BRANCH"
  "$REPO_DIR"
  "$PROMPT_FILE"
  "$OUTPUT_FILE"
  "$CLAUDE_COMMAND"
  "$CLAUDE_MODEL"
)

for value in "${required_values[@]}"; do
  if [[ -z "$value" ]]; then
    echo "Missing required arguments." >&2
    exit 1
  fi
done

build_clone_url() {
  local base_url="$1"
  local token="$2"
  local repo_name="$3"

  base_url="${base_url%/}"
  if [[ ! "$base_url" =~ ^https?:// ]]; then
    base_url="https://$base_url"
  fi

  local scheme host path rest
  scheme="${base_url%%://*}"
  rest="${base_url#*://}"
  host="${rest%%/*}"
  path="${rest#*/}"

  if [[ "$rest" == "$host" ]]; then
    path=""
  else
    path="/$path"
  fi

  echo "${scheme}://oauth2:${token}@${host}${path}/${repo_name}.git"
}

invoke_git() {
  local working_dir="$1"
  shift
  (cd "$working_dir" && git "$@")
}

read_claude_markdown() {
  local raw_output="$1"
  local result
  local temp_file

  temp_file="$(mktemp)"
  trap 'rm -f "$temp_file"' RETURN
  printf '%s' "$raw_output" > "$temp_file"

  if result="$(python3 - "$temp_file" <<'PY'
import json
import sys

with open(sys.argv[1], "r", encoding="utf-8") as fh:
    raw = fh.read()

try:
    payload = json.loads(raw)
except json.JSONDecodeError:
    sys.stdout.write(raw.strip())
    raise SystemExit(0)

if payload.get("is_error"):
    raise SystemExit(payload.get("result") or "Claude CLI returned an error")

result = payload.get("result")
if not result:
    raise SystemExit("Claude CLI JSON output does not contain a result field.")

sys.stdout.write(result)
PY
)"; then
    printf '%s' "$result"
  else
    exit 1
  fi
}

REPO_DIR="$(realpath -m "$REPO_DIR")"
PROMPT_FILE="$(realpath -m "$PROMPT_FILE")"
OUTPUT_FILE="$(realpath -m "$OUTPUT_FILE")"
CLONE_URL="$(build_clone_url "$GITLAB_URL" "$GITLAB_TOKEN" "$REPO_NAME")"

mkdir -p "$(dirname "$REPO_DIR")"

if [[ -d "$REPO_DIR/.git" ]]; then
  invoke_git "$REPO_DIR" fetch --prune origin
  if ! invoke_git "$REPO_DIR" checkout "$BRANCH"; then
    invoke_git "$REPO_DIR" checkout -B "$BRANCH" "origin/$BRANCH"
  fi
  invoke_git "$REPO_DIR" pull --ff-only origin "$BRANCH"
else
  invoke_git "$(dirname "$REPO_DIR")" clone --branch "$BRANCH" --single-branch "$CLONE_URL" "$REPO_DIR"
fi

mkdir -p "$(dirname "$OUTPUT_FILE")"
prompt_contents="$(cat "$PROMPT_FILE")"

claude_args=(
  -p
  --output-format json
  --model "$CLAUDE_MODEL"
  --dangerously-skip-permissions
)

if [[ -n "${CLAUDE_EXTRA_ARGS// }" ]]; then
  read -r -a extra_args <<< "$CLAUDE_EXTRA_ARGS"
  claude_args+=("${extra_args[@]}")
fi

raw_claude_output="$(cd "$REPO_DIR" && printf '%s' "$prompt_contents" | "$CLAUDE_COMMAND" "${claude_args[@]}")"
markdown_output="$(read_claude_markdown "$raw_claude_output")"

printf '%s' "$markdown_output" > "$OUTPUT_FILE"
printf '%s\n' "$OUTPUT_FILE"
