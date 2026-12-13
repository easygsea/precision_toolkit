#!/usr/bin/env bash
# Commit subjects start with "#<issue>", and "#" is Git's default comment character.
# When a message is written in an editor, Git drops the subject as a comment only after
# the commit-msg hooks have checked it, so check here that Git will keep it.
set -euo pipefail

cleanup="$(git config --get commit.cleanup || true)"
case "${cleanup}" in
scissors | whitespace | verbatim) exit 0 ;;
esac

# core.commentChar and core.commentString name the same setting; the last one wins.
comment="$(git config --get-regexp '^core\.comment(char|string)$' | tail -n 1 |
  cut -d ' ' -f 2- || true)"
if [[ -n "${comment}" && "${comment}" != "#" && "${comment}" != "auto" ]]; then
  exit 0
fi

cat >&2 <<'MESSAGE'
Git reads a commit subject that starts with "#<issue>" as a comment and drops it when
the message is written in an editor. Set another comment character once per clone:

    git config core.commentChar ';'
MESSAGE
exit 1
