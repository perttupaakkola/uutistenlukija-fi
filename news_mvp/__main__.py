import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from .controller import ingest, load_config, single_tick, tick
from .editorial import ROOT
from .intake import collect
from .site import atomic_write, render_site
from .store import database


RELEASE_COMMANDS = ("live-tick", "site-refresh")


def clean_release_environment(argv, environ):
    """Environment to restart a release command with, or None when it is already clean.

    23 Dec 2026: a site refresh started from an agent shell inherited PYTHONPATH pointing
    at another Python's packages. Pillow could not load, the renderer only warned, and the
    live site went out without its phone-sized pictures. A release must not depend on the
    shell it was started from.
    """
    if "PYTHONPATH" not in environ or not any(name in argv for name in RELEASE_COMMANDS):
        return None
    return {key: value for key, value in environ.items() if key != "PYTHONPATH"}


def refuse_edit_folder_release(state_dir, root=ROOT):
    """After the release-lane switch only the released copy may publish.

    The old documented command, run from the edit folder, would put untested code on the live
    site and hold every article behind it. The marker sits beside the real state folder, so
    tests and rehearsals with their own state are unaffected.
    """
    marker = Path(state_dir).resolve().parent / "uutistenlukija-releases" / "lane-on"
    if marker.exists() and not (Path(root) / ".release.json").is_file():
        raise ValueError("Releases go through ship_change.sh; the edit folder no longer publishes")


def require_image_library():
    """A manual refresh may wait; never ship a silently degraded site."""
    try:
        from PIL import _imaging  # noqa: F401
    except ImportError as error:
        raise ValueError(f"Pillow is unavailable, refusing to release without resized pictures: {error}")


def main():
    parser = argparse.ArgumentParser(description="Fresh news MVP — local private workflow")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "ingest", "discover", "collect", "tick", "live-tick", "render", "status", "stop",
                 "requeue-failed", "revise-manuscript", "site-refresh"):
        p = sub.add_parser(name)
        p.add_argument("--config", type=Path, required=True)
        if name == "ingest":
            p.add_argument("packet", type=Path)
        if name == "collect":
            p.add_argument("recipe", type=Path)
            p.add_argument("--revise-rejected", action="store_true", help="Explicit evidence amendment; retain saved draft and archive prior rejection")
        if name == "requeue-failed":
            p.add_argument("--job", help="Requeue one exact failed publication; default all failed")
        if name == "revise-manuscript":
            p.add_argument("--job", required=True, help="Exact rejected job ID")
            p.add_argument("manuscript", type=Path,
                           help="Operator-supported JSON manuscript (text and citations only)")
    p = sub.add_parser("demo", help="Run a clearly labelled fabricated local example, no model/network")
    p.add_argument("--output", type=Path, default=Path(".demo"))
    args = parser.parse_args()
    try:
        if args.command == "demo":
            root = args.output.resolve()
            root.mkdir(parents=True, exist_ok=True)
            config_path = root / "config.json"
            # Refuse to overwrite an existing operator configuration.
            if not config_path.exists():
                atomic_write(config_path, json.dumps({"enabled": True, "backend": "fixture",
                                                      "state_dir": "state", "output_dir": "site"}))
            config = load_config(config_path)
            if config["backend"] != "fixture":
                raise ValueError("Demo requires a dedicated fixture configuration")
            packet = json.loads((ROOT / "fixtures/source-packet.json").read_text())
            # Fixture clock is explicitly synthetic/current; never a real source timestamp.
            for source in packet["sources"]:
                source["published_at"] = datetime.now(timezone.utc).isoformat()
            admission = ingest(config, packet)
            result = {"fixture": True, "admission": admission, "tick": tick(config_path),
                      "private_site": str(config["output_dir"] / "index.html")}
        elif args.command == "stop":
            config = json.loads(args.config.read_text())
            config["enabled"] = False
            atomic_write(args.config, json.dumps(config, indent=2) + "\n")
            result = {"status": "stopped"}
        else:
            config = load_config(args.config)
            if args.command in RELEASE_COMMANDS:
                refuse_edit_folder_release(config["state_dir"])
            if args.command == "discover":
                from .discovery import discover
                result = {"recipes": discover(config), "publication_authorized": False}
            elif args.command == "collect":
                if config["backend"] != "hermes":
                    raise ValueError("Real source collection requires a live configuration, never fixture mode")
                packet, receipt = collect(json.loads(args.recipe.read_text()), config["state_dir"])
                if args.revise_rejected:
                    from .intake import revise_rejected
                    admission = revise_rejected(config, packet)
                else:
                    admission = ingest(config, packet)
                result = {"intake": receipt, "admission": admission}
            elif args.command == "ingest":
                result = ingest(config, json.loads(args.packet.read_text()))
            elif args.command == "revise-manuscript":
                from .intake import revise_manuscript
                result = revise_manuscript(config, args.job,
                                           json.loads(args.manuscript.read_text(encoding="utf-8")))
            elif args.command == "live-tick":
                from .live import live_tick
                result = live_tick(args.config)
            elif args.command == "tick":
                result = tick(args.config)
            elif args.command == "requeue-failed":
                from .publish import requeue_failed
                with single_tick(config["state_dir"]) as locked:
                    if not locked:
                        raise ValueError("Another tick is running; retry shortly")
                    result = requeue_failed(config, getattr(args, "job", None))
            elif args.command == "site-refresh":
                from .frontpage import refresh_if_enabled as refresh_frontpage
                from .publish import (site_refresh, set_deadline, PreparationDeferred,
                                      SITE_REFRESH_BUDGET_SECONDS)
                require_image_library()
                with single_tick(config["state_dir"]) as locked:
                    if not locked:
                        raise ValueError("Another tick is running; retry shortly")
                    set_deadline(time.monotonic() + SITE_REFRESH_BUDGET_SECONDS)
                    try:
                        refresh_frontpage(config)
                        from .junavahti import refresh as refresh_junavahti
                        refresh_junavahti(config["state_dir"])
                        result = site_refresh(config, args.config)
                    except PreparationDeferred as error:
                        result = {"status": "preparation_continues", "reason": str(error)}
                    finally:
                        set_deadline(None)
            elif args.command == "render":
                with single_tick(config["state_dir"]) as locked:
                    if not locked:
                        raise ValueError("Another tick is running")
                    snapshot = None
                    if config['backend'] != 'fixture':
                        from .frontpage import load as load_frontpage, refresh_if_enabled as refresh_frontpage
                        refresh_frontpage(config)
                        if config.get("frontpage_snapshots") is True:
                            snapshot = load_frontpage(config["state_dir"])
                        from .junavahti import refresh as refresh_junavahti
                        refresh_junavahti(config["state_dir"])
                    with database(config["state_dir"]) as store:
                        result = {"articles": render_site(store, config["output_dir"], config["state_dir"],
                                                          snapshot=snapshot)}
            else:
                with database(config["state_dir"]) as store:
                    result = {"jobs": store.status()}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError) as error:
        parser.exit(1, f"{type(error).__name__}: {error}\n")


if __name__ == "__main__":
    _clean = clean_release_environment(sys.argv[1:], os.environ)
    if _clean is not None:
        os.execve(sys.executable, [sys.executable, "-B", "-m", "news_mvp", *sys.argv[1:]], _clean)
    main()
