# SPDX-License-Identifier: GPL-3.0-or-later
import sys


def main():
    from .ui.app import App
    return App().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
