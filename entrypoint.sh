#!/usr/bin/env sh
set -eu

# GITHUB_EVENT_PATH gives us the pull_request payload GitHub Actions checks
# out for us; pull the base sha, head sha, and PR number from it so the user
# doesn't have to wire them up manually in their workflow.
if [ -f "${GITHUB_EVENT_PATH:-}" ]; then
  BASE_SHA="${DOCSENTINEL_BASE_SHA:-$(python3 -c "import json,os,sys; d=json.load(open(os.environ['GITHUB_EVENT_PATH'])); print(d.get('pull_request',{}).get('base',{}).get('sha',''))")}"
  HEAD_SHA="$(python3 -c "import json,os,sys; d=json.load(open(os.environ['GITHUB_EVENT_PATH'])); print(d.get('pull_request',{}).get('head',{}).get('sha',''))")"
  PR_NUMBER="$(python3 -c "import json,os,sys; d=json.load(open(os.environ['GITHUB_EVENT_PATH'])); print(d.get('pull_request',{}).get('number',''))")"
else
  BASE_SHA="${DOCSENTINEL_BASE_SHA:-}"
  HEAD_SHA="HEAD"
  PR_NUMBER=""
fi

export DOCSENTINEL_BASE_SHA="$BASE_SHA"
export DOCSENTINEL_HEAD_SHA="$HEAD_SHA"
export DOCSENTINEL_PR_NUMBER="$PR_NUMBER"

exec python3 -m docsentinel.main
