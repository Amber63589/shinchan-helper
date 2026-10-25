"""Separate fixed-mode entry point for the ninja wheel helper."""
from share_app import HelperApp, main


class NinjaApp(HelperApp):
    def __init__(self, root, *, enable_logging=True):
        super().__init__(root, enable_logging=enable_logging, mode='ninja')


if __name__ == '__main__':
    raise SystemExit(main(mode='ninja'))
