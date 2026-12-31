"""Qt6 dialog for the Git and transactional SDK update channels."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QObject, QThread, Signal, Slot
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QProgressBar,
    QFileDialog,
    QTabWidget,
    QWidget,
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
    launch_installer_update,
    launch_self_update_script,
    install_local_sdk_package,
    stage_app_update,
)
from ..config import get_writable_runtime_sdk_dir, load_config, save_config
from ..core.runtime_sdk_manifest import read_sdk_summary


DEFAULT_MANIFEST = "https://github.com/NameForTac/PYWAR3MACKER/releases/latest/download/latest.json"
DEFAULT_MIRRORS = ("https://ghfast.top/", "https://gh-proxy.com/")


def release_source(cfg):
    return (getattr(cfg, "release_manifest_url", "") or DEFAULT_MANIFEST,
            tuple(getattr(cfg, "release_mirror_prefixes", DEFAULT_MIRRORS) or ()))


def check_release_manifest(url, **kwargs):
    from ..app_updater import check_release_manifest as check
    return check(url, **kwargs)


class _UpdateThread(QThread):
    @Slot()
    def shutdown(self) -> None:
        self.quit()
        self.wait()


class _CheckWorker(QObject):
    done = Signal(object, object)

    def __init__(self, channel_idx: int, url: str, branch: str, current_sdk_version: Optional[str] = None,
                 *, release=False, mirrors=()):
        super().__init__()
        self.release = release
        self.mirrors = mirrors
        self.channel_idx = channel_idx
        self.url = url
        self.branch = branch
        self.current_sdk_version = current_sdk_version

    @Slot()
    def run(self):
        try:
            if self.release:
                value = check_release_manifest(self.url, mirror_prefixes=self.mirrors,
                                               current_sdk_version=self.current_sdk_version or "",
                                               current_app_version=__version__, expected_abi=1)
            elif self.channel_idx == 0:
                value = check_sdk_package_update(self.url, current_sdk_version=self.current_sdk_version)
            else:
                value = check_app_update(self.url, self.branch)
            self.done.emit(value, None)
        except Exception as exc:
            self.done.emit(None, exc)


class _ApplyWorker(QObject):
    done = Signal(str, bool, object)
    log_line = Signal(str)
    progress = Signal(object, object)

    def __init__(self, pkg: Optional[SdkPackageSpec], git_res: Optional[UpdateCheckResult], sdk_dir: Path,
                 local: Optional[str] = None, current: str = "", *, release=None, mirrors=()):
        super().__init__()
        self.release = release
        self.mirrors = mirrors
        self.pkg = pkg
        self.git_res = git_res
        self.sdk_dir = sdk_dir
        self.local = local
        self.current = current

    @Slot()
    def run(self):
        try:
            if self.local:
                install_local_sdk_package(self.local, self.sdk_dir, current_sdk_version=self.current)
                self.done.emit("本地 SDK 导入并校验成功", False, None)
            elif self.pkg is not None:
                from ..app_updater import download_and_apply_sdk_package as install_sdk
                install_sdk(self.pkg, self.sdk_dir, mirror_prefixes=self.mirrors,
                            on_progress=self.progress.emit)
                self.done.emit("SDK 已事务化升级并通过完整性校验", False, None)
            elif self.release is not None:
                from ..app_updater import download_and_apply_release_update
                download_and_apply_release_update(
                    self.release, mirror_prefixes=self.mirrors, on_progress=self.progress.emit,
                    on_log=lambda level, msg: self.log_line.emit(f"[{level}] {msg}"))
                self.done.emit("已启动本体升级，即将退出以完成更新", True, None)
            elif self.git_res is not None:
                on_log = lambda lvl, msg: self.log_line.emit(f"[{lvl}] {msg}")
                if self.git_res.update_mode == "installer" and self.git_res.installer_file is not None:
                    launch_installer_update(
                        self.git_res.installer_file,
                        self.git_res.installer_sha256,
                        on_log=on_log,
                    )
                    self.done.emit("已校验新版安装程序并启动静默升级，即将退出以完成安装", True, None)
                else:
                    staged = stage_app_update(self.git_res, on_log=on_log)
                    launch_self_update_script(staged, on_log=on_log)
                    self.done.emit("Git 通道已暂存并启动事务化自更新脚本，即将退出以完成替换", True, None)
            else:
                raise RuntimeError("没有待应用的更新包")
        except Exception as exc:
            self.done.emit("", False, exc)


class QtUpdateDialog(QDialog):
    sdk_updated = Signal(str)

    def __init__(self, parent=None, cfg=None):
        super().__init__(parent)
        self.cfg = cfg if cfg is not None else load_config()
        self._thread: Optional[_UpdateThread] = None
        self._worker: Optional[QObject] = None
        self._busy = False
        self._quit_after_finish = False
        self._pkg: Optional[SdkPackageSpec] = None
        self._git_res: Optional[UpdateCheckResult] = None
        self._release_res = None
        manifest, self._mirrors = release_source(self.cfg)
        self._addresses = [manifest, self.cfg.update_repo_url or ""]
        self._mode = 0
        self.setWindowTitle("检查更新")
        self.resize(620, 480)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        root = QVBoxLayout(self)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs)
        sdk_page, studio_page = QWidget(), QWidget()
        self.tabs.addTab(sdk_page, "引擎运行时库 (mmr_engine SDK)")
        self.tabs.addTab(studio_page, "作图助手本体 (Studio)")
        sdk = QFormLayout(sdk_page)
        studio = QFormLayout(studio_page)
        self.current = QLabel()
        self.sha = QLabel()
        self.sha.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.sdk_url = QLineEdit(self.cfg.sdk_update_url)
        self.sdk_url.setPlaceholderText("https://…/sdk_packages.json")
        self.sdk_source = QComboBox()
        self.sdk_source.addItems(["HTTPS 发布清单（与本体同步检查）", "独立 SDK 索引（高级）"])
        self.sdk_url.setEnabled(False)
        self.sdk_remote = QLabel("未检查")
        sdk.addRow("本机 SDK", self.current)
        sdk.addRow("核心 DLL SHA-256", self.sha)
        sdk.addRow("更新来源", self.sdk_source)
        sdk.addRow("SDK 索引地址", self.sdk_url)
        sdk.addRow("远端 SDK", self.sdk_remote)
        self.channel = QComboBox()
        self.channel.addItems(["HTTPS 发布通道（免 Git · 国内镜像自动加速）", "开发者 Git 通道（高级）"])
        self.url = QLineEdit(manifest)
        self.branch = QLineEdit(self.cfg.update_branch or "main")
        self.remote = QLabel("未检查")
        self.git_sha = QLabel("未检查")
        studio.addRow("当前版本", QLabel(f"v{__version__}"))
        studio.addRow("更新通道", self.channel)
        self.url_label = QLabel("发布清单地址")
        studio.addRow(self.url_label, self.url)
        studio.addRow("分支", self.branch)
        self.branch.setEnabled(False)
        studio.addRow("远端版本", self.remote)
        studio.addRow("SHA-256", self.git_sha)
        for label in (self.current, self.sha, self.sdk_remote, self.remote, self.git_sha):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)

        self.apply_button = QPushButton("一键事务化升级")
        self.git_apply = QPushButton("一键自更新")
        self.local_button = QPushButton("从本地 ZIP 导入引擎库...")
        self.local_button.clicked.connect(self._import_local)
        for form, caption, apply in ((sdk, "检查在线更新", self.apply_button),
                                     (studio, "检查更新", self.git_apply)):
            buttons = QHBoxLayout()
            check = QPushButton(caption)
            check.clicked.connect(self.check_update)
            apply.clicked.connect(self.apply_update)
            apply.setEnabled(False)
            buttons.addWidget(check)
            buttons.addWidget(apply)
            if form is sdk:
                buttons.addWidget(self.local_button)
            form.addRow(buttons)

        self.progress_bar = QProgressBar()
        self.progress_bar.hide()
        root.addWidget(self.progress_bar)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        root.addWidget(self.log_view, 1)
        self.sdk_url.textChanged.connect(self._invalidate_sdk)
        self.sdk_source.currentIndexChanged.connect(self._change_sdk_source)
        self.url.textChanged.connect(self._invalidate_all)
        self.branch.textChanged.connect(self._invalidate_git)
        self.channel.currentIndexChanged.connect(self._change_channel)
        self.tabs.setCurrentIndex(1)
        QApplication.instance().aboutToQuit.connect(self._stop_thread_safely)
        self._refresh_sdk()

    def _change_sdk_source(self, index):
        self.sdk_url.setEnabled(bool(index))
        self._invalidate_sdk()

    def _change_channel(self, index):
        self._addresses[self._mode] = self.url.text()
        self._mode = index
        self._invalidate_all()
        self.url.setText(self._addresses[index])
        self.url_label.setText("Git 仓库地址" if index else "发布清单地址")
        self.branch.setEnabled(bool(index))

    @Slot(object, object)
    def _progress(self, received, total):
        received, total = max(0, int(received or 0)), int(total or 0)
        bar = self.progress_bar
        # Qt suppresses the format string in busy mode. Keep byte counts visible
        # even when a mirror omits Content-Length.
        bar.setRange(0, 100)
        bar.setFormat(("%p% · " if total > 0 else "") + f"已下载 {received / 1048576:.2f} MB")
        bar.setValue(min(100, received * 100 // total) if total > 0 else 0)
        bar.show()

    def _refresh_sdk(self) -> None:
        info = read_sdk_summary(self._resolve_sdk_dir())
        self._version = info["sdk_version"]
        status = "校验通过" if info["ok"] else "校验失败"
        self.current.setText(f"{self._version or '未知'} · ABI {info['abi_version']} · {status}")
        self.sha.setText(info["engine_dll_sha256"] or "不可用")
        if info["errors"]:
            self._log("；".join(info["errors"]))

    @Slot(str)
    def _log(self, text: str) -> None:
        self.log_view.appendPlainText(text)

    def _invalidate_sdk(self) -> None:
        self._pkg = None
        self.sdk_remote.setText("未检查")
        self.apply_button.setEnabled(False)

    def _invalidate_git(self) -> None:
        self._release_res = None
        self._git_res = None
        self.remote.setText("未检查")
        self.git_sha.setText("未检查")
        self.git_apply.setEnabled(False)

    def _invalidate_all(self) -> None:
        self._invalidate_sdk()
        self._invalidate_git()

    def _is_busy(self) -> bool:
        return bool(self._busy or self._thread is not None)

    def _resolve_sdk_dir(self) -> Path:
        return Path(self.cfg.runtime_sdk_dir).absolute()

    def _resolve_writable_sdk_dir(self) -> Path:
        return Path(get_writable_runtime_sdk_dir(self.cfg)).absolute()

    def _start_worker(self, worker: QObject) -> None:
        self.tabs.setEnabled(False)
        thread = _UpdateThread(self)
        self._thread = thread
        self._worker = worker
        worker.moveToThread(thread)
        self.destroyed.connect(thread.shutdown)
        thread.started.connect(worker.run)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(self._on_thread_finished)
        thread.finished.connect(thread.deleteLater)
        thread.start()

    @Slot()
    def _on_thread_finished(self) -> None:
        self._thread.wait()
        should_quit = self._quit_after_finish
        self._quit_after_finish = False
        self._worker = None
        self._thread = None
        self.tabs.setEnabled(True)
        self.progress_bar.hide()
        self.apply_button.setEnabled(self._pkg is not None)
        self.git_apply.setEnabled(self._git_res is not None or self._release_res is not None)
        if should_quit:
            app = QApplication.instance()
            if app is not None:
                app.quit()

    def check_update(self) -> None:
        if self._is_busy():
            return
        index = self.tabs.currentIndex()
        release = (self._mode if index == 1 else self.sdk_source.currentIndex()) == 0
        if release:
            self._invalidate_all()
            self.channel.setCurrentIndex(0)
            self.sdk_source.setCurrentIndex(0)
            address = self.url.text().strip()
            self._refresh_sdk()
            if not address.lower().startswith("https://"):
                self._log("请填写 HTTPS 发布清单地址")
                return
        elif index == 0:
            self._invalidate_sdk()
            address = self.sdk_url.text().strip()
            self.cfg.sdk_update_url = address
            try:
                save_config(self.cfg)
            except Exception as exc:
                self._log(f"保存索引地址失败：{exc}")
                return
            self._refresh_sdk()
        else:
            self._invalidate_git()
            address = self.url.text().strip()
        self._log("正在异步检查更新...")
        worker = _CheckWorker(index, address, self.branch.text().strip(), self._version,
                              release=release, mirrors=self._mirrors)
        worker.done.connect(self._checked)
        self._start_worker(worker)

    @Slot(object, object)
    def _checked(self, value, error) -> None:
        if self._thread is not None:
            self._thread.quit()
        if error is not None:
            self._log(f"检查失败: {error}")
            return
        if getattr(self._worker, "release", False):
            self._checked_release(value)
            return
        if isinstance(value, SdkPackageSpec):
            self._pkg = value
            self.sdk_remote.setText(f"{value.sdk_version} · ABI {value.abi_version} · ZIP SHA-256 {value.archive_sha256[:16]}…")
        elif isinstance(value, UpdateCheckResult):
            self._git_res = value if value.ok and value.has_update else None
            self.remote.setText(value.remote_version or "未知")
            self.git_sha.setText(value.sha256_detail or ("已验证" if value.sha256_verified else "未验证"))
            if not value.ok:
                self._log(f"检查失败: {value.error}")
                return
        self._log("检查完成")

    def _checked_release(self, result):
        if not result.ok:
            self._log(f"检查失败：{result.error}")
            return
        app = result.app_update
        if app and getattr(app, "ok", True) and app.has_update:
            self._release_res = result
            mode = ("静默安装升级 (Setup.exe)" if getattr(app, "update_mode", "") == "installer"
                    else "便携热替换 (Portable.zip)")
            self.remote.setText(f"{app.remote_version} · {mode}")
            self.git_sha.setText(getattr(app, "sha256_detail", "") or "下载后校验")
        else:
            self.remote.setText("已是最新版" if not app or getattr(app, "ok", True) else app.error)
            self.git_sha.setText("—")
        if result.sdk_requires_app_upgrade:
            self.sdk_remote.setText("新版引擎库需先升级作图助手本体")
        elif result.sdk_has_update and result.sdk_update:
            self._pkg = result.sdk_update
            self.sdk_remote.setText(f"可升级至 {self._pkg.sdk_version}")
        else:
            self.sdk_remote.setText("暂无新版")
        self._log(f"本体：{self.remote.text()}\n引擎库：{self.sdk_remote.text()}")

    def _import_local(self) -> None:
        if self._is_busy():
            return
        path, _ = QFileDialog.getOpenFileName(self, "导入引擎库", "", "SDK (*.zip sdk_packages.json)")
        if path:
            self._refresh_sdk()
            self._apply(_ApplyWorker(None, None, self._resolve_writable_sdk_dir(), path, self._version))

    def apply_update(self) -> None:
        if self._is_busy():
            return
        sdk = self.tabs.currentIndex() == 0
        if (sdk and not self._pkg) or (not sdk and not (self._git_res or self._release_res)):
            return
        self._apply(_ApplyWorker(self._pkg if sdk else None, None if sdk else self._git_res,
                                 self._resolve_writable_sdk_dir() if sdk else self._resolve_sdk_dir(),
                                 release=None if sdk else self._release_res, mirrors=self._mirrors))

    def _apply(self, worker: _ApplyWorker) -> None:
        self._log("正在后台执行事务化升级...")
        if worker.pkg is not None or worker.release is not None:
            self._progress(0, 0)
        worker.log_line.connect(self._log)
        worker.progress.connect(self._progress)
        worker.done.connect(self._applied)
        self._start_worker(worker)

    @Slot(str, bool, object)
    def _applied(self, ok_msg: str, should_quit_app: bool, error) -> None:
        if self._thread is not None:
            self._thread.quit()
        if error is not None:
            self._log(f"升级失败：{error}")
            return
        self._log(ok_msg)
        if should_quit_app:
            self._quit_after_finish = True
        else:
            self._invalidate_sdk()
            self._refresh_sdk()
            self.sdk_updated.emit(self._version)

    @Slot()
    def _stop_thread_safely(self) -> None:
        if self._thread is not None:
            self._thread.shutdown()

    def done(self, result: int) -> None:
        if not self._is_busy():
            super().done(result)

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
