"""Private, one-shot metadata check run by the operator."""
import argparse
import json
import subprocess
import sys

from app.media import cookie_copy
from app.source import canonical_url, summarize


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--permission-confirmed", required=True, action="store_true")
    args = parser.parse_args()
    try:
        url = canonical_url(args.url)
        with cookie_copy() as cookies:
            cookie_args = ["--cookies", cookies] if cookies else []
            result = subprocess.run(
                [sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-plugin-dirs",
                 "--no-playlist", "--no-cache-dir", "--socket-timeout", "15",
                 "--retries", "1", "--dump-single-json", *cookie_args, "--", url],
                capture_output=True, text=True, timeout=90,
            )
        if result.returncode:
            print(result.stderr.strip()[-2000:] or "YouTube metadata lookup failed.", file=sys.stderr)
            return 1
        print(json.dumps(summarize(json.loads(result.stdout), url), ensure_ascii=False, indent=2))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except subprocess.TimeoutExpired:
        print("YouTube metadata lookup exceeded 90 seconds.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
