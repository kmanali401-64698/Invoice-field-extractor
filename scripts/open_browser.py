"""Open the upload page in the browser once the service is ready.

Started in the background by start.ps1 (and start.sh on Windows). Uvicorn
prints the address it listens on, http://0.0.0.0:8000, which is "all network
interfaces" and cannot be opened in a browser; the page itself is at
http://localhost:8000. This waits until /health answers, then opens that.

Set NO_BROWSER=1 to skip it.
"""

import os
import time
import urllib.request
import webbrowser

PAGE = "http://localhost:8000"
HEALTH = "http://127.0.0.1:8000/health"


def main(wait_seconds: float = 120) -> bool:
    if os.environ.get("NO_BROWSER"):
        return False
    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(HEALTH, timeout=1) as response:
                if response.status == 200:
                    webbrowser.open(PAGE)
                    return True
        except OSError:
            time.sleep(0.5)
    return False


if __name__ == "__main__":
    main()
