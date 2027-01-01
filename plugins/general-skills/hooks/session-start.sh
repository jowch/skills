#!/usr/bin/env bash
# Claude Code leaves "model" out of the input with `claude -p` and after /clear. The
# guidance is printed then too, because its first line limits it to Claude Opus 5.
input=$(cat)
if [[ ! $input =~ \"model\"[[:space:]]*: ]] ||
  [[ $input =~ \"model\"[[:space:]]*:[[:space:]]*\"[^\"]*claude-opus-5([^-0-9]|-v|-[0-9]{8}) ]]; then
  cat "$(dirname "$0")/opus-5-writing.md"
fi
