#!/usr/bin/env bash
# Makes and looks after the logins of the kind cluster's realm, as Keycloak's own administrator
# (its password is the state folder's keycloak-admin), through Keycloak's published port:
#
#   deploy/kind/login.sh add NAME [--admin] [--out FILE]   a login for a person, in the users group
#                                      (and the admins', with --admin), with a one-time password
#   deploy/kind/login.sh reset NAME [--out FILE]   a new one-time password
#   deploy/kind/login.sh off NAME...   switches logins off (and ends their sessions at Keycloak)
#   deploy/kind/login.sh on NAME...    and on again
#   deploy/kind/login.sh list          each login's username, id (its subject), on or off, admin,
#                                      locked out or not
#   deploy/kind/login.sh unlock NAME...   lets a login locked out by wrong passwords in again at once
#   deploy/kind/login.sh guard         the realm's brute-force detection on (up.sh runs it in a kept
#                                      instance: a login is locked out for a while, never for good,
#                                      after repeated wrong passwords, at Keycloak's default thresholds)
#   deploy/kind/login.sh remember      a Remember me box on the realm's sign-in page (up.sh runs it
#                                      on every run): ticked, a sign-in lasts through 12 hours away
#                                      and 7 days at most; unticked, 30 minutes and 10 hours
#   deploy/kind/login.sh signup [--domains D,...]   sign-up's settings in the realm (up.sh runs it on
#                                      every run): people sign up on the sign-in page with an address
#                                      at a domain the realm takes, and wait in /audiocool-signups
#                                      until an admin lets them in (Settings › People in AudioCool)
#   deploy/kind/login.sh domains [add|remove|set D...]   the domains it takes sign-ups at, said or
#                                      changed at once (AudioCool needn't start again); none: nobody
#                                      can sign up
#   deploy/kind/login.sh look          AudioCool's look on the realm's sign-in pages (up.sh runs it on
#                                      every run): the login theme audiocool, and AudioCool where
#                                      Keycloak would show the realm's name
#   deploy/kind/login.sh teams         the realm's teams as realm.json has them: the parent group,
#                                      AudioCool's client for Keycloak's admin API and its
#                                      permissions (up.sh runs it in a kept instance, whose database
#                                      may be older than them)
#   deploy/kind/login.sh rename --from OLD   the realm called OLD given the realm's name ($REALM),
#                                      all in it kept but its issuer (rename-realm.sh runs it, with
#                                      the server and the proxy stopped, and moves the spaces too)
#
# The one-time password goes to FILE (by default $STATE/logins/NAME.password), a file only its
# owner can read, and nowhere else: never a program's argument, never printed or logged. Hand it
# to the person by a way of your own; at their first sign-in Keycloak has them set a password of
# their own and give their name and email. Switched off, a login can't sign in; its phone's
# pairing code and agent token in AudioCool lapse in time (the chart's app.tokensLapseDays), or at
# once where an admin resets them in AudioCool's admin settings. The checks' invented people (ada,
# grace, mallory) are switched off and on the same way: check.sh and check-copy-in.sh need them on.
#
# Meant for a kept instance (up.sh with AUDIOCOOL_KIND_KEEP), whose Keycloak keeps its data: on a
# test cluster a login made here lasts only until Keycloak's pod starts again.
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
require_cluster
resolve_keep || exit 1
[ -n "$KEEP" ] || echo "(The cluster $CLUSTER keeps no Keycloak data: what is done here lasts until Keycloak's pod starts again.)" >&2
exec python3 -I "$KIND_DIR/login.py" --state "$STATE" --keycloak "http://$KEYCLOAK_HOST:$KEYCLOAK_PORT" --realm "$REALM" "$@"
