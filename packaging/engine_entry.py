"""PyInstaller entrypoint for the Thorio Verity local engine."""

from verity_engine.bridge import main


if __name__ == "__main__":
    raise SystemExit(main())
