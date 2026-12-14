"""按颜色采集饮料盒。默认预览，--live 才启动实机跟随和录制。"""
import argparse
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("color", choices=("y", "r", "b", "retake"), help="y 黄，r 红，b 蓝，retake 三色补录")
    parser.add_argument("--live", action="store_true", help="启动主从跟随，按回车开始或保存")
    parser.add_argument("--rounds", type=int, choices=(1, 5, 10, 15),
                        help="每种布局累计录制条数，默认 10，已封存的自动跳过")
    parser.add_argument("--start-at", type=int, metavar="N", help="手动指定本颜色起点，忽略已有进度")
    args = parser.parse_args()
    command = ["bash", str(Path(__file__).resolve().with_suffix(".sh")), args.color]
    if args.live:
        command.append("--live")
    if args.color == "retake":
        if args.rounds is not None or args.start_at is not None:
            parser.error("补录按清单自动续录，不使用 --rounds 或 --start-at")
    else:
        command.extend(["--rounds", str(args.rounds or 10)])
    if args.start_at is not None:
        command.extend(["--start-at", str(args.start_at)])
    os.execvp("bash", command)


if __name__ == "__main__":
    main()
