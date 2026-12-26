"""Terminal smoke test: `python -m app.listen` prints the live transcript. Ctrl+C to stop."""

import time

from .settings import create_session


def main() -> None:
    session = create_session()

    def show(kind: str, data: dict) -> None:
        if kind == "transcript.segment":
            print(f"[{data['speaker']}] {data['text']}", flush=True)
        elif kind == "transcript.removed":
            print("  (the last [YOU] line was an echo of the colleague)", flush=True)
        elif kind in ("component", "state"):
            print(f"  {data}", flush=True)

    session.emit = show
    session.start()
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        session.close()


if __name__ == "__main__":
    main()
