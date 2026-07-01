#!/usr/bin/env bash
# Claude Code status line – two-line layout matching screenshot
# Input: JSON blob on stdin

input=$(cat)

# ---------- extract fields (python3, no jq dependency) ----------
# Emits six TAB-separated values in a fixed order.
fields=$(printf '%s' "$input" | python3 -c '
import json, sys
try:
    d = json.loads(sys.stdin.read() or "{}")
except Exception:
    d = {}
ws = d.get("workspace") or {}
cw = d.get("context_window") or {}
mdl = d.get("model") or {}
up = cw.get("used_percentage")
# Use US (\x1f) so adjacent empty fields are not collapsed by bash read+IFS
sys.stdout.write("\x1f".join([
    mdl.get("id") or "",
    ws.get("current_dir") or d.get("cwd") or "",
    ws.get("project_dir") or "",
    d.get("transcript_path") or "",
    "" if up in (None, "") else str(up),
    ws.get("git_worktree") or "",
]))
')
IFS=$'\x1f' read -r model_id cwd project_dir transcript used_pct git_worktree <<< "$fields"

# ---------- model short name ----------
if echo "$model_id" | grep -qi "opus"; then
  model_label="Opus"
elif echo "$model_id" | grep -qi "haiku"; then
  model_label="Haiku"
else
  model_label="Sonnet"
fi

# ---------- project basename ----------
if [ -n "$project_dir" ]; then
  proj_name=$(basename "$project_dir")
elif [ -n "$cwd" ]; then
  proj_name=$(basename "$cwd")
else
  proj_name="?"
fi

# ---------- git branch ----------
# Prefer worktree name from JSON, fall back to git
if [ -n "$git_worktree" ]; then
  branch="$git_worktree"
else
  branch=""
  if [ -n "$cwd" ] && [ -d "$cwd" ]; then
    branch=$(GIT_OPTIONAL_LOCKS=0 git -C "$cwd" symbolic-ref --short HEAD 2>/dev/null)
    if [ -z "$branch" ]; then
      branch=$(GIT_OPTIONAL_LOCKS=0 git -C "$cwd" rev-parse --short HEAD 2>/dev/null)
    fi
  fi
fi

# ---------- context bar ----------
# 10-cell bar: filled cells = green block, remaining = dotted
bar=""
if [ -n "$used_pct" ]; then
  filled=$(echo "$used_pct" | awk '{printf "%d", ($1/100)*10 + 0.5}')
  [ "$filled" -gt 10 ] && filled=10
  empty=$((10 - filled))
  green_block=$(printf '\033[32m')
  green_dots=$(printf '\033[32m')
  reset=$(printf '\033[0m')
  bar_str=""
  for i in $(seq 1 $filled); do bar_str="${bar_str}█"; done
  for i in $(seq 1 $empty);  do bar_str="${bar_str}░"; done
  bar="${green_block}${bar_str}${reset}"
  pct_str="${used_pct%.*}%"
else
  bar="░░░░░░░░░░"
  pct_str="?%"
fi

# ---------- session elapsed ----------
elapsed=""
if [ -n "$transcript" ] && [ -f "$transcript" ]; then
  start_ts=$(stat -c %Y "$transcript" 2>/dev/null || stat -f %m "$transcript" 2>/dev/null)
  now_ts=$(date +%s)
  if [ -n "$start_ts" ]; then
    diff=$(( now_ts - start_ts ))
    mins=$(( diff / 60 ))
    secs=$(( diff % 60 ))
    elapsed="${mins}m ${secs}s"
  fi
fi

# ---------- colors ----------
yellow=$(printf '\033[33m')
green=$(printf '\033[32m')
reset=$(printf '\033[0m')
bold_green=$(printf '\033[01;32m')
bold_blue=$(printf '\033[01;34m')

# ---------- PS1-style user@host:cwd ----------
_whoami=$(whoami 2>/dev/null || echo "?")
_host=$(hostname -s 2>/dev/null || echo "?")
_raw_cwd=${cwd:-$(pwd)}
# Replace $HOME prefix with ~
_home=${HOME:-/root}
case "$_raw_cwd" in
  "$_home"*)  _display_cwd="~${_raw_cwd#"$_home"}" ;;
  *)          _display_cwd="$_raw_cwd" ;;
esac
ps1_line="${bold_green}${_whoami}@${_host}${reset}:${bold_blue}${_display_cwd}${reset}"

# ---------- line 1 ----------
line1="${yellow}[${model_label}]${reset}  📁 ${proj_name}"
if [ -n "$branch" ]; then
  line1="${line1}  |  🌿 ${branch}"
fi

# ---------- line 2 ----------
line2="${bar} ${green}${pct_str}${reset}"
if [ -n "$elapsed" ]; then
  line2="${line2}  |  🕐 ${elapsed}"
fi

printf '%b\n%b\n%b\n' "$ps1_line" "$line1" "$line2"
