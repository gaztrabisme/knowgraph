"""Explicit loopback launcher. Does not provision Access, DNS or a tunnel."""

import argparse
import multiprocessing
from pathlib import Path
import secrets
import socket
import threading

import uvicorn

from .access_gateway import create_app, load_policy


def server(app, port):
    return uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            proxy_headers=False,
            access_log=False,
            ws="none",
            log_level="error",
        )
    )


def upstream(sock, secret, owner):
    from .goose import local_only

    local_only()
    from .web import create_app as web

    app = web(port=8788, gateway_secret=secret, gateway_owner=owner)
    server(app, 8788).run(sockets=[sock])


def run(config):
    secret = secrets.token_hex(32)
    policy = load_policy(config)
    app = create_app(config, gateway_secret=secret, startup_policy=policy)
    entry = server(app, 8790)
    # Reserve both ports before handing the private socket to the separate,
    # offline study process. Keep both descriptors until shutdown.
    with socket.socket() as internal, socket.socket() as external:
        internal.bind(("127.0.0.1", 8788))
        external.bind(("127.0.0.1", 8790))
        process = multiprocessing.get_context("spawn").Process(
            target=upstream, args=(internal, secret, policy.owner), daemon=True
        )
        process.start()

        def watch():
            process.join()
            entry.should_exit = True

        monitor = threading.Thread(target=watch, daemon=True)
        monitor.start()
        try:
            entry.run(sockets=[external])
        finally:
            if process.is_alive():
                process.terminate()
            monitor.join(10)
            if monitor.is_alive():
                process.kill()
                monitor.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enable-loopback", action="store_true", required=True)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    try:
        run(args.config.expanduser().absolute())
    except Exception:
        parser.exit(1, "Private policy or loopback startup failed.\n")


if __name__ == "__main__":
    main()
