import argparse
import json
import sys

from .engine import Config, backtest, demo_bars, export_result, load_csv, save_bars, target_projection


def main():
    parser = argparse.ArgumentParser(description="期货量化研究平台：回测、风控、收益目标测算")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("gui", help="启动中文桌面界面（默认）")
    demo = commands.add_parser("demo", help="生成合成演示行情 CSV")
    demo.add_argument("--output", required=True)
    run = commands.add_parser("backtest", help="运行 CSV 行情回测；未指定 CSV 时使用合成演示数据")
    run.add_argument("--csv")
    run.add_argument("--output", help="导出 summary.json、trades.csv、equity.csv 到指定目录")
    for key, value in vars(Config()).items():
        run.add_argument("--" + key.replace("_", "-"), type=type(value), default=value)
    goal = commands.add_parser("target", help="计算达到目标净利润所需的复合年化收益")
    goal.add_argument("--capital", type=float, default=200000)
    goal.add_argument("--profit", type=float, default=1000000)
    goal.add_argument("--years", type=float, default=5)
    args = parser.parse_args()
    try:
        if args.command in (None, "gui"):
            from .gui import main as gui_main
            gui_main()
        elif args.command == "demo":
            save_bars(demo_bars(), args.output)
            print(f"已生成合成演示行情：{args.output}")
        elif args.command == "target":
            print(json.dumps(target_projection(args.capital, args.profit, args.years), ensure_ascii=False, indent=2))
        elif args.command == "backtest":
            cfg = Config(**{key: getattr(args, key) for key in vars(Config())})
            result = backtest(load_csv(args.csv) if args.csv else demo_bars(), cfg)
            print("数据来源：" + (args.csv or "合成演示行情（非真实行情）"))
            print(json.dumps(result.metrics, ensure_ascii=False, indent=2, allow_nan=False))
            if args.output:
                export_result(result, args.output)
                print(f"结果已导出：{args.output}")
    except (ValueError, OSError, OverflowError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
