"""
War3 游戏异步引擎 (单文件)

设计目标:
    不依赖 asyncio 事件循环，纯自制协程调度器。
    tick() 由 Jass MHGameTickEvent 驱动（每 5ms 游戏时间）。
    暂停时 Jass 不回调 tick，游戏时间自然冻结，无需暂停检测。
    提供 trigger_action 装饰器，让 async 函数可以直接注册为 Jass 触发动作。
    所有 Jass 调用都在主线程执行，天然安全。

Example::

    from async_engine import engine, sleep, create_task

    async def my_logic():
        await sleep(3.0)
        cj.DisplayTextToPlayer(...)

    # 方式1：手动创建任务
    create_task(my_logic())

    # 方式2：作为触发器动作（推荐）
    @engine.trigger_action(name="OnEsc")
    async def on_esc():
        trigger = cj.GetTriggeringTrigger()  # 在首次执行时立即捕获
        await sleep(3.0)
        cj.DestroyTrigger(trigger)

    cj.TriggerAddAction(some_trigger, on_esc)
"""

from __future__ import annotations

import traceback
import heapq
from collections import deque
from enum import Enum, auto
from typing import Any, Callable, Dict, List, Optional, Tuple


# ╔══════════════════════════════════════════════════════════════╗
# ║  协程命令                                                   ║
# ╚══════════════════════════════════════════════════════════════╝

class _Cmd:
    """所有协程命令的基类。"""
    __slots__ = ()

class _SleepCmd(_Cmd):
    """让协程休眠指定游戏时间的命令。

    Attributes:
        duration: 休眠时长（秒）。
    """
    __slots__ = ('duration',)
    def __init__(self, d: float):
        self.duration = d

class _NextTickCmd(_Cmd):
    """让协程等待到下一帧的命令。"""
    __slots__ = ()

class _WaitEventCmd(_Cmd):
    """让协程等待命名事件触发的命令。

    Attributes:
        name: 事件名称。
    """
    __slots__ = ('name',)
    def __init__(self, name: str):
        self.name = name

class _WaitCondCmd(_Cmd):
    """让协程等待谓词为真的命令。

    Attributes:
        fn: 每 tick 调用的条件函数，返回 True 时唤醒协程。
    """
    __slots__ = ('fn',)
    def __init__(self, fn: Callable[[], bool]):
        self.fn = fn

class _WaitTaskCmd(_Cmd):
    """让协程等待另一个任务完成的命令。

    Attributes:
        handle: 被等待的任务句柄。
    """
    __slots__ = ('handle',)
    def __init__(self, handle: TaskHandle):
        self.handle = handle


# ╔══════════════════════════════════════════════════════════════╗
# ║  Awaitable —— 让命令可以被 await                            ║
# ╚══════════════════════════════════════════════════════════════╝

class _Aw:
    """将命令包装为可 await 的对象。

    Attributes:
        _c: 内部持有的命令对象。
    """
    __slots__ = ('_c',)
    def __init__(self, c: _Cmd):
        self._c = c
    def __await__(self):
        return (yield self._c)


# ╔══════════════════════════════════════════════════════════════╗
# ║  用户 API                                                   ║
# ╚══════════════════════════════════════════════════════════════╝

def TriggerSleepAction(duration: float) -> _Aw:
    """等待指定游戏时间（秒），与 JASS TriggerSleepAction 语义一致。

    Args:
        duration: 等待时长（秒），负值视为 0。

    Returns:
        可被 await 的等待对象。

    Example::

        await TriggerSleepAction(2.5)
    """
    return _Aw(_SleepCmd(max(0.0, duration)))


def sleep(duration: float) -> _Aw:
    """等待指定游戏时间（秒）。

    Args:
        duration: 等待时长（秒），负值视为 0。

    Returns:
        可被 await 的等待对象。

    Example::

        await sleep(2.5)
    """
    return _Aw(_SleepCmd(max(0.0, duration)))


def next_tick() -> _Aw:
    """等待下一帧后继续执行。

    Returns:
        可被 await 的等待对象。

    Example::

        await next_tick()
    """
    return _Aw(_NextTickCmd())


def wait_event(event_name: str) -> _Aw:
    """等待命名事件触发，恢复时返回事件数据。

    Args:
        event_name: 事件名称，与 fire_event 中的名称对应。

    Returns:
        可被 await 的等待对象，await 结果为事件数据。

    Example::

        data = await wait_event("unit_death")
    """
    return _Aw(_WaitEventCmd(event_name))


def wait_until(predicate: Callable[[], bool]) -> _Aw:
    """等待条件谓词为真（每 tick 检查一次）。

    Args:
        predicate: 无参可调用对象，返回 True 时协程恢复执行。

    Returns:
        可被 await 的等待对象。

    Example::

        await wait_until(lambda: hp < 100)
    """
    return _Aw(_WaitCondCmd(predicate))


def wait_task(handle: TaskHandle) -> _Aw:
    """等待另一个任务完成，恢复时返回该任务的结果。

    Args:
        handle: 要等待的任务句柄。

    Returns:
        可被 await 的等待对象，await 结果为目标任务的返回值。

    Example::

        result = await wait_task(other_handle)
    """
    return _Aw(_WaitTaskCmd(handle))


# ╔══════════════════════════════════════════════════════════════╗
# ║  TaskHandle                                                 ║
# ╚══════════════════════════════════════════════════════════════╝

class TaskState(Enum):
    """任务的生命周期状态。

    Attributes:
        READY: 就绪，等待本轮 tick 执行。
        SLEEPING: 正在计时休眠。
        WAIT_TICK: 等待下一帧。
        WAIT_EVENT: 等待命名事件。
        WAIT_COND: 等待条件为真。
        WAIT_TASK: 等待另一个任务完成。
        DONE: 已正常完成。
        ERROR: 因未捕获异常而终止。
        CANCELLED: 已被取消。
    """
    READY      = auto()
    SLEEPING   = auto()
    WAIT_TICK  = auto()
    WAIT_EVENT = auto()
    WAIT_COND  = auto()
    WAIT_TASK  = auto()
    DONE       = auto()
    ERROR      = auto()
    CANCELLED  = auto()


class TaskHandle:
    """表示一个异步任务的句柄，供外部查询状态、取消任务或注册完成回调。

    Attributes:
        id: 任务唯一 ID。
        name: 任务名称（调试用）。
        state: 当前任务状态。
    """
    __slots__ = (
        'id', 'name', 'state',
        '_result', '_exception', '_cancel_requested', '_done_cbs',
    )

    def __init__(self, tid: int, name: str):
        """初始化任务句柄。

        Args:
            tid: 任务唯一 ID。
            name: 任务名称。
        """
        self.id = tid
        self.name = name
        self.state = TaskState.READY
        self._result: Any = None
        self._exception: Optional[BaseException] = None
        self._cancel_requested = False
        self._done_cbs: List[Callable] = []

    @property
    def done(self) -> bool:
        """任务是否已终止（完成、出错或取消）。"""
        return self.state in (TaskState.DONE, TaskState.ERROR, TaskState.CANCELLED)

    @property
    def result(self) -> Any:
        """任务返回值。若任务出错则重新抛出异常。

        Raises:
            Exception: 任务执行期间抛出的异常。
        """
        if self.state == TaskState.ERROR and self._exception is not None:
            raise self._exception
        return self._result

    @property
    def exception(self) -> Optional[BaseException]:
        """任务执行期间抛出的异常，若无则为 None。"""
        return self._exception

    def cancel(self):
        """请求取消任务。任务将在下次被调度时终止。"""
        if not self.done:
            self._cancel_requested = True

    def add_done_callback(self, cb: Callable[[TaskHandle], None]):
        """注册任务完成时的回调函数。若任务已完成则立即调用。

        Args:
            cb: 接受 TaskHandle 参数的可调用对象。
        """
        if self.done:
            try: cb(self)
            except Exception: pass
        else:
            self._done_cbs.append(cb)

    def _fire(self):
        """触发所有已注册的完成回调并清空列表。"""
        for cb in self._done_cbs:
            try: cb(self)
            except Exception:
                print(f"[Engine] done_callback 异常 [{self.name}]: {traceback.format_exc()}")
        self._done_cbs.clear()

    def __repr__(self):
        return f"<Task '{self.name}' #{self.id} {self.state.name}>"


# ╔══════════════════════════════════════════════════════════════╗
# ║  内部任务记录                                               ║
# ╚══════════════════════════════════════════════════════════════╝

class _Task:
    """引擎内部使用的任务记录，持有协程和调度所需的全部状态。

    Attributes:
        h: 对应的公开句柄。
        coro: 协程对象。
        pri: 优先级，数值越大越先执行。
        born: 任务创建时的游戏时间。
        wake: 休眠到期的游戏时间。
        evt: 等待的事件名称。
        pred: 条件等待的谓词函数。
        dep: 等待完成的目标任务句柄。
        send_val: 下次 send 给协程的值。
    """
    __slots__ = (
        'h', 'coro', 'pri', 'born',
        'wake', 'evt', 'pred', 'dep',
        'send_val', '_seq',
    )
    _counter = 0

    def __init__(self, h: TaskHandle, coro, pri: int, born: float):
        """初始化内部任务记录。

        Args:
            h: 关联的任务句柄。
            coro: 协程对象。
            pri: 调度优先级。
            born: 创建时的游戏时间。
        """
        self.h = h
        self.coro = coro
        self.pri = pri
        self.born = born
        self.wake = 0.0
        self.evt = ""
        self.pred: Optional[Callable] = None
        self.dep: Optional[TaskHandle] = None
        self.send_val: Any = None
        _Task._counter += 1
        self._seq = _Task._counter

    def __lt__(self, other: _Task):
        """用于堆排序：先按唤醒时间，再按优先级，最后按创建顺序。"""
        if self.wake != other.wake:
            return self.wake < other.wake
        if self.pri != other.pri:
            return self.pri > other.pri
        return self._seq < other._seq


# ╔══════════════════════════════════════════════════════════════╗
# ║  引擎                                                      ║
# ╚══════════════════════════════════════════════════════════════╝

class GameAsyncEngine:
    """War3 游戏异步协程调度引擎。

    由外部 tick() 驱动，每次调用推进所有就绪协程。不依赖 asyncio，
    所有调度均在单线程内同步完成，与 Jass 回调天然兼容。

    Attributes:
        tick_interval: 每次 tick 对应的游戏时间增量（秒）。
        game_time: 当前累计游戏时间（秒）。
        stats: 运行统计字典，包含 tick_count、tasks_created 等字段。
    """

    def __init__(self, tick_interval: float = 0.01):
        """初始化引擎。

        Args:
            tick_interval: 每次 tick 推进的游戏时间（秒），默认 10ms（0.01s）。
        """
        self.tick_interval = tick_interval
        self.game_time: float = 0.0
        self._running = False
        self._nid = 0

        # 任务存储
        self._tasks: Dict[int, _Task] = {}

        # 调度队列
        self._ready: deque[_Task] = deque()
        self._sleepers: List[_Task] = []             # min-heap
        self._tick_q: List[_Task] = []               # next tick
        self._evt_q: Dict[str, List[_Task]] = {}     # event waiters
        self._cond_q: List[_Task] = []               # condition waiters
        self._dep_q: Dict[int, List[_Task]] = {}     # task dependency waiters

        # 延迟回调
        self._calls: List[Tuple[float, int, Optional[Callable], tuple, dict]] = []
        self._call_seq = 0

        # 统计
        self.stats: Dict[str, Any] = {
            'tick_count': 0,
            'tasks_created': 0,
            'tasks_completed': 0,
            'tasks_errored': 0,
            'tasks_cancelled': 0,
        }

    # ── 生命周期 ──

    def start(self):
        """启动引擎，重置游戏时间、统计计数并开始接受任务。"""
        self._running = True
        self.game_time = 0.0
        self._nid = 0
        self._call_seq = 0
        for k in self.stats:
            self.stats[k] = 0
        print(f"[Engine] 已启动 (tick={self.tick_interval*1000:.0f}ms)")

    def reset(self):
        """完整复位引擎状态（清空队列、任务、时间与统计计数器）。"""
        self.shutdown()
        self.game_time = 0.0
        self._nid = 0
        self._call_seq = 0
        for k in self.stats:
            self.stats[k] = 0

    def shutdown(self):
        """关闭引擎，取消所有活跃任务并清空所有队列。"""
        if not self._running:
            return
        self._running = False
        for t in list(self._tasks.values()):
            if not t.h.done:
                t.h.state = TaskState.CANCELLED
                t.h._fire()
                t.coro.close()
        self._tasks.clear()
        self._ready.clear()
        self._sleepers.clear()
        self._tick_q.clear()
        self._evt_q.clear()
        self._cond_q.clear()
        self._dep_q.clear()
        self._calls.clear()
        print("[Engine] 已关闭")

    # ── 创建任务 ──

    @property
    def running(self) -> bool:
        """协程调度引擎当前是否处于运行状态（供 bootstrap.py 等统一查询）。"""
        return bool(self._running)

    def create_task(self, coro, name: Optional[str] = None, priority: int = 0) -> TaskHandle:
        """创建并调度一个协程任务。

        若引擎未启动则自动启动。任务将在本轮或下一轮 tick 中开始执行。

        Args:
            coro: 协程对象。
            name: 任务名称，默认使用协程的限定名加 ID。
            priority: 调度优先级，数值越大越先执行，默认为 0。

        Returns:
            关联的 TaskHandle，可用于查询状态或取消任务。
        """
        if not self._running:
            self.start()

        tid = self._nid; self._nid += 1
        if name is None:
            cn = getattr(coro, '__qualname__', None) or getattr(coro, '__name__', 'task')
            name = f"{cn}#{tid}"

        h = TaskHandle(tid, name)
        t = _Task(h, coro, priority, self.game_time)
        self._tasks[tid] = t
        self._ready.append(t)
        self.stats['tasks_created'] += 1
        return h

    # ── 延迟回调 ──

    def schedule_call(self, delay: float, cb: Callable, *args, **kwargs) -> int:
        """在指定延迟后执行回调函数（非协程）。

        Args:
            delay: 延迟时长（秒），负值视为 0。
            cb: 到期时调用的可调用对象。
            *args: 传递给 cb 的位置参数。
            **kwargs: 传递给 cb 的关键字参数。

        Returns:
            回调 ID，可传入 cancel_call 取消。
        """
        cid = self._call_seq; self._call_seq += 1
        heapq.heappush(self._calls, (self.game_time + max(0.0, delay), cid, cb, args, kwargs))
        return cid

    def cancel_call(self, cid: int):
        """取消一个尚未执行的延迟回调。

        Args:
            cid: schedule_call 返回的回调 ID。
        """
        for i, item in enumerate(self._calls):
            if item[1] == cid:
                # 用 tombstone 标记：将 callback 替换为空函数
                self._calls[i] = (item[0], item[1], lambda *a, **k: None, (), {})
                break

    # ── 事件 ──

    def fire_event(self, event_name: str, data: Any = None):
        """触发命名事件，唤醒所有等待该事件的协程。

        Args:
            event_name: 事件名称，与 wait_event 中的名称对应。
            data: 传递给等待协程的数据，await 表达式的返回值。
        """
        waiters = self._evt_q.pop(event_name, [])
        for t in waiters:
            if not t.h.done and not t.h._cancel_requested:
                t.send_val = data
                t.h.state = TaskState.READY
                self._ready.append(t)

    # ── 装饰器 ──

    def trigger_action(self, name: Optional[str] = None, priority: int = 0):
        """装饰器：将 async 函数包装为可直接注册给 TriggerAddAction 的同步回调

        关键特性：协程的第一段代码（到第一个 await 之前）在 Jass 回调上下文中
        **同步执行**，所以 GetTriggeringTrigger() 等上下文函数可以正常使用。

        Usage::
            @engine.trigger_action(name="InitCaption")
            async def init_caption():
                trig = cj.GetTriggeringTrigger()  # ✅ 有效，还在 Jass 回调中
                await sleep(3.0)
                cj.DestroyTrigger(trig)

            cj.TriggerAddAction(some_trigger, init_caption)
        """
        def decorator(fn):
            def wrapper(*args, **kwargs):
                coro = fn(*args, **kwargs)
                tname = name or fn.__name__
                # create_task 会立即将任务加入 ready 队列
                # 但不会立即执行 ——
                # 除非我们在这里主动推进一步（run_first_step）
                h = self.create_task(coro, name=tname, priority=priority)

                # 立即执行第一步，这样第一个 await 之前的代码
                # 在当前 Jass 回调上下文中同步执行
                self._run_first_step(h.id)

                return h
            wrapper.__name__ = fn.__name__
            wrapper.__qualname__ = getattr(fn, '__qualname__', fn.__name__)
            return wrapper
        return decorator

    # ── Tick ──

    def dummy_tick(self):
        """仅供测试用的空 tick"""
        print(f"[Engine] Tick {self.stats['tick_count']} @ {self.game_time:.3f}s, "
              f"Ready={len(self._ready)} Sleepers={len(self._sleepers)} "
              f"Events={sum(len(v) for v in self._evt_q.values())} "
              f"Conds={len(self._cond_q)} Deps={sum(len(v) for v in self._dep_q.values())} "
              f"Calls={len(self._calls)}")
        if not self._running:
            return

        self.game_time += self.tick_interval
        self.stats['tick_count'] += 1

    def tick(self, dt: Optional[float] = None):
        """推进引擎一帧，由 Jass MHGameTickEvent 每 10ms 调用一次。

        按顺序：唤醒到期的 sleep 任务、唤醒 next_tick 任务、
        检查条件等待者、执行到期回调、推进就绪队列。
        """
        if not self._running:
            return

        step = self.tick_interval if dt is None else float(dt)
        self.game_time += step
        self.stats['tick_count'] += 1

        self._wake_sleepers()
        self._wake_tick_q()
        self._check_conds()
        self._run_calls()
        self._run_ready()

    def _wake_sleepers(self):
        """唤醒所有到期的 sleep 任务，从堆中弹出并加入 ready 队列"""
        gt = self.game_time
        while self._sleepers and self._sleepers[0].wake <= gt:
            t = heapq.heappop(self._sleepers)
            if not t.h.done and not t.h._cancel_requested:
                t.h.state = TaskState.READY
                self._ready.append(t)

    def _wake_tick_q(self):
        """唤醒所有等待下一 tick 的任务，清空 tick 队列"""
        if self._tick_q:
            for t in self._tick_q:
                if not t.h.done and not t.h._cancel_requested:
                    t.h.state = TaskState.READY
                    self._ready.append(t)
            self._tick_q.clear()

    def _check_conds(self):
        """逐个检查条件等待者的谓词，满足则唤醒，否则保留到下一 tick"""
        if not self._cond_q:
            return
        keep = []
        for t in self._cond_q:
            if t.h.done or t.h._cancel_requested:
                continue
            try:
                if t.pred and t.pred():
                    t.h.state = TaskState.READY
                    self._ready.append(t)
                    continue
            except Exception as e:
                print(f"[Engine] 条件检查异常 [{t.h.name}]: {traceback.format_exc()}")
            keep.append(t)
        self._cond_q = keep

    def _run_calls(self):
        """执行所有到期的延迟回调，单次最多处理 200 个"""
        gt = self.game_time
        n = 0
        while self._calls and n < 200:
            if self._calls[0][0] > gt:
                break
            _, _, cb, args, kw = heapq.heappop(self._calls)
            if cb is not None:
                try:
                    cb(*args, **kw)
                except Exception as e:
                    print(f"[Engine] 回调异常: {traceback.format_exc()}")
            n += 1

    def _run_ready(self):
        """消费 ready 队列，逐个推进协程，单次最多 2000 步"""
        budget = 2000
        steps = 0
        while self._ready and steps < budget:
            t = self._ready.popleft()
            steps += 1

            if t.h._cancel_requested and not t.h.done:
                t.h.state = TaskState.CANCELLED
                self.stats['tasks_cancelled'] += 1
                self._finalize(t)
                continue

            if t.h.done:
                continue

            self._step(t)

    def _run_first_step(self, task_id: int):
        """立即执行任务的第一步（用于 trigger_action，确保在 Jass 上下文中同步执行）"""
        t = self._tasks.get(task_id)
        if t is None:
            return

        # 从 ready 队列中移除（因为我们现在就要执行它）
        try:
            self._ready.remove(t)
        except ValueError:
            pass

        self._step(t)

    def _step(self, t: _Task):
        """推进协程一步"""
        h = t.h
        h.state = TaskState.READY

        try:
            cmd = t.coro.send(t.send_val)
            t.send_val = None
            self._dispatch(t, cmd)

        except StopIteration as e:
            h.state = TaskState.DONE
            h._result = e.value
            self.stats['tasks_completed'] += 1
            self._finalize(t)

        except Exception as e:
            h.state = TaskState.ERROR
            h._exception = e
            self.stats['tasks_errored'] += 1
            print(f"[Engine] 任务异常 [{h.name}]: {traceback.format_exc()}")
            self._finalize(t)

    def _dispatch(self, t: _Task, cmd):
        """根据协程 yield 出的命令将任务分发到对应的等待队列。

        Args:
            t: 内部任务记录。
            cmd: 协程 yield 出的命令对象。
        """
        h = t.h

        if isinstance(cmd, _SleepCmd):
            if cmd.duration <= 0:
                h.state = TaskState.WAIT_TICK
                self._tick_q.append(t)
            else:
                h.state = TaskState.SLEEPING
                t.wake = self.game_time + cmd.duration
                heapq.heappush(self._sleepers, t)

        elif isinstance(cmd, _NextTickCmd):
            h.state = TaskState.WAIT_TICK
            self._tick_q.append(t)

        elif isinstance(cmd, _WaitEventCmd):
            h.state = TaskState.WAIT_EVENT
            t.evt = cmd.name
            self._evt_q.setdefault(cmd.name, []).append(t)

        elif isinstance(cmd, _WaitCondCmd):
            h.state = TaskState.WAIT_COND
            t.pred = cmd.fn
            try:
                if cmd.fn():
                    h.state = TaskState.READY
                    self._ready.append(t)
                    return
            except Exception:
                pass
            self._cond_q.append(t)

        elif isinstance(cmd, _WaitTaskCmd):
            target = cmd.handle
            if target.done:
                t.send_val = target._result
                h.state = TaskState.READY
                self._ready.append(t)
            else:
                h.state = TaskState.WAIT_TASK
                t.dep = target
                self._dep_q.setdefault(target.id, []).append(t)

        else:
            print(f"[Engine] 未知命令 {type(cmd).__name__}，当作 next_tick")
            h.state = TaskState.WAIT_TICK
            self._tick_q.append(t)

    def _finalize(self, t: _Task):
        """任务终结处理：触发完成回调、关闭协程、唤醒依赖等待者、从任务表中移除。

        Args:
            t: 已终止的内部任务记录。
        """
        h = t.h
        h._fire()
        try: t.coro.close()
        except Exception: pass

        # 唤醒依赖此任务的等待者
        for w in self._dep_q.pop(h.id, []):
            if not w.h.done and not w.h._cancel_requested:
                w.send_val = h._result
                w.h.state = TaskState.READY
                self._ready.append(w)

        self._tasks.pop(h.id, None)

    # ── 查询 ──

    def get_stats(self) -> dict:
        """返回引擎运行统计信息的快照。

        Returns:
            包含 tick_count、tasks_created、tasks_completed、tasks_errored、
            tasks_cancelled、game_time、active_tasks 等字段的字典。
        """
        s = self.stats.copy()
        s['game_time'] = self.game_time
        s['active_tasks'] = sum(1 for t in self._tasks.values() if not t.h.done)
        return s

    def list_tasks(self) -> List[dict]:
        """返回所有活跃任务的摘要列表。

        Returns:
            每个活跃任务的字典列表，包含 id、name、state、priority、age 字段。
        """
        return [
            {'id': t.h.id, 'name': t.h.name, 'state': t.h.state.name,
             'priority': t.pri, 'age': self.game_time - t.born}
            for t in self._tasks.values() if not t.h.done
        ]

    def __del__(self):
        """析构时确保引擎关闭，防止协程泄漏。"""
        try: self.shutdown()
        except Exception: pass


# ╔══════════════════════════════════════════════════════════════╗
# ║  全局实例                                                   ║
# ╚══════════════════════════════════════════════════════════════╝

engine = GameAsyncEngine(tick_interval=0.01)

# 便捷导出
create_task   = engine.create_task
schedule_call = engine.schedule_call
cancel_call   = engine.cancel_call
fire_event    = engine.fire_event
get_stats     = engine.get_stats
list_tasks    = engine.list_tasks
trigger_action = engine.trigger_action