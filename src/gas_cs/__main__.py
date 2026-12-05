"""支持 python -m gas_cs 的入口。"""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
