"""Fallout Shelter 简体中文汉化 Mod 管理器 —— Tkinter 窗口层。

界面由 :mod:`mm_render` 离屏渲染成图片，本模块只负责：

* 显示图片、命中可点击区域（Region）、鼠标悬停高亮；
* 键盘 Esc / Enter / 方向键 / F5，鼠标滚轮翻页；
* 后台线程执行安装、卸载、校验、恢复，进度与日志实时刷新；
* 确认框、错误框、输入框（在绘制出的输入框中叠加真实 Tk Entry）。

入口：``run_gui(payload_path, game_override=None, initial_page="main", scale=None)``。

安装 / 卸载 / 备份 / 配置等逻辑全部调用 :mod:`mm_core`（契约第 7 节）。
"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from tkinter import filedialog

from PIL import ImageTk

import mm_core as core
import mm_render as ui

PAGES = ("main", "mods", "backups", "settings")


# --------------------------------------------------------------------------
# 小工具 / 与 mm_core 的兼容适配
# --------------------------------------------------------------------------

def _attr(obj, name: str, default=None):
    return getattr(obj, name, default)


def _safe(call, default=None):
    try:
        return call()
    except Exception:  # noqa: BLE001 - 界面不能因单个探测失败而崩溃
        return default


def _app_version() -> str:
    return str(_attr(core, "APP_VERSION", "2.0.1") or "2.0.1")


def _app_name() -> str:
    return str(_attr(core, "APP_NAME", "Fallout Shelter 汉化管理器") or "Fallout Shelter 汉化管理器")


def _human_size(value) -> str:
    fn = getattr(core, "human_size", None)
    if callable(fn):
        try:
            return str(fn(value))
        except Exception:  # noqa: BLE001
            pass
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        return "—"
    units = ("B", "KB", "MB", "GB", "TB")
    index = 0
    while number >= 1024.0 and index < len(units) - 1:
        number /= 1024.0
        index += 1
    return f"{int(number)} B" if index == 0 else f"{number:.1f} {units[index]}"


def _friendly_time(raw: str) -> str:
    fn = getattr(core, "friendly_time", None)
    if callable(fn) and raw:
        try:
            text = str(fn(raw))
            if text:
                return text
        except Exception:  # noqa: BLE001
            pass
    return str(raw or "")


def _ellipsize(text: str, limit: int = 70) -> str:
    fn = getattr(core, "ellipsize", None)
    if callable(fn):
        try:
            return str(fn(text, limit))
        except Exception:  # noqa: BLE001
            pass
    text = str(text or "")
    return text if len(text) <= limit else text[: max(0, limit - 1)] + "…"


def _validate_game(path: str) -> tuple[bool, str]:
    fn = getattr(core, "try_validate_game_dir", None)
    if callable(fn):
        try:
            ok, message = fn(path)
            return bool(ok), str(message or "")
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)
    try:
        core.validate_game_dir(path)
        return True, ""
    except Exception as exc:  # noqa: BLE001
        return False, str(exc or "游戏目录无效")


def _open_path(path) -> None:
    fn = getattr(core, "open_path", None)
    if callable(fn):
        fn(path)
        return
    target = str(path)
    if not os.path.exists(target):
        raise FileNotFoundError(target)
    os.startfile(target)  # type: ignore[attr-defined]


def _split_args(text: str) -> list[str]:
    fn = getattr(core, "parse_launch_args", None)
    if callable(fn):
        try:
            return list(fn(text))
        except Exception:  # noqa: BLE001
            pass
    text = str(text or "").strip()
    if not text:
        return []
    import shlex
    try:
        return shlex.split(text, posix=False)
    except ValueError:
        return text.split()


@dataclass
class Dashboard:
    game: object
    payload_ready: bool = False
    payload_error: str = ""
    builtin: object | None = None
    mods: list = field(default_factory=list)
    active_key: str | None = None
    backups: list = field(default_factory=list)


class _NullLog:
    def __init__(self) -> None:
        path = _safe(lambda: core.log_path(), None)
        self.path = Path(str(path)) if path else Path.cwd() / "manager.log"
        self.lines: list[str] = []

    def write(self, message: str) -> None:
        self.lines.append(str(message))
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(str(message) + "\n")
        except OSError:
            pass


def _make_log():
    maker = getattr(core, "ManagerLog", None)
    if callable(maker):
        try:
            return maker()
        except Exception:  # noqa: BLE001
            pass
    return _NullLog()


# --------------------------------------------------------------------------
# 主窗口
# --------------------------------------------------------------------------

class App:
    def __init__(self, root: tk.Tk, payload_path: Path | None,
                 game_override: str | None = None, initial_page: str = "main",
                 scale: float | None = None):
        self.root = root
        self.payload_path = Path(payload_path) if payload_path else None
        self.log = _make_log()
        self._log(f"{_app_name()} {_app_version()} 启动")

        self.config = _safe(lambda: core.load_config(), None)
        if self.config is None:
            self.config = _FallbackConfig()

        self.scale = float(scale or _compute_scale(root))
        self.game_dir = self._initial_game_dir(game_override)

        self.page = initial_page if initial_page in PAGES else "main"
        self.hover: str | None = None
        self.focus_id: str | None = None
        self.modal: dict | None = None
        self.modal_callbacks: dict[str, object] = {}
        self.entry: tk.Entry | None = None
        self.input_action = None
        self.input_initial = ""
        self.input_ready_action = None

        self.busy = False
        self.progress = 0.0
        self.progress_label = ""
        self.busy_log: list[str] = []
        self.current_task = ""
        self.queue: queue.Queue = queue.Queue()

        self.toast_text = ""
        self.toast_seq = 0
        self.last_render = 0.0
        self.regions: list[ui.Region] = []
        self.photo = None
        self._destroyed = False

        self.keep_backup = bool(_attr(self.config, "keep_backup", True))
        self.launch_args = str(_attr(self.config, "launch_args", "") or "")
        self.mod_page = 0
        self.backup_page = 0

        self.dashboard: Dashboard | None = None
        self.mods: list = []
        self.backups: list = []
        self.active_key: str | None = None
        self.payload_ready = False
        self.payload_error = ""
        self.payload_version = ""

        self._build_window()
        self.refresh_dashboard()
        self.render()
        self.root.after(50, self._poll)

    # -- 初始化 -------------------------------------------------------
    def _initial_game_dir(self, override: str | None) -> str:
        candidates: list[str] = []
        if override:
            candidates.append(str(override))
        configured = str(_attr(self.config, "game_dir", "") or "")
        if configured:
            candidates.append(configured)
        for candidate in candidates:
            ok, _message = _validate_game(candidate)
            if ok:
                return str(candidate)
        detected = _safe(lambda: core.detect_game_dir(), None)
        if detected is not None:
            try:
                self.config.game_dir = str(detected)
                _safe(lambda: core.save_config(self.config))
            except Exception:  # noqa: BLE001
                pass
            return str(detected)
        return candidates[0] if candidates else ""

    def _log(self, message: str) -> None:
        try:
            self.log.write(str(message))
        except Exception:  # noqa: BLE001
            pass

    def _build_window(self) -> None:
        self.root.title(f"{_app_name()} {_app_version()}")
        self.root.configure(bg="#0E120E")
        self.root.resizable(False, False)

        icon = _find_icon()
        if icon is not None:
            try:
                self.root.iconbitmap(default=str(icon))
            except tk.TclError:
                pass

        self.canvas = tk.Canvas(self.root, width=self._width, height=self._height,
                                highlightthickness=0, bd=0, bg="#0E120E")
        self.canvas.pack(fill="both", expand=True)
        self.image_item = self.canvas.create_image(0, 0, anchor="nw")

        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Leave>", self._on_leave)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.configure(cursor="arrow")

        self.root.bind("<Escape>", lambda _event: self._on_escape())
        self.root.bind("<Return>", lambda _event: self._on_enter())
        self.root.bind("<KP_Enter>", lambda _event: self._on_enter())
        self.root.bind("<F5>", lambda _event: self._manual_refresh())
        for key, direction in (("Up", "up"), ("Down", "down"),
                               ("Left", "left"), ("Right", "right")):
            self.root.bind(f"<{key}>", lambda _e, d=direction: self._move_focus(d))
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.root.update_idletasks()
        width, height = self._width, self._height
        x = max(0, (self.root.winfo_screenwidth() - width) // 2)
        y = max(0, (self.root.winfo_screenheight() - height) // 2 - 24)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    @property
    def _width(self) -> int:
        return int(round(1000 * self.scale))

    @property
    def _height(self) -> int:
        return int(round(680 * self.scale))

    # -- 数据 ---------------------------------------------------------
    def _game_state(self):
        getter = getattr(core, "get_game_state", None)
        if callable(getter):
            try:
                return getter(self.game_dir)
            except Exception as exc:  # noqa: BLE001
                self._log(f"读取游戏状态失败：{exc}")
        return _SimpleGameState(self.game_dir, *_validate_game(self.game_dir))

    def _load_dashboard(self) -> Dashboard:
        loader = getattr(core, "load_dashboard", None)
        if callable(loader):
            try:
                try:
                    raw = loader(self.game_dir, self.payload_path)
                except TypeError:
                    raw = loader(self.game_dir)
                return Dashboard(
                    game=_attr(raw, "game", None),
                    payload_ready=bool(_attr(raw, "payload_ready", False)),
                    payload_error=str(_attr(raw, "payload_error", "") or ""),
                    builtin=_attr(raw, "builtin", None),
                    mods=list(_attr(raw, "mods", []) or []),
                    active_key=_attr(raw, "active_key", None),
                    backups=list(_attr(raw, "backups", []) or []),
                )
            except Exception as exc:  # noqa: BLE001
                self._log(f"load_dashboard 失败，改用分步扫描：{exc}")

        payload_ready = False
        payload_error = ""
        builtin = None
        source = None
        resolve = getattr(core, "resolve_payload", None)
        if callable(resolve):
            try:
                source = resolve(str(self.payload_path) if self.payload_path else None)
            except Exception as exc:  # noqa: BLE001
                payload_error = str(exc)
        else:
            source = self.payload_path if (self.payload_path and Path(self.payload_path).is_file()) else None
        if source is None:
            payload_error = payload_error or "未找到内置汉化数据包（payload.zip）"
        else:
            try:
                builtin = core.load_builtin_mod(source)
                payload_ready = True
            except Exception as exc:  # noqa: BLE001
                payload_error = str(exc)

        state = self._game_state()
        record = _attr(state, "record", None) if bool(_attr(state, "installed", False)) else None

        mods: list = []
        scanner = getattr(core, "scan_mods", None)
        if callable(scanner):
            for args in ((builtin, record), (builtin,), ()):
                try:
                    mods = list(scanner(*args) or [])
                    break
                except TypeError:
                    continue
                except Exception as exc:  # noqa: BLE001
                    self._log(f"扫描 Mod 失败：{exc}")
                    break

        active_key = None
        if builtin is not None and hasattr(core, "installed_key"):
            try:
                active_key = core.installed_key(mods, state)
            except Exception:  # noqa: BLE001
                active_key = None

        backups: list = []
        if bool(_attr(state, "valid", False)) and hasattr(core, "list_backups"):
            for args in ((self.game_dir, record), (self.game_dir,)):
                try:
                    backups = list(core.list_backups(*args) or [])
                    break
                except TypeError:
                    continue
                except Exception as exc:  # noqa: BLE001
                    self._log(f"读取备份失败：{exc}")
                    break

        return Dashboard(game=state, payload_ready=payload_ready,
                         payload_error=payload_error, builtin=builtin,
                         mods=mods, active_key=active_key, backups=backups)

    def refresh_dashboard(self) -> None:
        try:
            dash = self._load_dashboard()
        except Exception as exc:  # noqa: BLE001 - 界面不能因扫描失败而崩溃
            self._log(f"扫描失败：{exc}")
            self.payload_error = str(exc)
            return
        self.dashboard = dash
        game = _attr(dash, "game", None)
        if str(_attr(game, "path", "") or ""):
            self.game_dir = str(_attr(game, "path"))
        self.mods = list(_attr(dash, "mods", []) or [])
        self.backups = list(_attr(dash, "backups", []) or [])
        self.active_key = _attr(dash, "active_key", None)
        self.payload_ready = bool(_attr(dash, "payload_ready", False))
        self.payload_error = str(_attr(dash, "payload_error", "") or "")
        builtin = _attr(dash, "builtin", None)
        self.payload_version = str(_attr(builtin, "version", "") or "")
        if not self.payload_version:
            self.payload_version = _payload_version_from_disk(self.payload_path)
        self.mod_page = min(self.mod_page, max(0, (len(self.mods) - 1) // 4))
        self.backup_page = min(self.backup_page, max(0, (len(self.backups) - 1) // 4))

    def save_config(self) -> None:
        try:
            self.config.game_dir = self.game_dir
            self.config.launch_args = self.launch_args
            self.config.keep_backup = self.keep_backup
            _safe(lambda: core.save_config(self.config))
        except Exception as exc:  # noqa: BLE001
            self._log(f"保存配置失败：{exc}")

    def _view(self) -> ui.View:
        dash = self.dashboard
        game = _attr(dash, "game", None)
        return ui.View(
            page=self.page,
            game=game,
            payload_ready=self.payload_ready,
            payload_version=self.payload_version,
            payload_error=self.payload_error,
            mods=self.mods,
            active_key=self.active_key,
            mod_page=self.mod_page,
            backups=self.backups,
            backup_page=self.backup_page,
            hover=self.hover,
            busy=self.busy,
            progress=self.progress,
            progress_label=self.progress_label,
            busy_log=list(self.busy_log)[-4:],
            modal=self.modal,
            status=self.toast_text,
            keep_backup=self.keep_backup,
            launch_args=self.launch_args,
            mods_dir=str(_safe(lambda: core.managed_mods_dir(), "") or ""),
            log_path=str(_attr(self.log, "path", "") or ""),
            app_version=_app_version(),
            scale=self.scale,
        )

    # -- 渲染 ---------------------------------------------------------
    def render(self) -> None:
        if self._destroyed:
            return
        try:
            image, regions = ui.render_page(self._view())
            self.photo = ImageTk.PhotoImage(image, master=self.root)
            self.canvas.itemconfigure(self.image_item, image=self.photo)
            self.regions = regions
            self._sync_input()
            self.last_render = time.time()
        except Exception:  # noqa: BLE001
            self._log("界面渲染失败：\n" + traceback.format_exc())

    def _sync_input(self) -> None:
        if not self.modal or self.modal.get("kind") != "input":
            if self.entry is not None:
                try:
                    self.entry.destroy()
                except tk.TclError:
                    pass
                self.entry = None
            return
        rect = next((region.box for region in self.regions
                     if region.id == "modal_input"), None)
        if rect is None:
            return
        x0, y0, x1, y1 = rect
        pad_x = int(12 * self.scale)
        pad_y = int(6 * self.scale)
        if self.entry is None:
            font = tkfont.Font(family="Microsoft YaHei UI",
                               size=-max(9, int(13 * self.scale)))
            self.entry = tk.Entry(
                self.canvas, font=font, bd=0, relief="flat",
                bg="#0B0F0B", fg="#D6E0D6", insertbackground="#C8FFC0",
                selectbackground="#3A5A3A", selectforeground="#EAF4EA",
                highlightthickness=0,
            )
            self.entry.insert(0, self.input_initial)
            self.entry.bind("<Return>", self._entry_return)
            self.entry.bind("<Escape>", self._entry_escape)
            self.root.after(30, self._focus_entry)
        self.entry.place(x=x0 + pad_x, y=y0 + pad_y,
                         width=max(40, x1 - x0 - pad_x * 2),
                         height=max(20, y1 - y0 - pad_y * 2))

    def _focus_entry(self) -> None:
        if self.entry is not None:
            try:
                self.entry.focus_set()
                self.entry.select_range(0, "end")
                self.entry.icursor("end")
            except tk.TclError:
                pass

    # -- 命中 / 交互 ---------------------------------------------------
    def _hit(self, x: int, y: int) -> ui.Region | None:
        modal_only = bool(self.modal) or self.busy
        for region in reversed(self.regions):
            if modal_only:
                if not (region.id.startswith("modal:") or region.id == "modal_input"):
                    continue
            elif region.id.startswith("modal:"):
                continue
            if region.contains(x, y):
                return region
        return None

    def _on_motion(self, event) -> None:
        region = self._hit(int(event.x), int(event.y))
        hover = region.id if region else None
        cursor = region.cursor if region else "arrow"
        try:
            self.canvas.configure(cursor=cursor)
        except tk.TclError:
            pass
        if hover != self.hover:
            self.hover = hover
            if hover:
                self.focus_id = hover
            self.render()

    def _on_leave(self, _event) -> None:
        if self.hover is not None:
            self.hover = None
            try:
                self.canvas.configure(cursor="arrow")
            except tk.TclError:
                pass
            self.render()

    def _on_click(self, event) -> None:
        if self.busy:
            return
        region = self._hit(int(event.x), int(event.y))
        if region is None:
            return
        self._dispatch(region.id)

    def _on_wheel(self, event) -> None:
        if self.busy or self.modal:
            return
        step = -1 if getattr(event, "delta", 0) > 0 else 1
        if self.page == "mods":
            self._turn_page("mods", step)
        elif self.page == "backups":
            self._turn_page("backups", step)

    def _dispatch(self, action: str) -> None:
        if action.startswith("modal:"):
            self._modal_button(action)
            return
        if action == "modal_input":
            self._focus_entry()
            return
        if self.modal:
            return

        if action.startswith("nav:"):
            self.go(action.split(":", 1)[1])
        elif action == "back":
            self.go("main")
        elif action == "action:quit":
            self._on_close()
        elif action == "action:launch":
            self.launch_game()
        elif action in ("action:open_game", "action:open_game_path"):
            self.open_game()
        elif action in ("home:detect", "settings:detect"):
            self.detect_game()
        elif action in ("home:browse", "settings:browse"):
            self.browse_game()
        elif action in ("action:open_mods", "settings:open_mods"):
            self.open_mods()
        elif action == "action:import":
            self.import_mod()
        elif action == "action:open_backups":
            self.open_backups()
        elif action == "action:refresh":
            self._manual_refresh()
        elif action == "action:install":
            self.ask_install_builtin()
        elif action == "action:uninstall":
            self.ask_uninstall()
        elif action == "action:verify":
            self.ask_verify_active()
        elif action.startswith("pager:mods:"):
            self._turn_page("mods", -1 if action.endswith("prev") else 1)
        elif action.startswith("pager:backups:"):
            self._turn_page("backups", -1 if action.endswith("prev") else 1)
        elif action in ("mods:format", "mods:format_help"):
            self.show_format_help()
        elif action in ("mods:dev_guide", "link:dev_guide"):
            self.open_dev_guide()
        elif action.startswith("mod:row:"):
            self.show_mod_details(action[len("mod:row:"):])
        elif action.startswith("mod:install:"):
            self.ask_install(action[len("mod:install:"):])
        elif action.startswith("mod:uninstall:"):
            self.ask_uninstall()
        elif action.startswith("mod:verify:"):
            self.ask_verify(action[len("mod:verify:"):])
        elif action.startswith("backup:row:"):
            self.show_backup_details(action[len("backup:row:"):])
        elif action.startswith("backup:restore:"):
            self.ask_restore(action[len("backup:restore:"):])
        elif action.startswith("backup:delete:"):
            self.ask_delete_backup(action[len("backup:delete:"):])
        elif action == "settings:open_log":
            self.open_log()
        elif action == "settings:edit_args":
            self.edit_launch_args()
        elif action == "settings:toggle_keep":
            self.keep_backup = not self.keep_backup
            self.save_config()
            self.render()
        elif action == "settings:save":
            self.save_config()
            self.go("main")
            self.toast("设置已保存")
        elif action == "settings:back":
            self.go("main")
        elif action == "main:backups":
            self.go("backups")

    def _turn_page(self, page: str, step: int) -> None:
        if page == "mods":
            total = max(1, (len(self.mods) + 3) // 4)
            self.mod_page = (self.mod_page + step) % total
        else:
            total = max(1, (len(self.backups) + 3) // 4)
            self.backup_page = (self.backup_page + step) % total
        self.hover = None
        self.render()

    def _set_page(self, page: str, rerender: bool = True) -> None:
        self.page = page
        self.hover = None
        self.focus_id = None
        if rerender:
            self.render()

    def go(self, page: str) -> None:
        if self.busy:
            return
        if self.modal:
            self._close_modal()
        self.toast_text = ""
        self._set_page(page if page in PAGES else "main")

    # -- 键盘焦点 -------------------------------------------------------
    def _focusable(self) -> list[ui.Region]:
        modal_only = bool(self.modal) or self.busy
        result = []
        for region in self.regions:
            if not getattr(region, "focusable", True):
                continue
            if modal_only and not (region.id.startswith("modal:")
                                   or region.id == "modal_input"):
                continue
            if not modal_only and region.id.startswith("modal:"):
                continue
            result.append(region)
        return result

    def _move_focus(self, direction: str) -> None:
        regions = self._focusable()
        if not regions:
            return
        current = next((r for r in regions if r.id == self.focus_id), None)
        if current is None:
            current = next((r for r in regions if r.id == self.hover), None)
        if current is None:
            # 键盘首次移动：从当前页的导航项出发，方向键才有确定含义
            current = next((r for r in regions
                            if r.id == f"nav:{self.page}"), None)
        if current is None:
            target = regions[0]
        else:
            cx = (current.box[0] + current.box[2]) / 2.0
            cy = (current.box[1] + current.box[3]) / 2.0
            best = None
            best_score = None
            for region in regions:
                if region is current:
                    continue
                rx = (region.box[0] + region.box[2]) / 2.0
                ry = (region.box[1] + region.box[3]) / 2.0
                dx, dy = rx - cx, ry - cy
                if direction == "up" and dy > -4:
                    continue
                if direction == "down" and dy < 4:
                    continue
                if direction == "left" and dx > -4:
                    continue
                if direction == "right" and dx < 4:
                    continue
                primary = {"up": -dy, "down": dy, "left": -dx, "right": dx}[direction]
                secondary = abs(dx) if direction in ("up", "down") else abs(dy)
                score = primary + secondary * 2.2
                if best_score is None or score < best_score:
                    best, best_score = region, score
            target = best
            if target is None:
                return
        self.focus_id = target.id
        self.hover = target.id
        try:
            self.canvas.configure(cursor=target.cursor)
        except tk.TclError:
            pass
        self.render()

    # -- 提示 / 弹窗 ---------------------------------------------------
    def toast(self, text: str, seconds: float = 3.2) -> None:
        self.toast_text = text
        self.toast_seq += 1
        seq = self.toast_seq
        self.render()
        self.root.after(int(seconds * 1000), lambda: self._clear_toast(seq))

    def _clear_toast(self, seq: int) -> None:
        if seq == self.toast_seq and self.toast_text:
            self.toast_text = ""
            self.render()

    def show_modal(self, kind: str, title: str, lines=None, buttons=None,
                   callbacks=None, **extra) -> None:
        buttons = list(buttons or [])
        default = next((b for b in buttons if b.get("default")),
                       buttons[-1] if buttons else None)
        self.modal = {
            "kind": kind,
            "title": title,
            "lines": list(lines or []),
            "buttons": buttons,
            "default_id": (default or {}).get("id"),
            **extra,
        }
        self.modal_callbacks = dict(callbacks or {})
        self.hover = None
        self.focus_id = None
        self.render()

    def confirm(self, title: str, lines, on_yes, *, yes: str = "继续",
                no: str = "取消", danger: bool = False) -> None:
        self.show_modal(
            "confirm", title, lines,
            buttons=[
                {"id": "modal:no", "label": no},
                {"id": "modal:yes", "label": yes, "primary": True,
                 "danger": danger, "default": True},
            ],
            callbacks={"modal:yes": on_yes},
        )

    def info(self, title: str, lines, on_ok=None) -> None:
        self.show_modal(
            "info", title, lines,
            buttons=[{"id": "modal:ok", "label": "好", "primary": True,
                      "default": True}],
            callbacks={"modal:ok": on_ok} if on_ok else {},
        )

    def error(self, title: str, message: str, *, on_retry=None,
              retry_label: str = "重试") -> None:
        lines = str(message).splitlines() or [str(message)]
        buttons = [{"id": "modal:no", "label": "关闭"}]
        callbacks: dict[str, object] = {}
        if on_retry is not None:
            buttons.append({"id": "modal:retry", "label": retry_label,
                            "primary": True, "default": True})
            callbacks["modal:retry"] = on_retry
        else:
            buttons[0] = {"id": "modal:ok", "label": "好", "primary": True,
                          "default": True}
        self.show_modal("error", title, lines, buttons, callbacks)

    def _modal_button(self, action: str) -> None:
        if not self.modal:
            return
        if action in ("modal:no", "modal:cancel"):
            self._close_modal()
            return
        callback = self.modal_callbacks.get(action)
        self._close_modal()
        if callback is not None:
            callback()

    def _close_modal(self) -> None:
        self.modal = None
        self.modal_callbacks = {}
        self.input_action = None
        self.input_initial = ""
        if self.entry is not None:
            try:
                self.entry.destroy()
            except tk.TclError:
                pass
            self.entry = None
        self.render()

    def input_modal(self, title: str, label: str, initial: str, on_ok,
                    hint: str = "") -> None:
        self.input_initial = str(initial or "")
        self.input_action = on_ok
        self.show_modal(
            "input", title, [],
            buttons=[
                {"id": "modal:no", "label": "取消"},
                {"id": "modal:yes", "label": "保存", "primary": True,
                 "default": True},
            ],
            callbacks={"modal:yes": self._input_submit},
            label=label, hint=hint,
        )

    def _input_submit(self) -> None:
        value = self.entry.get() if self.entry is not None else self.input_initial
        action = self.input_action
        self._close_modal()
        if action is not None:
            action(value)

    def _entry_return(self, _event) -> str:
        self._input_submit()
        return "break"

    def _entry_escape(self, _event) -> str:
        self._close_modal()
        return "break"

    # -- 键盘 ----------------------------------------------------------
    def _on_escape(self) -> None:
        if self.modal:
            self._close_modal()
        elif self.page != "main":
            self.go("main")

    def _on_enter(self) -> None:
        if self.modal:
            if self.modal.get("kind") == "input":
                self._input_submit()
                return
            default = self.modal.get("default_id")
            if default:
                self._modal_button(default)
            return
        action = self.hover or self.focus_id
        if action:
            self._dispatch(action)

    # -- 操作：安装 / 卸载 / 校验 ---------------------------------------
    def _find_mod(self, key: str):
        return next((mod for mod in self.mods
                     if str(_attr(mod, "key", "")) == key), None)

    def _require_game(self) -> str | None:
        ok, message = _validate_game(self.game_dir)
        if not ok:
            self.error("无法继续", message or "请先在设置中选择游戏目录。")
            return None
        return self.game_dir

    def _installed(self) -> bool:
        game = _attr(self.dashboard, "game", None)
        return bool(_attr(game, "installed", False))

    def _game_running_block(self, game: str) -> bool:
        """游戏运行/加载期间禁止替换 data.unity3d，否则 Unity 会崩溃。"""
        try:
            if core.is_game_running(game):
                self.error(
                    "游戏正在运行",
                    "检测到 FalloutShelter.exe 正在运行或仍在加载。\n"
                    "请先完全退出游戏，再安装 / 停用 / 恢复。\n"
                    "首次启动或刚安装后，进入主菜单可能需要 30–60 秒。",
                )
                return True
        except Exception:  # noqa: BLE001 - 检测失败不阻止界面
            pass
        return False

    def ask_install_builtin(self) -> None:
        builtin = _attr(self.dashboard, "builtin", None)
        if builtin is None:
            self.error("缺少数据包",
                       self.payload_error or "内置汉化数据包不可用。")
            return
        self.ask_install(str(_attr(builtin, "key", "builtin")))

    def ask_install(self, key: str) -> None:
        mod = self._find_mod(key)
        if mod is None:
            self.error("无法安装", "找不到该 Mod，请刷新后重试。")
            return
        if not bool(_attr(mod, "valid", True)):
            self.error("Mod 包无效", str(_attr(mod, "error", "") or "Mod 包无法读取。"))
            return
        game = self._require_game()
        if game is None:
            return
        if self._game_running_block(game):
            return
        if self.active_key == key:
            self.info("已经启用",
                      [f"{_attr(mod, 'name', '该 Mod')} 已经启用。"])
            return

        replacing = self._installed()
        lines = [
            f"将安装 {int(_attr(mod, 'file_count', 0) or 0)} 个文件到 "
            "FalloutShelter_Data\\",
            "安装前会自动备份被覆盖的原始文件，失败自动回滚。",
        ]
        if replacing:
            lines.insert(0, "当前已启用其他 Mod，会先停用并恢复原版。")

        def start() -> None:
            def task(log, progress):
                return _install_mod(game, mod, log, progress)
            self._run_task(f"正在安装 {_attr(mod, 'name', 'Mod')}", task,
                           lambda result: self._install_done(mod, result))

        self.confirm(f"启用 {_attr(mod, 'name', 'Mod')} "
                     f"v{_attr(mod, 'version', '?')}？",
                     lines, start, yes="切换" if replacing else "安装")

    def _install_done(self, mod, result) -> None:
        self.refresh_dashboard()
        self.render()
        files = result.get("files") if isinstance(result, dict) else None
        lines = [
            f"{_attr(mod, 'name', 'Mod')} v{_attr(mod, 'version', '?')} 安装完成。",
            f"已安装 {len(files or [])} 个文件。",
        ]
        backup = result.get("backup_dir") if isinstance(result, dict) else None
        if backup:
            lines.append(f"原文件备份：{backup}")
        if str(_attr(mod, "source", "")) == "builtin":
            lines.append("安装完成，直接通过 Steam 或桌面快捷方式启动游戏即可。")
        lines.append("可随时在「备份与恢复」页恢复原版。")
        self._log(f"安装完成：{_attr(mod, 'name', 'Mod')}")
        self.info("安装完成", lines)

    def ask_uninstall(self) -> None:
        game = self._require_game()
        if game is None:
            return
        if self._game_running_block(game):
            return
        if not self._installed():
            self.info("无需操作", ["当前没有启用中的 Mod。"])
            return
        record = _attr(_attr(self.dashboard, "game", None), "record", None) or {}
        name = record.get("name") or "当前 Mod"
        version = record.get("version") or "?"
        keep = ("会保留本次安装的备份，可稍后从备份页还原。"
                if self.keep_backup else
                "本次安装的备份会一起删除（可在设置中改为保留）。")

        def start() -> None:
            def task(log, progress):
                return _uninstall_mod(game, log, progress, self.keep_backup)
            self._run_task("正在恢复原版", task, self._uninstall_done,
                           on_error=self._uninstall_error)

        self.confirm("停用 Mod 并恢复原版？",
                     [f"当前启用：{name} v{version}",
                      "将把游戏文件恢复为安装前的状态。", keep],
                     start, yes="恢复原版")

    def _uninstall_done(self, result) -> None:
        self.refresh_dashboard()
        self.render()
        lines = ["已恢复为原版文件，安装记录已删除。"]
        if isinstance(result, dict):
            if result.get("backup_kept") and result.get("backup_dir"):
                lines.append(f"备份保留在：{result['backup_dir']}")
            else:
                lines.append("本次安装的备份已删除。")
        self._log("卸载完成，已恢复原版")
        self.info("已恢复原版", lines)

    def _uninstall_error(self, message: str, _details: str = "") -> None:
        game = self.game_dir

        def force() -> None:
            def task(log, progress):
                return _uninstall_mod(game, log, progress, True, force=True)
            self._run_task("正在强制恢复", task, self._uninstall_done,
                           on_error=self._uninstall_error)

        self.error(
            "恢复失败",
            (message or "") + "\n\n可尝试强制恢复（忽略备份校验），"
            "或先在 Steam 中验证游戏文件完整性。",
            on_retry=force, retry_label="强制恢复",
        )

    def ask_verify(self, key: str) -> None:
        mod = self._find_mod(key)
        if mod is None:
            return
        game = self._require_game()
        if game is None:
            return
        installed = self.active_key == key

        def task(log, progress):
            progress(0.15, "读取安装记录" if installed else "校验 Mod 包")
            result = (_verify_install(game) if installed
                      else _verify_mod_package(mod))
            if not isinstance(result, dict):
                result = {"ok": False, "summary": "校验未返回结果"}
            result["target"] = "install" if installed else "package"
            progress(1.0, "校验完成")
            return result

        self._run_task(f"正在校验 {_attr(mod, 'name', 'Mod')}", task,
                       self._verify_done)

    def ask_verify_active(self) -> None:
        if not self._installed():
            self.info("无需校验", ["当前没有启用中的 Mod。"])
            return
        key = self.active_key or str(_attr(core, "BUILTIN_MOD_KEY", "builtin"))
        self.ask_verify(key)

    def _verify_done(self, result) -> None:
        target = result.get("target")
        lines = [str(result.get("summary") or "")]
        if target == "install":
            for item in (result.get("files") or [])[:6]:
                mark = "√" if item.get("ok") else "×"
                lines.append(f"{mark}  {item.get('path')}  ·  {item.get('detail')}")
            if result.get("ok"):
                self.info("校验通过", lines)
            else:
                self.error("校验发现问题", "\n".join(x for x in lines if x))
        else:
            if result.get("ok"):
                self.info("Mod 包校验通过", lines)
            else:
                self.error("Mod 包校验失败", "\n".join(lines))

    # -- 操作：导入 / 删除包 --------------------------------------------
    def import_mod(self) -> None:
        if self.busy:
            return
        path = filedialog.askopenfilename(
            parent=self.root, title="选择 Mod 包（.zip）",
            initialdir=str(Path.home()),
            filetypes=[("Mod 包", "*.zip"), ("所有文件", "*.*")],
        )
        if not path:
            return
        try:
            info = _load_zip_mod(path)
        except Exception as exc:  # noqa: BLE001
            self.error("无法导入 Mod 包", str(exc))
            return

        lines = [
            f"名称：{_attr(info, 'name', '?')}",
            f"版本：{_attr(info, 'version', '?')}",
            f"文件：{int(_attr(info, 'file_count', 0) or 0)} 个 · "
            f"{_human_size(_attr(info, 'total_size', 0))}",
        ]
        description = str(_attr(info, "description", "") or "")
        if description:
            lines.append(description)

        def do_import() -> None:
            def task(log, progress):
                progress(0.2, "复制 Mod 包")
                mod = _import_mod_zip(path, log)
                progress(1.0, "导入完成")
                return mod
            self._run_task("正在导入 Mod 包", task, self._import_done)

        self.confirm("导入 Mod 包？", lines, do_import, yes="导入")

    def _import_done(self, mod) -> None:
        self.refresh_dashboard()
        self.render()
        self.toast(f"已导入 {_attr(mod, 'name', 'Mod')}")
        self._log(f"导入 Mod 包：{_attr(mod, 'path', '')}")
        self.info("导入完成", [
            f"{_attr(mod, 'name', 'Mod')} v{_attr(mod, 'version', '?')} 已加入 Mod 列表。",
            "可以点击「安装」启用它。",
        ])

    def _delete_package(self, mod) -> None:
        if self.active_key == _attr(mod, "key", None):
            self.error("无法删除", "该 Mod 正在启用中，请先停用。")
            return

        def task(log, progress):
            progress(0.3, "删除 Mod 包")
            _delete_mod_package(mod)
            progress(1.0, "已删除")
            return mod

        def done(result) -> None:
            self.refresh_dashboard()
            self.render()
            self.toast("Mod 包已删除")
            self._log(f"删除 Mod 包：{_attr(result, 'path', '')}")

        self.confirm("删除 Mod 包？",
                     [f"将从 Mod 目录删除 {_attr(mod, 'name', 'Mod')} 的 .zip 文件。",
                      "不会改动游戏文件。"],
                     lambda: self._run_task("正在删除 Mod 包", task, done),
                     yes="删除", danger=True)

    # -- 详情弹窗 -------------------------------------------------------
    def show_mod_details(self, key: str) -> None:
        mod = self._find_mod(key)
        if mod is None:
            return
        lines = [
            f"来源：{_attr(mod, 'source_label', 'Mod')}",
            f"版本：{_attr(mod, 'version', '') or '?'}",
        ]
        built = str(_attr(mod, "built_at", "") or "")
        if built:
            lines.append(f"构建时间：{_friendly_time(built)}")
        path = _attr(mod, "path", None)
        if path:
            lines.append(f"文件：{_ellipsize(str(path), 64)}")
        description = str(_attr(mod, "description", "") or "")
        if description:
            lines.append(description)
        lines.append(f"包含 {int(_attr(mod, 'file_count', 0) or 0)} 个文件，"
                     f"共 {_human_size(_attr(mod, 'total_size', 0))}：")
        for item in list(_attr(mod, "files", []) or [])[:6]:
            lines.append(f"· {_attr(item, 'path', '')}  "
                         f"({_human_size(_attr(item, 'size', 0))})")
        count = int(_attr(mod, "file_count", 0) or 0)
        if count > 6:
            lines.append(f"… 其余 {count - 6} 个文件")
        error = str(_attr(mod, "error", "") or "")
        if error:
            lines.insert(0, f"[!] {error}")

        buttons = [{"id": "modal:ok", "label": "关闭", "primary": True,
                    "default": True}]
        callbacks: dict[str, object] = {}
        if (str(_attr(mod, "source", "")) == "zip"
                and bool(_attr(mod, "imported", False))
                and self.active_key != key):
            buttons.insert(0, {"id": "modal:delete", "label": "删除包"})
            callbacks["modal:delete"] = lambda: self._delete_package(mod)
        self.show_modal("info", str(_attr(mod, "name", "Mod")), lines,
                        buttons, callbacks)

    def show_backup_details(self, name: str) -> None:
        backup = next((item for item in self.backups
                       if str(_attr(item, "name", "")) == name), None)
        if backup is None:
            return
        lines = [
            f"时间：{_attr(backup, 'time_label', name)}",
            f"内容：{int(_attr(backup, 'file_count', 0) or 0)} 个文件 · "
            f"{_human_size(_attr(backup, 'total_size', 0))}",
            f"目录：{_ellipsize(str(_attr(backup, 'path', '')), 60)}",
        ]
        if bool(_attr(backup, "is_active", False)):
            lines.append("这是当前启用 Mod 使用的备份；停用后会保留。")
        error = str(_attr(backup, "error", "") or "")
        if error:
            lines.append(f"[!] {error}")
        else:
            lines.append("恢复前会自动为当前文件再创建一份安全备份。")
        for item in list(_attr(backup, "files", []) or [])[:5]:
            path = item.get("path") if isinstance(item, dict) else None
            if path:
                lines.append(f"· {path}")
        buttons = [{"id": "modal:ok", "label": "关闭", "primary": True,
                    "default": True}]
        callbacks: dict[str, object] = {}
        if not error:
            buttons.insert(0, {"id": "modal:restore", "label": "恢复此备份"})
            callbacks["modal:restore"] = lambda: self.ask_restore(name)
        self.show_modal("info", f"备份 {_attr(backup, 'time_label', name)}",
                        lines, buttons, callbacks)

    def show_format_help(self) -> None:
        lines = [
            "1. 把 Mod 文件与 manifest.json 打包成 .zip；",
            "2. manifest.json 必须包含 name、version 与 files 列表；",
            "3. files 每项包含 path（FalloutShelter_Data 根目录下的文件名）、"
            "sha256（64 位十六进制）与 size（字节）；",
            "4. 点击「导入 Mod 包」选择 zip，管理器会校验后复制到 Mod 目录；",
            "5. 安装时逐文件校验 SHA256，失败自动回滚，并自动备份原文件。",
        ]
        self.show_modal("info", "Mod 包格式", lines,
                        [{"id": "modal:ok", "label": "知道了", "primary": True,
                          "default": True}])

    # -- 操作：备份 -------------------------------------------------------
    def _find_backup(self, name: str):
        return next((item for item in self.backups
                     if str(_attr(item, "name", "")) == name), None)

    def ask_restore(self, name: str) -> None:
        backup = self._find_backup(name)
        if backup is None:
            return
        game = self._require_game()
        if game is None:
            return
        if self._game_running_block(game):
            return
        error = str(_attr(backup, "error", "") or "")
        if error:
            self.error("无法恢复", error)
            return
        lines = [
            f"备份时间：{_attr(backup, 'time_label', name)}",
            f"包含 {int(_attr(backup, 'file_count', 0) or 0)} 个文件"
            f"（{_human_size(_attr(backup, 'total_size', 0))}）",
            "恢复前会先为当前游戏文件创建安全备份。",
            "恢复后安装记录会被清除；如仍需 Mod，请重新安装。",
        ]

        def start() -> None:
            def task(log, progress):
                return _restore_backup(game, backup, log, progress)
            self._run_task("正在恢复备份", task, self._restore_done)

        self.confirm("恢复这个备份？", lines, start, yes="恢复")

    def _restore_done(self, result) -> None:
        self.refresh_dashboard()
        self.render()
        restored = result.get("restored") if isinstance(result, dict) else None
        lines = [f"已恢复 {len(restored or [])} 个文件。"]
        if isinstance(result, dict):
            if result.get("removed"):
                lines.append(f"已清理 {len(result['removed'])} 个 Mod 新增文件。")
            if result.get("safety_dir"):
                lines.append(f"恢复前的安全备份：{result['safety_dir']}")
        self._log("备份恢复完成")
        self.info("恢复完成", lines)

    def ask_delete_backup(self, name: str) -> None:
        backup = self._find_backup(name)
        if backup is None:
            return
        if bool(_attr(backup, "is_active", False)):
            self.error("无法删除", "这是当前启用 Mod 正在使用的备份。请先停用 Mod。")
            return
        game = self._require_game()
        if game is None:
            return

        def do_delete() -> None:
            def task(log, progress):
                progress(0.2, "删除备份目录")
                _delete_backup(game, backup)
                progress(1.0, "已删除")
                return {"name": name}
            self._run_task("正在删除备份", task, self._delete_backup_done)

        self.confirm("删除备份？",
                     [f"{_attr(backup, 'time_label', name)} · "
                      f"{int(_attr(backup, 'file_count', 0) or 0)} 个文件",
                      "备份目录会被永久删除，无法撤销。"],
                     do_delete, yes="删除", danger=True)

    def _delete_backup_done(self, _result) -> None:
        self.refresh_dashboard()
        self.render()
        self.toast("备份已删除")
        self._log("删除备份目录")

    # -- 操作：启动 / 打开 -------------------------------------------------
    def launch_game(self) -> None:
        game = self._require_game()
        if game is None:
            return
        try:
            _launch_game(game, self.launch_args)
        except Exception as exc:  # noqa: BLE001
            self.error("启动失败", str(exc))
            return
        self._log("启动游戏")
        self.toast("正在启动 Fallout Shelter …")

    def open_game(self) -> None:
        game = self._require_game()
        if game is None:
            return
        try:
            opener = getattr(core, "open_game_dir", None)
            if callable(opener):
                opener(game)
            else:
                _open_path(game)
        except Exception as exc:  # noqa: BLE001
            self.error("无法打开目录", str(exc))

    def open_mods(self) -> None:
        try:
            opener = getattr(core, "open_mods_dir", None)
            if callable(opener):
                opener()
            else:
                _open_path(core.managed_mods_dir())
        except Exception as exc:  # noqa: BLE001
            self.error("无法打开 Mod 目录", str(exc))

    def open_backups(self) -> None:
        if not self.game_dir:
            self.error("无法打开", "请先选择游戏目录。")
            return
        try:
            root = Path(str(core.backup_root(self.game_dir)))
        except Exception as exc:  # noqa: BLE001
            self.error("无法定位备份目录", str(exc))
            return
        if not root.is_dir():
            self.info("还没有备份", ["启用 Mod 后，备份会自动创建在：", str(root)])
            return
        try:
            _open_path(root)
        except Exception as exc:  # noqa: BLE001
            self.error("无法打开备份目录", str(exc))

    def open_log(self) -> None:
        path = Path(str(_attr(self.log, "path", "") or ""))
        if not path.is_file():
            self.error("无法打开日志", f"日志文件尚不存在：\n{path}")
            return
        try:
            _open_path(path)
        except Exception as exc:  # noqa: BLE001
            self.error("无法打开日志", str(exc))

    def open_dev_guide(self) -> None:
        url = str(_attr(core, "DEV_GUIDE_URL", "") or "")
        try:
            opener = getattr(core, "open_dev_guide", None)
            if callable(opener):
                opener()
            elif url:
                import webbrowser
                webbrowser.open(url)
            else:
                raise RuntimeError("未配置开发指南地址")
        except Exception as exc:  # noqa: BLE001
            self.error("无法打开开发指南", str(exc))
            return
        self._log(f"打开 Mod 开发指南：{url}")
        self.toast("已在浏览器打开 Mod 开发指南")

    def browse_game(self) -> None:
        initial = self.game_dir or str(Path.home())
        chosen = filedialog.askdirectory(parent=self.root,
                                         title="选择 Fallout Shelter 游戏目录",
                                         initialdir=initial)
        if not chosen:
            return
        ok, message = _validate_game(chosen)
        if not ok:
            self.error("目录无效", message or "请选择包含 FalloutShelter.exe 的目录。")
            return
        self.game_dir = str(Path(chosen))
        self.save_config()
        self.mod_page = 0
        self.backup_page = 0
        self.refresh_dashboard()
        self.render()
        self.toast("游戏目录已更新")

    def detect_game(self) -> None:
        detected = _safe(lambda: core.detect_game_dir(), None)
        if detected is None:
            self.error("未检测到游戏",
                       "没有在 Steam 库中找到 Fallout Shelter。\n"
                       "请手动选择包含 FalloutShelter.exe 的目录。")
            return
        self.game_dir = str(detected)
        self.save_config()
        self.refresh_dashboard()
        self.render()
        self.toast(f"已检测到：{detected}")

    def edit_launch_args(self) -> None:
        def save(value: str) -> None:
            self.launch_args = value.strip()
            self.save_config()
            self.render()
            self.toast("启动参数已保存")

        self.input_modal("编辑启动参数",
                         "启动游戏时附加的命令行参数",
                         self.launch_args, save,
                         hint="例如：-screen-width 1600 -screen-height 900（留空表示不附加）")

    # -- 后台任务 -------------------------------------------------------
    def _run_task(self, title: str, func, on_done, on_error=None) -> None:
        if self.busy:
            return
        self.busy = True
        self.progress = 0.0
        self.progress_label = "准备中 …"
        self.busy_log = []
        self.current_task = title
        self.modal = None
        self.modal_callbacks = {}
        self.hover = None
        self.focus_id = None
        self._log(title)
        self.render()

        def log(message: str) -> None:
            self.queue.put(("log", str(message)))

        def progress(fraction, message: str = "") -> None:
            self.queue.put(("progress", (fraction, message)))

        def runner() -> None:
            try:
                result = func(log, progress)
                self.queue.put(("done", result))
            except Exception as exc:  # noqa: BLE001
                self.queue.put(("error", (str(exc), traceback.format_exc())))

        threading.Thread(target=runner, daemon=True).start()
        self._task_done_callback = on_done
        self._task_error_callback = on_error

    def _poll(self) -> None:
        if self._destroyed:
            return
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == "log":
                    self._on_task_log(payload)
                elif kind == "progress":
                    fraction, message = payload
                    self.progress = max(0.0, min(1.0, float(fraction)))
                    if message:
                        self.progress_label = message
                    self._render_progress()
                elif kind == "done":
                    self._finish_task(payload)
                elif kind == "error":
                    self._fail_task(payload[0], payload[1])
        except queue.Empty:
            pass
        except Exception:  # noqa: BLE001
            self._log("处理后台事件失败：\n" + traceback.format_exc())
        self.root.after(50, self._poll)

    def _on_task_log(self, message: str) -> None:
        self._log(message)
        self.busy_log.append(str(message))
        if len(self.busy_log) > 20:
            del self.busy_log[:-20]
        self._render_progress(force=True)

    def _render_progress(self, force: bool = False) -> None:
        if not self.busy:
            return
        now = time.time()
        if force or now - self.last_render > 0.08:
            self.render()

    def _finish_task(self, result) -> None:
        callback = getattr(self, "_task_done_callback", None)
        self.busy = False
        self.progress = 1.0
        self.progress_label = "完成"
        self.refresh_dashboard()
        self.render()
        self._task_done_callback = None
        self._task_error_callback = None
        if callback is not None:
            callback(result)

    def _fail_task(self, message: str, details: str) -> None:
        callback = getattr(self, "_task_error_callback", None)
        self.busy = False
        self.progress_label = "失败"
        self._log(f"{self.current_task} 失败：{message}")
        if details and os.environ.get("FALLOUT_MM_DEBUG"):
            self._log(details)
        self.refresh_dashboard()
        self.render()
        self._task_done_callback = None
        self._task_error_callback = None
        if callback is not None:
            callback(message, details)
        else:
            self.error("操作失败", message or "未知错误")

    def _manual_refresh(self) -> None:
        if self.busy:
            return
        self.refresh_dashboard()
        self.render()
        self.toast("已刷新")

    # -- 关闭 -----------------------------------------------------------
    def _on_close(self) -> None:
        if self._destroyed:
            return
        if self.busy:
            self.info("操作进行中",
                      ["安装 / 恢复 / 校验仍在进行，请等待完成后再关闭窗口。",
                       "强制中断可能导致游戏文件处于中间状态。"])
            return
        self._destroy()

    def _destroy(self) -> None:
        self.save_config()
        self._destroyed = True
        try:
            self.root.destroy()
        except tk.TclError:
            pass


class _FallbackConfig:
    game_dir = ""
    launch_args = ""
    keep_backup = True


class _SimpleGameState:
    def __init__(self, path: str, valid: bool, error: str = "") -> None:
        self.path = str(path or "")
        self.valid = bool(valid)
        self.error = str(error or "")
        self.installed = False
        self.record = None
        self.name = ""
        self.version = ""
        self.installed_at = ""
        self.backup_dir = ""


# --------------------------------------------------------------------------
# mm_core 兼容调用
# --------------------------------------------------------------------------

def _install_mod(game: str, mod, log, progress):
    fn = core.install_mod
    try:
        return fn(game, mod, log=log, progress=progress, replace=True)
    except TypeError:
        return fn(game, mod, log=log, progress=progress)


def _uninstall_mod(game: str, log, progress, keep_backup: bool,
                   force: bool = False):
    fn = core.uninstall_mod
    try:
        return fn(game, log=log, progress=progress,
                  keep_backup=keep_backup, force=force)
    except TypeError:
        try:
            return fn(game, log=log, progress=progress,
                      keep_backup=keep_backup)
        except TypeError:
            return fn(game, log=log, progress=progress)


def _verify_install(game: str):
    fn = getattr(core, "verify_install", None)
    if not callable(fn):
        return {"ok": False, "summary": "mm_core 未提供 verify_install"}
    return fn(game)


def _verify_mod_package(mod):
    fn = getattr(core, "verify_mod_package", None)
    if not callable(fn):
        return {"ok": False, "summary": "mm_core 未提供 verify_mod_package"}
    return fn(mod)


def _restore_backup(game: str, backup, log, progress):
    fn = core.restore_backup
    try:
        return fn(game, backup, log=log, progress=progress)
    except TypeError:
        return fn(game, backup)


def _load_zip_mod(path):
    fn = core.load_zip_mod
    try:
        return fn(path, strict=True)
    except TypeError:
        return fn(path)


def _import_mod_zip(path, log):
    fn = getattr(core, "import_mod_zip", None)
    if callable(fn):
        try:
            return fn(path, log=log)
        except TypeError:
            return fn(path)
    # 回退：校验后复制到管理器 Mod 目录，重名自动加后缀
    info = _load_zip_mod(path)
    target_dir = Path(str(core.managed_mods_dir()))
    target_dir.mkdir(parents=True, exist_ok=True)
    source = Path(path)
    target = target_dir / source.name
    index = 1
    while target.exists():
        target = target_dir / f"{source.stem}-{index}{source.suffix}"
        index += 1
    import shutil
    shutil.copy2(source, target)
    try:
        info.path = target
        info.imported = True
    except Exception:  # noqa: BLE001
        pass
    if callable(log):
        log(f"已复制到 {target}")
    return info


def _delete_mod_package(mod) -> None:
    fn = getattr(core, "delete_mod_package", None)
    if callable(fn):
        fn(mod)
        return
    path = _attr(mod, "path", None)
    if path:
        Path(str(path)).unlink(missing_ok=True)


def _delete_backup(game: str, backup) -> None:
    fn = getattr(core, "delete_backup", None)
    if callable(fn):
        try:
            fn(game, backup, None)
        except TypeError:
            fn(game, backup)
        return
    import shutil
    target = Path(str(_attr(backup, "path", "")))
    root = Path(str(core.backup_root(game)))
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise RuntimeError(f"拒绝删除备份目录之外的路径：{target}") from exc
    shutil.rmtree(target)


def _launch_game(game: str, args: str) -> None:
    fn = getattr(core, "launch_game", None)
    if callable(fn):
        try:
            fn(game, args)
        except TypeError:
            fn(game)
        return
    exe = Path(str(game)) / str(_attr(core, "GAME_EXE", "FalloutShelter.exe"))
    if not exe.is_file():
        raise FileNotFoundError(f"找不到游戏可执行文件：{exe}")
    subprocess.Popen([str(exe)] + _split_args(args), cwd=str(game))


def _payload_version_from_disk(payload_path: Path | None) -> str:
    if not payload_path:
        return ""
    try:
        import json
        import zipfile
        with zipfile.ZipFile(payload_path) as archive:
            with archive.open("manifest.json") as handle:
                data = json.loads(handle.read().decode("utf-8-sig"))
        return str(data.get("version") or "")
    except Exception:  # noqa: BLE001
        return ""


# --------------------------------------------------------------------------
# 图标 / DPI / 入口
# --------------------------------------------------------------------------

def _find_icon() -> Path | None:
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / "icon.ico")
    here = Path(__file__).resolve().parent
    candidates.extend([
        here.parent / "installer" / "icon.ico",
        here / "icon.ico",
        Path(sys.executable).resolve().parent / "FalloutShelter_Mod_Manager.ico",
    ])
    for path in candidates:
        try:
            if path.is_file():
                return path
        except OSError:
            continue
    return None


def _compute_scale(root: tk.Tk) -> float:
    try:
        dpi = float(root.winfo_fpixels("1i"))
    except Exception:  # noqa: BLE001
        dpi = 96.0
    scale = max(1.0, min(1.6, dpi / 96.0))
    try:
        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight()
        scale = min(scale, screen_w * 0.94 / 1000.0, screen_h * 0.90 / 680.0)
    except Exception:  # noqa: BLE001
        pass
    return max(1.0, round(scale * 20) / 20)


def enable_dpi_awareness() -> None:
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            ctypes.windll.user32.SetProcessDPIAware()  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass


def run_gui(payload_path, game_override: str | None = None,
            initial_page: str = "main", scale: float | None = None) -> int:
    enable_dpi_awareness()
    root = tk.Tk()
    root.withdraw()
    App(root, payload_path, game_override=game_override,
        initial_page=initial_page, scale=scale)
    root.deiconify()
    root.update_idletasks()
    root.lift()
    root.attributes("-topmost", True)
    root.after(120, lambda: root.attributes("-topmost", False))
    root.mainloop()
    return 0
