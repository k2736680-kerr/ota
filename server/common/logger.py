"""执行日志双写：runtime/logcache 与当前任务的 output/logs。

文件日志（run.log）保留完整原始文本供问题定位和单测断言；
界面轮询（since）走 simplify_ui_line 精简为简明短句，避免长段文字和底层命令刷屏。
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

_LINE_RE = re.compile(r"^\[(\d{2}:\d{2}:\d{2})\]\s+(INFO|WARN|ERROR)\s+(.*)$")
_CASE_TAG_RE = re.compile(r"^\[(T\d+)(?:\s+[^\]]+)?\]\s*(.*)$")

_DROP_PREFIXES = (
    "已打开 App 设备页，准备识别穿戴设备",
    "动作 ",
    "通过标准 ",
    "任务收尾：已重启 App",
)


def simplify_ui_line(raw: str) -> str | None:
    """把一条原始日志转换为适合界面展示的简短文案；纯冗余行返回 None。"""
    text = (raw or "").strip()
    if not text:
        return None
    match = _LINE_RE.match(text)
    if not match:
        return text
    stamp, level, msg = match.group(1), match.group(2), match.group(3).strip()

    if level == "INFO":
        if any(msg.startswith(prefix) for prefix in _DROP_PREFIXES):
            return None
        # 调度器已打过「用例 T04 ... 第 1/1 次」，脚本紧接着打的不带次数的同名行直接省掉
        if msg.startswith("用例 T") and " 次" not in msg:
            return None

    tag = ""
    body = msg
    tag_match = _CASE_TAG_RE.match(msg)
    if tag_match:
        tag = f"[{tag_match.group(1)}] "
        body = tag_match.group(2).strip()

    if level == "INFO" and body:
        if body.endswith(" 已生效") or body in {"屏幕是灭的，先点亮", "屏幕是灭的，先点亮再判断"}:
            return None
        if body.startswith("本轮进过刷写，失败后不再自动重试"):
            return None

    body = _rewrite_body(body)
    if body is None:
        return None

    lvl = ""
    if level == "WARN":
        lvl = "[提示] "
    elif level == "ERROR":
        lvl = "[错误] "
    return f"[{stamp}] {lvl}{tag}{body}"


def _rewrite_body(body: str) -> str | None:
    # 顶层任务/用例行
    m = re.match(r"^任务开始\s+(\S+)\s+\S+\s+(.+)$", body)
    if m:
        app_name, plan_str = m.group(1), m.group(2)
        items = [seg.strip() for seg in plan_str.split("，") if seg.strip()]
        return f"任务开始：{app_name}（共 {len(items)} 项）"

    m = re.match(r"^用例\s+(T\d+)\s+(?:可重试|必须成功|\S+)\s+(.+?)\s+第\s+(\d+/\d+)\s+次$", body)
    if m:
        return f"── {m.group(1)} {m.group(2)}（第 {m.group(3)} 次）──"

    m = re.match(r"^识别设备\s+(.+?)\s+((?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2})(?:（.*）)?$", body)
    if m:
        name, mac = m.group(1).strip(), m.group(2)
        if not name or name in {"?", "查找手表", "查找设备"}:
            return f"已连接设备：{mac}"
        return f"已连接设备：{name} ({mac})"

    m = re.match(r"^用例间隔\s+(\d+)\s+秒.*$", body)
    if m:
        return f"等待 {m.group(1)} 秒后执行下一项..."

    if body.startswith("任务结束 "):
        return "任务结束"

    # 底层 shell / 开关命令转中文
    if body.startswith("am force-stop "):
        return "关闭 App"
    if body.startswith("monkey -p "):
        return "重新打开 App"
    if body.startswith("input keyevent 3"):
        return "切到手机桌面"
    if "svc bluetooth disable" in body:
        return "关闭手机蓝牙"
    if "svc bluetooth enable" in body:
        return "打开手机蓝牙"
    if "svc wifi disable" in body:
        return "关闭手机 Wi-Fi"
    if "svc wifi enable" in body:
        return "打开手机 Wi-Fi"

    # 常见步骤短语精简
    exact_map = {
        "正在进入固件升级页": "进入升级页...",
        "点击升级": "开始升级",
        "再次点击升级": "再次点击升级",
        "重启 App 再看": "重启 App...",
        "这一次已被打断，重新升级": "升级已中断，准备重升",
        "杀掉 App 重开后未识别到前台，尝试拉回后重新升级": "切回 App，准备重升...",
        "先点设备页并滑到顶部，确认已连接后再进入升级页": "确认设备回连状态...",
        "升级已结束，正在返回设备页确认连接状态": "升级完成，确认设备回连...",
        "收尾过渡后仍未识别到设备页，重启 App 再确认": "未回到设备页，重启 App 确认...",
        "结果弹窗还在，重启 App 再回设备页": "重启 App 返回设备页...",
        "[上一轮升级还没结束，先等它跑完再开始本轮]": "等待上一轮升级收尾...",
    }
    if body in exact_map:
        return exact_map[body]

    m = re.match(r"^进度\s+100%（页面已升级成功）$", body)
    if m:
        return "进度 100%（升级成功）"

    m = re.match(r"^干扰\s+进度\s+(\S+)$", body)
    if m:
        return f"触发干扰（{m.group(1)}）"

    m = re.match(r"^已回到升级入口，等待\s+(\d+)\s+秒确认后重新升级$", body)
    if m:
        return f"已回升级入口，{m.group(1)} 秒后重升"

    m = re.match(r"^设备页顶部还不是已连接（(.+?)），.*$", body)
    if m:
        return f"等待设备回连（当前：{m.group(1)}）..."

    if body.startswith("设备页顶部已连接"):
        return "设备已回连，进入升级页"

    m = re.match(r"^息屏，保持\s+(\d+)\s+秒.*$", body)
    if m:
        return f"手机息屏（保持 {m.group(1)} 秒）"

    m = re.match(r"^息屏中，.*（还剩\s+(\d+)\s+秒）$", body)
    if m:
        return f"息屏监测中（剩余 {m.group(1)} 秒）"

    m = re.match(r"^亮屏复查：升级仍在进行，进度\s+(\S+)$", body)
    if m:
        return f"亮屏检查：升级正常（{m.group(1)}）"

    m = re.match(r"^App 被切到后台，.*（最后进度\s+(\S+)）.*$", body)
    if m:
        return f"App 在后台，等待切回（{m.group(1)}）..."

    m = re.match(r"^后台已\s+(\d+)\s+秒，强拉回本 App$", body)
    if m:
        return f"App 后台已 {m.group(1)} 秒，切回前台"

    m = re.match(r"^穿戴设备充电状态：(.+)$", body)
    if m:
        return f"充电状态：{m.group(1)}"

    # 结果行精简
    m = re.match(r"^结果\s+(\S+)\s+(.*)$", body)
    if m:
        code, note = m.group(1), m.group(2).strip()
        return _simplify_result(code, note)

    return body


def _simplify_result(code: str, note: str) -> str:
    # 剥掉技术性尾巴（仍保留在 run.log 和报告中）
    clean = re.sub(r"（固件版本未校验：[^）]*）", "", note)
    clean = re.sub(r"；同版本循环，设备固件仍为[^（]*（[^）]*）", "", clean)
    clean = clean.replace("；本轮已经写过固件，为避免刷死设备，不再自动重刷", "（已刷写，不自动重试）")
    clean = re.sub(r"（尝试：[^）]*）", "", clean).strip()
    if code == "PASS":
        clean = clean.removeprefix("通过：").strip()
        return f"结果：通过（{clean}）" if clean else "结果：通过"
    label = {
        "FAIL_UPGRADE": "失败",
        "HUNG_DEVICE": "设备未重连",
        "SKIP": "跳过",
        "ABORT_ENV": "环境终止",
        "ERROR": "执行异常",
    }.get(code, code)
    clean = clean.removeprefix("失败：").strip()
    return f"结果：{label} — {clean}" if clean else f"结果：{label}"


class TaskLogger:
    def __init__(self, cache_file: Path, archive_file: Path | None = None) -> None:
        self.cache_file = cache_file
        self.archive_file = archive_file
        self.lines: list[str] = []
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        if archive_file is not None:
            archive_file.parent.mkdir(parents=True, exist_ok=True)

    def bind_archive(self, archive_file: Path) -> None:
        self.archive_file = archive_file
        archive_file.parent.mkdir(parents=True, exist_ok=True)
        if self.lines:
            archive_file.write_text("".join(self.lines), encoding="utf-8")

    def log(self, message: str, level: str = "INFO") -> str:
        stamp = datetime.now().strftime("%H:%M:%S")
        line = f"[{stamp}] {level} {message}\n"
        self.lines.append(line)
        for path in (self.cache_file, self.archive_file):
            if path is None:
                continue
            with path.open("a", encoding="utf-8") as handle:
                handle.write(line)
        return line.rstrip("\n")

    def since(self, offset: int) -> tuple[list[str], int]:
        chunk = self.lines[offset:]
        ui_lines: list[str] = []
        for item in chunk:
            simplified = simplify_ui_line(item)
            if simplified:
                ui_lines.append(simplified)
        return ui_lines, len(self.lines)
