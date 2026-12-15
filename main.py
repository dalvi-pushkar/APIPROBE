"""Launch APIProbe or use its optional command-line workflows."""

import argparse
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys


def default_directory():
    base = Path(os.environ["LOCALAPPDATA"]) if "LOCALAPPDATA" in os.environ else Path.home() / ".local" / "share"
    return base / "APIProbe"


def configure_logging(directory):
    directory.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(directory / "apiprobe.log", maxBytes=512_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    return handler


def parser():
    arguments = argparse.ArgumentParser(description="APIProbe REST workbench")
    arguments.add_argument("--data-dir", type=Path, default=default_directory(), help="override the local data folder")
    commands = arguments.add_subparsers(dest="command")
    request = commands.add_parser("request", help="send a single HTTP request")
    request.add_argument("url")
    request.add_argument("--method", default="GET", choices=("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"))
    request.add_argument("--timeout", default=10, type=float)
    request.add_argument("--json", help="JSON request body")
    benchmark = commands.add_parser("benchmark", help="compare localhost performance")
    benchmark.add_argument("url")
    benchmark.add_argument("--count", default=8, type=int)
    benchmark.add_argument("--workers", default=4, type=int)
    benchmark.add_argument("--mode", choices=("Sequential", "Concurrent", "Comparison"), default="Comparison")
    return arguments


def run_command(args):
    import json

    from api_probe.core.http import execute, request_config
    from api_probe.core.validation import InputError
    if args.command == "request":
        config = request_config(args.method, args.url, args.timeout, body=args.json or "",
                                body_type="JSON" if args.json is not None else "None")
        response = execute(config)
        output = f"HTTP {response.status} {response.reason}  {response.elapsed_ms:.1f} ms  {response.size} bytes"
        print(output)
        body = response.text(256 * 1024)
        if body:
            print(body.encode(sys.stdout.encoding or "utf-8", errors="backslashreplace").decode(sys.stdout.encoding or "utf-8"))
        return 0 if response.success else 1
    from api_probe.core.benchmark import is_local, prepare_benchmark, run_benchmark
    if not is_local(args.url):
        raise InputError("The command-line benchmark supports loopback endpoints only.")
    prepared = prepare_benchmark(request_config("GET", args.url), {}, args.count, args.workers, args.mode)
    report = run_benchmark(*prepared)
    print(json.dumps(report, indent=2))
    return 0


def main(argv=None):
    args = parser().parse_args(argv)
    from api_probe.core.validation import ProbeError
    handler = None
    try:
        handler = configure_logging(args.data_dir)
        if args.command:
            return run_command(args)
        import tkinter as tk
        from api_probe.storage import Store
        from api_probe.ui.main import MainWindow
        root = tk.Tk()
        MainWindow(root, Store(args.data_dir))
        root.mainloop()
        return 0
    except (ProbeError, OSError) as error:
        print(f"APIProbe: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    finally:
        if handler:
            logging.getLogger().removeHandler(handler)
            handler.close()


if __name__ == "__main__":
    raise SystemExit(main())
