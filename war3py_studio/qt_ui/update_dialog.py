"""Qt6 dialog for the Git and transactional SDK update channels."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QObject, QThread, Signal, Slot
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from .. import __version__
from ..app_updater import (
    SdkPackageSpec,
    UpdateCheckResult,
    check_app_update,
    check_sdk_package_update,
    download_and_apply_sdk_package,
    launch_self_update_script,
    stage_app_update,
)
from ..config import get_app_base_dir


class _CheckWorker(QObject):
    done = Signal(object, object)

    def __init__(self, channel_idx: int, url: str, branch: str, current_sdk_version: Optional[str] = None):
        super().__init__()
        self.channel_idx = channel_idx
        self.url = url
        self.branch = branch
        self.current_sdk_version = current_sdk_version

    @Slot()
    def run(self):
        try:
            if self.channel_idx == 0:
                value = check_sdk_package_update(self.url, current_sdk_version=self.current_sdk_version)
            else:
                value = check_app_update(self.url, self.branch)
            self.done.emit(value, None)
        except Exception as exc:
            self.done.emit(None, exc)


class _ApplyWorker(QObject):
    done = Signal(str, bool, object)
    log_line = Signal(str)

    def __init__(self, pkg: Optional[SdkPackageSpec], git_res: Optional[UpdateCheckResult], sdk_dir: Path):
        super().__init__()
        self.pkg = pkg
        self.git_res = git_res
        self.sdk_dir = sdk_dir

    @Slot()
    def run(self):
        try:
            if self.pkg is not None:
                download_and_apply_sdk_package(self.pkg, self.sdk_dir)
                self.done.emit("SDK 已事务化升级并通过完整性校验", False, None)
            elif self.git_res is not None:
                on_log = lambda lvl, msg: self.log_line.emit(f"[{lvl}] {msg}")
                staged = stage_app_update(self.git_res, on_log=on_log)
                launch_self_update_script(staged, on_log=on_log)
                self.done.emit("Git 通道已暂存并启动事务化自更新脚本，即将退出以完成替换", True, None)
            else:
                raise RuntimeError("没有待应用的更新包")
        except Exception as exc:
            self.done.emit("", False, exc)


class QtUpdateDialog(QDialog):
    def __init__(self, parent=None, cfg=None):
        super().__init__(parent)
        self.cfg = cfg
        self._thread: Optional[QThread] = None
        self._worker: Optional[QObject] = None
        self._busy = False
        self._quit_after_finish = False
        self._pkg: Optional[SdkPackageSpec] = None
        self._git_res: Optional[UpdateCheckResult] = None
        self.setWindowTitle("检查更新")
        self.resize(620, 480)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        root = QVBoxLayout(self)
        form = QFormLayout()
        self.channel = QComboBox()
        self.channel.addItems(["SDK 制品通道 (sdk_packages)", "Git 仓库通道"])
        default_url = str(getattr(cfg, "update_repo_url", "") or "")
        if default_url.lower().endswith(".git") or "github.com/" in default_url.lower():
            self.channel.setCurrentIndex(1)
        form.addRow("更新通道", self.channel)
        self.url = QLineEdit(default_url)
        form.addRow("清单/仓库地址", self.url)
        self.branch = QLineEdit(str(getattr(cfg, "update_branch", "main") or "main"))
        form.addRow("Git 分支", self.branch)
        self.current = QLabel(f"当前版本: v{__version__}")
        self.remote = QLabel("远端版本: 未检查")
        self.abi = QLabel("ABI: 未检查")
        self.sha = QLabel("SHA-256: 未检查")
        form.addRow(self.current)
        form.addRow(self.remote)
        form.addRow(self.abi)
        form.addRow(self.sha)
        root.addLayout(form)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        root.addWidget(self.log_view, 1)

        buttons = QHBoxLayout()
        self.check_button = QPushButton("异步检查更新")
        self.apply_button = QPushButton("一键事务化升级")
        self.apply_button.setEnabled(False)
        buttons.addWidget(self.check_button)
        buttons.addWidget(self.apply_button)
        root.addLayout(buttons)

        self.channel.currentIndexChanged.connect(self._invalidate_cached_check)
        self.url.textChanged.connect(self._invalidate_cached_check)
        self.branch.textChanged.connect(self._invalidate_cached_check)
        self.check_button.clicked.connect(self.check_update)
        self.apply_button.clicked.connect(self.apply_update)

    def _log(self, text: str) -> None:
        self.log_view.appendPlainText(text)

    def _invalidate_cached_check(self, *_args) -> None:
        self._pkg = None
        self._git_res = None
        self.apply_button.setEnabled(False)

    def _is_busy(self) -> bool:
        return self._busy or self._thread is not None

    def _resolve_sdk_dir(self) -> Path:
        raw = getattr(self.cfg, "runtime_sdk_dir", None) if self.cfg is not None else None
        if raw:
            p = Path(raw)
            if p.is_absolute():
                return p
        return get_app_base_dir() / "tools" / "runtime_sdk"

    def _start_worker(self, worker: QObject) -> None:
        self._busy = True
        self._quit_after_finish = False
        self.check_button.setEnabled(False)
        self.apply_button.setEnabled(False)
        self.channel.setEnabled(False)
        self.url.setEnabled(False)
        self.branch.setEnabled(False)
        thread = QThread(self)
        self._thread = thread
        self._worker = worker
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(lambda t=thread: self._on_thread_finished(t))
        thread.start()

    def _on_thread_finished(self, finished_thread: QThread) -> None:
        if finished_thread is not self._thread:
            return
        should_quit = self._quit_after_finish
        self._quit_after_finish = False
        self._worker = None
        self._thread = None
        self._busy = False
        self.channel.setEnabled(True)
        self.url.setEnabled(True)
        self.branch.setEnabled(True)
        self.check_button.setEnabled(True)
        self.apply_button.setEnabled(self._pkg is not None or self._git_res is not None)
        if should_quit:
            app = QApplication.instance()
            if app is not None:
                app.quit()

    def _read_local_sdk_version(self) -> Optional[str]:
        manifest = self._resolve_sdk_dir() / "abi_manifest.json"
        if not manifest.is_file():
            return None
        try:
            import json as _json

            data = _json.loads(manifest.read_text(encoding="utf-8"))
            ver = str(data.get("sdk_version") or "").strip()
            return ver or None
        except Exception:
            return None

    def check_update(self) -> None:
        if self._is_busy():
            return
        self._pkg = None
        self._git_res = None
        self._log("正在异步检查更新...")
        worker = _CheckWorker(
            self.channel.currentIndex(),
            self.url.text().strip(),
            self.branch.text().strip(),
            current_sdk_version=self._read_local_sdk_version(),
        )
        worker.done.connect(self._checked)
        self._start_worker(worker)

    @Slot(object, object)
    def _checked(self, value, error) -> None:
        if self._thread is not None:
            self._thread.quit()
        if error is not None:
            self._log(f"检查失败: {error}")
            return
        if isinstance(value, SdkPackageSpec):
            self._pkg = value
            self.remote.setText(f"远端版本: {value.sdk_version}")
            self.abi.setText(f"ABI: {value.abi_version} (min_studio_abi={value.min_studio_abi})")
            self.sha.setText(f"SHA-256: {value.archive_sha256[:16]}...（下载时严格校验）")
        elif isinstance(value, UpdateCheckResult):
            self._git_res = value if (value.ok and value.has_update) else None
            self.remote.setText(f"远端版本: {value.remote_version}")
            self.abi.setText("ABI: Git 通道")
            self.sha.setText(f"SHA-256: {value.sha256_detail or '未提供哈希'}")
            if not value.ok:
                self._log(f"检查失败: {value.error}")
                return
        self._log("检查完成")

    def apply_update(self) -> None:
        if self._is_busy() or (self._pkg is None and self._git_res is None):
            return
        sdk_dir = self._resolve_sdk_dir()
        self._log("正在后台执行事务化升级...")
        worker = _ApplyWorker(self._pkg, self._git_res, sdk_dir)
        worker.log_line.connect(self._log)
        worker.done.connect(self._applied)
        self._start_worker(worker)

    @Slot(str, bool, object)
    def _applied(self, ok_msg: str, should_quit_app: bool, error) -> None:
        if self._thread is not None:
            self._thread.quit()
        if error is not None:
            self._log(f"升级失败，已回滚: {error}")
            return
        self._pkg = None
        self._git_res = None
        self._log(ok_msg)
        if should_quit_app:
            self._quit_after_finish = True

    def _stop_thread_safely(self) -> None:
        t = self._thread
        if t is not None:
            t.requestInterruption()
            t.quit()
            t.wait(2000)

    def reject(self) -> None:
        if self._is_busy():
            self._log("后台更新任务仍在执行，请稍候完成后再关闭窗口")
            return
        self._stop_thread_safely()
        super().reject()

    def closeEvent(self, event) -> None:
        if self._is_busy():
            self._log("后台更新任务仍在执行，请稍候完成后再关闭窗口")
            event.ignore()
            return
        self._stop_thread_safely()
        super().closeEvent(event)
