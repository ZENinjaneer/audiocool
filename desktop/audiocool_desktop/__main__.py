"""Starts AudioCool Desktop: ``python -m audiocool_desktop [--port 8765] [--library DIR]``."""

from __future__ import annotations

import argparse
import errno
import logging
import os
import signal
import socket
import sys
from pathlib import Path



def port_free(host: str, port: int) -> bool:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
            return True
        except OSError as e:
            if e.errno in (errno.EADDRINUSE, errno.EACCES):
                return False
            raise


def banner(version: str, port: int, host: str, lan: list[str], token: str, library: Path, gpu: str | None, model: str,
           summaries: str | None, live: str | None, https: bool = False, remote_ui: bool = False, self_signed: bool = False,
           signin: str | None = None, pairing: bool = True) -> str:
    """What the server prints when it starts: where it is, and what it is open to. ``signin``
    describes sign-in through a provider, when that is on; ``pairing`` False says that no phone
    is paired (--no-pairing), and then nothing is printed for a phone: no address, no code."""
    scheme = "https" if https else "http"
    everywhere = host in ("0.0.0.0", "::")
    line = "─" * 64
    out = ["", line, f"  AudioCool Desktop {version}", line]
    out.append(f"  Web UI (this computer):   {scheme}://localhost:{port}/")
    if remote_ui:
        for ip in lan if everywhere else [host]:
            out.append(f"  Web UI (other machines):  {scheme}://{ip}:{port}/")
    if everywhere and pairing:
        for ip in lan:
            out.append(f"  Phone URL (same Wi-Fi):   {scheme}://{ip}:{port}")
        if not lan:
            out.append("  Phone URL:                none: no LAN address found (is Wi-Fi/Ethernet connected?)")
    else:
        out.append(f"  Listening on:             {scheme}://{host}:{port}" + ("" if everywhere else " (LAN access needs --host 0.0.0.0)"))
    if signin:
        out.append(f"  Sign-in:                  {signin}")
    if not pairing:
        out.append("  Pairing:                  off: no phone is paired, and the phone API is refused")
    elif signin:
        out.append("  Pairing code:             not taken while sign-in is on")
    else:
        out.append(f"  Pairing code:             {token}")
    out.append(f"  Library:                  {library}")
    out.append(f"  GPU:                      {gpu + ' (CUDA)' if gpu else 'none found; transcribing on the CPU'}")
    out.append(f"  Default model:            {model}")
    out.append(f"  Live text (recording):    {live or 'off'}")
    out.append(f"  {'Summaries for the phone:' if pairing else 'Summaries:':<26}{summaries + ' (ready)' if summaries else 'off (Settings › Summaries)'}")
    out.append(line)
    if remote_ui and not signin:
        out += [
            "  WARNING: --remote-ui is on, and the web UI has NO LOGIN.",
            f"  Anyone who can reach port {port} on this machine can read, play, change and",
            "  delete every recording and transcript in the library, and record into it.",
            "  Use it only on a network where that is acceptable, or use an SSH tunnel",
            '  instead (docs/desktop/hosting.md, "Through an SSH tunnel").',
        ]
        if not https:
            out += [
                "  Without HTTPS, browsers on other machines refuse the microphone, so the",
                "  Record page only records on this computer (or through an SSH tunnel).",
            ]
        out.append(line)
    if self_signed:
        out += [
            "  HTTPS with a self-signed certificate: a browser warns the first time and has",
            "  to be told to go on." + (" The phone app does not accept such a certificate, so" if pairing else ""),
            *(["  the phone can't pair with this server while it runs like this."] if pairing else []),
            line,
        ]
    out.append("  Ctrl+C stops." if signin or not pairing else "  Pair the phone from the Pair page of the web UI (QR code). Ctrl+C stops.")
    out += [line, ""]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    from .config import DEFAULT_PORT, app_home

    p = argparse.ArgumentParser(prog="audiocool-desktop", description=__doc__)
    p.add_argument("--host", default=os.environ.get("AUDIOCOOL_HOST", "0.0.0.0"), help="address to listen on (default 0.0.0.0, i.e. the LAN)")
    p.add_argument("--port", type=int, default=int(os.environ.get("AUDIOCOOL_PORT", DEFAULT_PORT)), help="port (default 8765; the phone expects 8765)")
    p.add_argument("--library", default=os.environ.get("AUDIOCOOL_LIBRARY"), help="library folder for this run (default: the saved setting, initially ~/AudioCool Library)")
    p.add_argument("--home", default=None, help="settings folder (default ~/.config/audiocool-desktop or $AUDIOCOOL_HOME)")
    p.add_argument("--no-prefetch", action="store_true", help="don't download the default model at startup")
    p.add_argument("--no-pairing", action="store_true",
                   help="pair no phone: no Pair page or pairing code, and the phone API (/api/v1) refused "
                        "(also AUDIOCOOL_PAIRING=off; agents are as before)")
    p.add_argument("--log-level", default=os.environ.get("AUDIOCOOL_LOG", "info"))
    hosting = p.add_argument_group("hosting it on a server (see docs/desktop/hosting.md; all of it off by default)")
    hosting.add_argument("--remote-ui", action="store_true", default=os.environ.get("AUDIOCOOL_REMOTE_UI", "").lower() in ("1", "true", "yes", "on"),
                         help="serve the web UI to other machines too. It has NO LOGIN: anyone who can reach the port "
                              "can read, change and delete the library")
    hosting.add_argument("--allow-host", action="append", default=[], metavar="NAME",
                         help="with --remote-ui: another name this server is opened by (repeatable); its own name and addresses are known")
    hosting.add_argument("--https-cert", metavar="FILE", help="serve over HTTPS with this certificate (PEM); browsers need HTTPS for the microphone")
    hosting.add_argument("--https-key", metavar="FILE", help="the private key (PEM) of --https-cert")
    hosting.add_argument("--https-self-signed", action="store_true",
                         help="serve over HTTPS with a certificate made by the openssl command and kept in the settings folder")
    args = p.parse_args(argv)
    if bool(args.https_cert) != bool(args.https_key):
        p.error("--https-cert and --https-key go together")
    if args.https_cert and args.https_self_signed:
        p.error("give a certificate (--https-cert, --https-key) or have one made (--https-self-signed), not both")
    for given in (args.https_cert, args.https_key):
        if given and not Path(given).expanduser().is_file():
            p.error(f"{given} doesn't exist")

    logging.basicConfig(level=args.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    for noisy in ("httpx", "huggingface_hub", "urllib3", "filelock"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    # Pairing with a phone: on unless --no-pairing or AUDIOCOOL_PAIRING says off. A word the
    # setting doesn't know stops the server, as one meant to have pairing off mustn't start with it on.
    from .server import pairing_setting

    try:
        pairing = pairing_setting(os.environ.get("AUDIOCOOL_PAIRING")) and not args.no_pairing
    except ValueError as e:
        print(f"\nAUDIOCOOL_PAIRING: {e} (on, or off to pair no phone)", file=sys.stderr)
        return 2

    # Sign-in through a provider (auth.py), when the deployment's environment asks for it: settings
    # that are there but wrong stop the server, so that it never starts without the login it was meant to have.
    verifier = signin = None
    if any(name.startswith("AUDIOCOOL_OIDC_") for name in os.environ):
        try:
            from . import auth
        except ImportError as e:
            print(f"\nSign-in through a provider needs PyJWT and cryptography (desktop/requirements.txt): {e}", file=sys.stderr)
            return 2
        try:
            settings = auth.Settings.from_env()
        except auth.SettingsError as e:
            print(f"\nCan't sign people in: {e}", file=sys.stderr)
            return 2
        if settings is not None:
            verifier = auth.Verifier(settings)
            signin = f"{settings.issuer} (users {settings.users_group}" + (f", admins {settings.admins_group})" if settings.admins_group else ")")
            why = verifier.ready()
            if why is not None:  # it may come up later; until then, nobody gets in (/readyz says so)
                logging.getLogger("audiocool_desktop.auth").warning("Nobody can sign in yet: %s", why)

    # Teams kept in the provider's groups (teams.py), only with sign-in: settings that are there
    # but wrong stop the server too.
    teams = None
    if any(name.startswith("AUDIOCOOL_TEAMS_") for name in os.environ):
        if verifier is None:
            print("\nTeams (AUDIOCOOL_TEAMS_*) need sign-in through a provider (AUDIOCOOL_OIDC_*)", file=sys.stderr)
            return 2
        from . import teams as team_groups

        try:
            team_settings = team_groups.Settings.from_env(os.environ, verifier.settings)
        except auth.SettingsError as e:
            print(f"\nCan't keep teams: {e}", file=sys.stderr)
            return 2
        teams = team_groups.Teams(team_settings)
        teams.audit_soon()  # a warning in the log for each group outside the parent with roles the client could hand out
        signin += f"; teams under {team_settings.parent}"

    # Sign-up (signups.py): people who signed up at the provider wait in a group of their own
    # until an admin lets them in, through the teams client. Settings that are there but wrong, or
    # without sign-in or teams, stop the server too.
    signup_settings = None
    if any(name.startswith("AUDIOCOOL_SIGNUP_") for name in os.environ):
        if verifier is None or teams is None:
            print("\nSign-up (AUDIOCOOL_SIGNUP_*) needs sign-in through a provider (AUDIOCOOL_OIDC_*) and the teams client "
                  "(AUDIOCOOL_TEAMS_*), through which an admin lets people in", file=sys.stderr)
            return 2
        from . import signups as sign_up

        try:
            signup_settings = sign_up.Settings.from_env(os.environ, verifier.settings, teams.settings)
        except auth.SettingsError as e:
            print(f"\nCan't take sign-ups: {e}", file=sys.stderr)
            return 2
        signin += f"; sign-ups wait in {signup_settings.group}"

    # Behind a proxy, with sign-in: the proxies whose X-Forwarded-For is believed (for throttling
    # wrong codes by where they really come from), the address the Pair page gives, where the
    # page's Sign out goes, and how long a person's codes work after a browser sign-in.
    trusted_proxies, public_address = os.environ.get("AUDIOCOOL_TRUSTED_PROXIES", ""), os.environ.get("AUDIOCOOL_PUBLIC_URL")
    signout, lapse = os.environ.get("AUDIOCOOL_SIGNOUT_URL"), None
    if verifier is not None:
        from .server import fixed_address, signout_address, trusted_networks
        from .spaces import lapse_days

        for name, check in (("AUDIOCOOL_TRUSTED_PROXIES", trusted_networks), ("AUDIOCOOL_PUBLIC_URL", fixed_address),
                            ("AUDIOCOOL_SIGNOUT_URL", signout_address), ("AUDIOCOOL_TOKENS_LAPSE_DAYS", lapse_days)):
            try:
                check(os.environ.get(name, "") if name == "AUDIOCOOL_TRUSTED_PROXIES" else os.environ.get(name))
            except ValueError as e:
                print(f"\n{name}: {e}", file=sys.stderr)
                return 2
        lapse = lapse_days(os.environ.get("AUDIOCOOL_TOKENS_LAPSE_DAYS"))

    if not port_free(args.host, args.port):
        print(f"\nPort {args.port} is already in use by another program.", file=sys.stderr)
        print(f"Stop it (see: ss -ltnp 'sport = :{args.port}'), or run on another port with --port.", file=sys.stderr)
        if args.port == DEFAULT_PORT:
            print("Note: the phone app connects to port 8765.", file=sys.stderr)
        return 2

    # HTTPS, when asked for: with the certificate that was given, or one made here (tls.py).
    cert = key = None
    if args.https_cert:
        cert, key = Path(args.https_cert).expanduser(), Path(args.https_key).expanduser()
    elif args.https_self_signed:
        from . import netinfo, tls

        names = [os.uname().nodename, socket.getfqdn(), "localhost", "127.0.0.1", *netinfo.lan_addresses(), *args.allow_host]
        if args.host not in ("0.0.0.0", "::"):
            names.append(args.host)
        try:
            cert, key = tls.self_signed((Path(args.home).expanduser() if args.home else app_home()) / "tls", names)
        except tls.TlsError as e:
            print(f"\nCan't serve over HTTPS: {e}", file=sys.stderr)
            return 2

    from . import __version__, gpuhold, models_cache, netinfo
    from .app import App
    from .config import Config
    from .engines import Registry, default_specs
    from .server import create_app

    config = Config(Path(args.home).expanduser() if args.home else None, library=args.library)
    # Signed in, the glossary is each person's: their job gives it to the engine (App._glossary),
    # and an engine is made with none.
    registry = Registry(default_specs(glossary=(lambda: config.glossary) if verifier is None else None,
                                      pandemonium_python=config.pandemonium_python, hybrid_pythons=config.hybrid_pythons))
    # Only the models that are there to run are offered: those on the models volume, or in this
    # server's own cache, and the default model where the server fetches it (models_cache.Installed).
    registry.there = models_cache.Installed()
    if registry.wait_for_room:
        logging.getLogger("audiocool_desktop.gpus").info(
            "No model is loaded on a GPU without room for it: what wants one waits for a GPU to have room (AUDIOCOOL_GPU_WAIT_FOR_ROOM)")
    # One GPU's memory kept for this server, where the setting says so (AUDIOCOOL_GPU_HOLD): the log
    # says which, or why none is held. It never stops the server from starting.
    gpuhold.start()
    # Signed in, the server's own library is nobody's: each space picks up its own streams.
    app = App(config, registry, start_worker=verifier is None, recover_streams=verifier is None)
    signups = None
    if verifier is not None:
        # Everybody's space is opened before the worker starts, so that the jobs queued in each
        # (and the streams it had going) carry on in it (spaces.py).
        from .spaces import Spaces

        everybody = Spaces.of_app(app)
        app.jobs.start()
        if signup_settings is not None:
            # (Who was turned away is kept in the settings folder, beside the spaces.)
            signups = sign_up.Signups(signup_settings, teams, everybody, config.home)
    default = registry.get(registry.default_id)
    logging.getLogger("audiocool_desktop.engines").info("Models on offer, from %s: %s", registry.there.describe(),
                                                        ", ".join(registry.offered) or "none")
    if not args.no_prefetch and default is not None:
        models_cache.prefetch_in_background(default.repos)

    summaries = app.summaries.status()
    live = app.streams.live
    print(banner(
        __version__, args.port, args.host, netinfo.lan_addresses(), config.token, config.library, registry.gpu_name,
        registry.name_of(registry.default_id), summaries["model"] if summaries["state"] == "ready" else None,
        f"{live.name} ({'GPU' if live.device == 'cuda' else 'CPU'})" if live else None,
        https=cert is not None, remote_ui=args.remote_ui, self_signed=args.https_self_signed, signin=signin, pairing=pairing,
    ), flush=True)

    import uvicorn

    # uvicorn shuts down on SIGTERM, then raises it again: as an exit, so app.close() below still runs
    # (and stops the summary model's server, which would otherwise keep its GPU memory).
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        served = create_app(app, port=args.port, remote_ui=args.remote_ui, hosts=args.allow_host, https=cert is not None,
                            certificate=cert if args.https_self_signed else None, verifier=verifier, pairing=pairing,
                            **({"trusted_proxies": trusted_proxies, "public_address": public_address, "signout": signout,
                                "tokens_lapse_days": lapse, "teams": teams, "signups": signups} if verifier is not None else {}))
        if teams is not None:
            from .spaces import Spaces

            # The empty libraries of teams that went while the server was down, or at the provider
            # itself, go as it starts (and each time an admin lists the libraries).
            Spaces.of_app(app).drop_gone_teams_soon()
        uvicorn.run(
            served,
            host=args.host, port=args.port, log_level="warning", access_log=False,
            # Signed in, what a proxy says of where a request came from is believed only as
            # AUDIOCOOL_TRUSTED_PROXIES says (server.py), not as uvicorn would on its own.
            proxy_headers=verifier is None,
            ssl_certfile=str(cert) if cert else None, ssl_keyfile=str(key) if key else None,
        )
    finally:
        app.close()
        gpuhold.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
