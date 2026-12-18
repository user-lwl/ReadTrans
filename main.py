# -*- coding: utf-8 -*-
"""
ReadTrans 启动脚本（源码运行与 PyInstaller 打包入口）。

作者：user-lwl
主页：https://www.user-lwl.cn/
GitHub：https://github.com/user-lwl
版权：ReadTrans ©2026 by user-lwl
"""

import sys

from readtrans.app import run

if __name__ == "__main__":
    sys.exit(run())
