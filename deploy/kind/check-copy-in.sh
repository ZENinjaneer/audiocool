#!/usr/bin/env bash
# Checks moving a single-user library in on the kind cluster made by up.sh: a made-up one (two
# meetings with nothing in them, a pairing code and an agent token) is moved into ada's space by
# copy-in.sh, with the chart's copy-in Job; then ada has its meetings and grace hasn't, neither
# has its pairing code, and the Job, its script and NetworkPolicy and the packed library are gone
# again.
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
require_cluster
# ada's subject at the test realm (realm.json gives her a fixed id).
ADA_SUBJECT=0f8fad5b-d9cb-469f-a165-70867728950e

made="$(mktemp -d "${TMPDIR:-/tmp}/audiocool-copy-in-XXXXXX")"
trap 'rm -rf "$made"' EXIT
ids="$(python3 -I "$KIND_DIR/check.py" --make-library "$made")"
"$KIND_DIR/copy-in.sh" --subject "$ADA_SUBJECT" --username ada --from-home "$made/home" --from-library "$made/library"

say "What ada and grace have now"
copied=()
for id in $ids; do copied+=(--copied "$id"); done
failed=0
python3 -I "$KIND_DIR/check.py" --state "$STATE" --app "http://$APP_HOST:$APP_PORT" --issuer "$ISSUER" "${copied[@]}" || failed=1
left="$(k -n "$NAMESPACE" get job,configmap,networkpolicy -l app.kubernetes.io/component=copy-in -o name)"
[ -z "$left" ] && echo "ok   the copy-in Job, its script and its NetworkPolicy are gone again" || { echo "FAIL left behind: $left"; failed=1; }
[ ! -e "$STATE/copy-in" ] && echo "ok   the packed library is gone from the state folder" || { echo "FAIL left behind: $STATE/copy-in"; failed=1; }
exit $failed
