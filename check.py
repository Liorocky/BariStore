"""Publish only reviewed origins that answer two independent metadata requests."""
import concurrent.futures
import json
import os
import http.client
from pathlib import Path
import re
import time
import urllib.request

STOCK = ("<MacBookPro13,2> <macOS;13.1;22C65>", "<MacBookPro15,1> <Mac OS X;10.15.2;19C57>")


class Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def check(origin):
    previous = None
    for attempt in range(2):
        start = time.monotonic()
        request = urllib.request.Request(origin + "/v3/client_info", headers={
            "Cache-Control": "no-cache", "Accept-Encoding": "identity"})
        # Match BariStore's fresh requests. Some hosts block urllib's default user agent.
        opener = urllib.request.build_opener(Direct())
        opener.addheaders = []
        try:
            with opener.open(request, timeout=8) as response:
                data = response.read(8193)
                if response.status != 200 or len(data) > 8192 or response.headers.get("Content-Encoding", "identity") != "identity":
                    raise ValueError()
                if time.monotonic() - start > 8:
                    raise TimeoutError()
                obj = json.loads(data)
                info, agent = obj["client_info"], obj["user_agent"]
                if not (isinstance(info, str) and isinstance(agent, str) and
                        info.isascii() and info.isprintable() and agent.isascii() and agent.isprintable()
                        and 0 < len(agent.strip()) <= 512 and len(info) <= 512
                        and ("<Mac OS X;" in info or "Windows" in info or "<macOS;" in info)
                        and "com.apple.AuthKit/" in info and not info.strip().startswith(STOCK)
                        and "<Android;" not in info):
                    raise ValueError()
                if previous is not None and previous != (info, agent):
                    print(origin, "inconsistent v3 metadata")
                    return None
                previous = (info, agent)
        except (OSError, ValueError, KeyError, TypeError, RecursionError, http.client.HTTPException) as error:
            print(origin, attempt + 1, type(error).__name__, getattr(error, "code", ""))
            return None
        print(origin, attempt + 1, round(time.monotonic() - start, 2), "s")
        if not attempt:
            time.sleep(1)
    return origin


def main():
    origins = json.loads(Path("candidates.json").read_text())
    if not (1 <= len(origins) <= 32 and len(set(origins)) == len(origins) and all(
            re.fullmatch(r"https://(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,63}", url) for url in origins)):
        raise ValueError("Invalid candidate list")
    with concurrent.futures.ThreadPoolExecutor(5) as workers:
        passed = list(filter(None, workers.map(check, origins)))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            print("Two consistent metadata responses from %d/%d servers. Apple sign-in and saved identities are untested."
                  % (len(passed), len(origins)), file=summary)
            for url in origins:
                print("- %s %s" % ("Pass" if url in passed else "Excluded", url), file=summary)
    if not passed:
        raise SystemExit("No servers passed. Keeping the last dated snapshot.")
    snapshot = {"schema": 1, "checked_at": int(time.time()), "servers": passed}
    Path("servers.json").write_text(json.dumps(snapshot, indent=2) + "\n")


if __name__ == "__main__":
    main()
