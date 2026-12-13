"""把内存里的时间序列定期写到 run/ 下，服务重启后读回来，曲线和归因用的逐进程历史就不会每次重启都清空。

每个序列一个 JSON 文件，先写临时文件再改名，写到一半断电也不会留下坏文件。读回时丢掉超过保留时长的点。
"""
import json
import os
import threading
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
RUN = os.path.join(ROOT, "run")
_series = []        # (文件名, deque, lock, 每个点的时间戳怎么取, 保留秒数)


def register(name, dq, lock, ts_of, keep_seconds, cols=None):
    """登记一个序列，并立刻从文件读回上次保存的点。在序列开始写入之前调用。

    cols 是每个点各列的名字（点是定长数组时给）。代码改过列以后，旧文件的列对不上，整份丢掉。
    """
    _series.append((name, dq, lock, ts_of, keep_seconds, cols))
    try:
        with open(os.path.join(RUN, name)) as f:
            saved = json.load(f)
        if saved.get("cols") != cols:
            return
        rows = saved["rows"]
    except (OSError, ValueError, AttributeError, KeyError):
        return
    cut = time.time() - keep_seconds
    with lock:
        dq.extend(r for r in rows if ts_of(r) >= cut)


def save_all():
    os.makedirs(RUN, exist_ok=True)
    for name, dq, lock, _, _, cols in _series:
        with lock:
            rows = list(dq)
        path = os.path.join(RUN, name)
        try:
            with open(path + ".tmp", "w") as f:
                json.dump({"cols": cols, "rows": rows}, f, separators=(",", ":"))
            os.replace(path + ".tmp", path)
        except OSError:
            pass


def start(every=60):
    def loop():
        while True:
            time.sleep(every)
            save_all()
    threading.Thread(target=loop, daemon=True).start()
