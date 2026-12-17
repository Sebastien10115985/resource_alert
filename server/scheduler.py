# -*- coding: utf-8 -*-
"""定时调度：一个常驻进程，两个 job 在同一时刻并发触发。

- 07:30 标的库：调 run_daily.py --only-listings（只采标的，跳过招标段）
- 07:30 招标信息：调 run_bidding.py（独立采招标，写缓存）
两者由同一时刻触发，各占线程池一个 worker 线程、各自起独立 Python 进程，
并行执行、互不阻塞（数据独立：独立表/采集器/API/Tab）。

手动一次性跑两者（统一入口）：python run_daily.py（不带 --only-listings）。
优雅关闭：Ctrl+C 时 shutdown(wait=True) 会等正在跑的采集 done 再退出。
- Linux 服务器：系统 cron，见 README。
- 跨平台/本地：APScheduler 常驻进程（python scheduler.py）——只需拉起这一个进程。
- WorkBuddy 定时任务：配两条命令（run_daily.py --only-listings / run_bidding.py）。
"""
import subprocess
import sys
import os
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

ROOT = os.path.dirname(os.path.abspath(__file__))


def daily_job():
    print("[scheduler] 触发标的库采集（07:30 并发）", flush=True)
    subprocess.run(
        [sys.executable, os.path.join(ROOT, "run_daily.py"), "--only-listings"],
        cwd=ROOT,
    )


def bidding_job():
    print("[scheduler] 触发招标信息采集（07:30 并发）", flush=True)
    subprocess.run([sys.executable, os.path.join(ROOT, "run_bidding.py")], cwd=ROOT)


def main():
    sched = BlockingScheduler(timezone="Asia/Shanghai")
    # 两个 job 同一时刻触发：各占一个 worker 线程并行跑（线程池默认 10 worker）
    sched.add_job(daily_job, CronTrigger(hour=7, minute=30), id="daily", replace_existing=True)
    sched.add_job(bidding_job, CronTrigger(hour=7, minute=30), id="bidding", replace_existing=True)
    print("[scheduler] 已启动：每日 07:30 标的 + 招标并发执行（一个进程两个 job，Ctrl+C 优雅退出）")
    try:
        sched.start()
    except KeyboardInterrupt:
        # 要等：等正在跑的采集完成再退出，避免采集中途被腰斩
        print("\n[scheduler] 收到退出信号，等待正在执行的采集完成（wait=True）...", flush=True)
        sched.shutdown(wait=True)
        print("[scheduler] 已安全退出", flush=True)


if __name__ == "__main__":
    main()
