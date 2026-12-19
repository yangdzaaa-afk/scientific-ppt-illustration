# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Export an isolated copy with Microsoft PowerPoint's native macOS document API.

No clicks, keystrokes, Accessibility API, System Events or alternate Office engine.
The source is never opened in PowerPoint. Only the read-only open-status query
is retried within a total time budget. Save/export is never retried or replaced
by another renderer. A timed-out task copy is retained for inspection.
"""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from render_pptx import _executable, _publish, _require_empty


def _wait_for_task_copy(osascript, task_copy, *, budget=45, attempt_timeout=8,
                        poll_interval=.5):
    """Poll only document identity; never repeat an open, save or export call.

    A native open returning does not mean the document is ready for AppleEvents.
    A subprocess timeout, AppleEvent timeout (-1712), temporarily unavailable
    connection (-609), or not-yet-running app (-600) can resolve on a later
    read. Other script errors and unexpected output are terminal.
    """
    script = Path(__file__).with_name("find_powerpoint_presentation.applescript")
    command = [osascript, str(script), str(task_copy), task_copy.name]
    deadline = time.monotonic() + budget
    not_found = 0
    temporarily_unavailable = 0
    last_detail = ""
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            status = subprocess.run(command, timeout=min(attempt_timeout, remaining),
                                    capture_output=True, text=True)
        except subprocess.TimeoutExpired:
            temporarily_unavailable += 1
            last_detail = "只读状态查询超时"
        else:
            output = status.stdout.strip()
            if status.returncode == 0:
                if output == "FOUND":
                    return
                if output != "NOTFOUND":
                    raise RuntimeError("PowerPoint 状态查询返回无法识别的结果：" + repr(output))
                not_found += 1
                last_detail = "任务副本尚未出现在已打开文档中"
            else:
                detail = status.stderr.strip() or output or f"退出码 {status.returncode}"
                if re.search(r"\((-1712|-609|-600)\)", detail):
                    temporarily_unavailable += 1
                    last_detail = detail
                else:
                    raise RuntimeError("PowerPoint 状态查询失败（不可重试）：" + detail)
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(poll_interval, remaining))
    if temporarily_unavailable:
        raise RuntimeError(
            f"PowerPoint 状态查询超时或暂时不可用；{budget:g} 秒总预算已耗尽，"
            f"无法确认任务副本是否已打开（暂时不可用 {temporarily_unavailable} 次，"
            f"未找到 {not_found} 次）。最后状态：{last_detail}"
        )
    raise RuntimeError(
        f"PowerPoint 在 {budget:g} 秒内未找到已打开的任务副本"
        f"（只读查询 {not_found} 次）；未关闭任何文档"
    )


def _open_task_copy(osascript, task_copy):
    """Activate PowerPoint, open once via its native API, then verify identity.

    An open error or timeout is terminal. Only the subsequent read-only query
    may repeat; no second open is sent when the document is slow to appear.
    """
    task_copy = Path(task_copy).resolve()
    subprocess.run(
        [osascript, str(Path(__file__).with_name("open_powerpoint.applescript")),
         str(task_copy)],
        check=True, timeout=35, capture_output=True, text=True,
    )
    _wait_for_task_copy(osascript, task_copy)


def _default_stage_root():
    """Use PowerPoint's own sandbox for its document reads and writes."""
    documents = (Path.home() / "Library/Containers/com.microsoft.Powerpoint"
                 / "Data/Documents")
    if not documents.is_dir():
        raise ValueError("未找到 PowerPoint 自有 Documents 目录；请检查本机安装，"
                         "或用 --stage-root 指定已授予 PowerPoint 访问权的目录")
    return documents / "Codex-PowerPoint-Render"


def render(pptx, out_dir, dpi=160, pdftoppm=None, roundtrip=False, stage_root=None):
    source = Path(pptx).expanduser().resolve()
    destination = Path(out_dir).expanduser().resolve()
    if not source.is_file() or source.suffix.lower() != ".pptx":
        raise ValueError("输入必须是存在的 .pptx 文件：" + str(source))
    if isinstance(dpi, bool) or not isinstance(dpi, int) or dpi <= 0:
        raise ValueError("dpi 必须为正整数")
    _require_empty(destination)
    osascript = _executable(None, ("osascript",))
    ppm = _executable(pdftoppm, ("pdftoppm",))
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    destination.parent.mkdir(parents=True, exist_ok=True)
    # PowerPoint's sandbox can read/write its own container without a folder
    # grant. Never send it random external export folders. Packaging happens
    # outside Office, and only Python copies the finished files to the user.
    stable_root = (Path(stage_root).expanduser().resolve() if stage_root else
                   _default_stage_root().resolve())
    if (stable_root == destination or stable_root.is_relative_to(destination)
            or destination.is_relative_to(stable_root)):
        raise ValueError("预览输出目录与 PowerPoint 暂存目录不得互相包含")
    stage_pages = stable_root / "pages"
    stage_pages.mkdir(parents=True, exist_ok=True)
    run_id = uuid.uuid4().hex
    package_root = Path(tempfile.mkdtemp(prefix=".powerpoint-package-",
                                         dir=destination.parent))
    staged = package_root / "pages"
    staged.mkdir()
    native_complete = False
    published = False
    task_copy = stage_pages / ("native-task-" + run_id + ".pptx")
    pdf = stage_pages / ("powerpoint-export-" + run_id + ".pdf")
    saved = (stage_pages / ("powerpoint-roundtrip-" + run_id + ".pptx")
             if roundtrip else None)
    try:
        shutil.copy2(source, task_copy)
        # Open only this disposable copy through PowerPoint's native API.
        # The user's source and unrelated documents are never targeted.
        _open_task_copy(osascript, task_copy)
        result = subprocess.run(
            [osascript, str(Path(__file__).with_name("export_powerpoint.applescript")),
             str(task_copy), str(pdf), str(saved) if saved else "", task_copy.name],
            check=True, timeout=190, capture_output=True, text=True,
        )
        native_complete = True
        lines = result.stdout.strip().splitlines()
        if len(lines) != 2 or not lines[0].isdigit() or not pdf.is_file():
            raise RuntimeError("PowerPoint 没有返回完整导出结果")
        expected = int(lines[0])
        shutil.copy2(pdf, staged / "powerpoint-export.pdf")
        if saved is not None:
            if not saved.is_file():
                raise RuntimeError("PowerPoint 没有生成往返保存副本")
            from zipfile import is_zipfile

            from office_output import write

            write(saved.read_bytes(), staged / "powerpoint-roundtrip.pptx",
                  source=source if is_zipfile(source) else None)
        subprocess.run([ppm, "-r", str(dpi), "-png", str(pdf), str(staged / "slide")],
                       check=True, timeout=120, capture_output=True, text=True)
        pages = sorted((int(match[1]), path.name) for path in staged.iterdir()
                       if (match := re.fullmatch(r"slide-(\d+)\.png", path.name))
                       and path.is_file() and path.stat().st_size)
        if [number for number, _ in pages] != list(range(1, expected + 1)):
            raise RuntimeError("PowerPoint 导出页数与预览页数不符")
        if hashlib.sha256(source.read_bytes()).hexdigest() != source_hash:
            raise RuntimeError("源文件在渲染过程中发生变化；未发布预览")
        manifest = {
            "source": str(source), "source_sha256": source_hash,
            "renderer": "Microsoft PowerPoint (native AppleScript document API) + pdftoppm",
            "powerpoint_version": lines[1], "dpi": dpi, "page_count": expected,
            "pages": [name for _, name in pages],
            "powerpoint_opened_and_exported": True,
            "powerpoint_saved_roundtrip": bool(roundtrip),
            "powerpoint_staging": "explicit-stage-root" if stage_root else "app-container",
            "visual_inspection": "pending",
            "interactive_editing": "not performed by this export helper",
        }
        (staged / "render-manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _publish(staged, destination)
        published = True
        return manifest
    except (subprocess.SubprocessError, OSError, ValueError, RuntimeError) as error:
        phase = ("PowerPoint 原生导出命令已返回，但结果验证、预览或发布未完成。"
                 if native_complete else "PowerPoint 原生导出未完成。")
        detail = getattr(error, "stderr", None) or str(error)
        if isinstance(detail, bytes):
            detail = detail.decode("utf-8", errors="replace")
        raise RuntimeError(
            phase + "未切换渲染器，也未关闭其他文档。"
            "任务副本保留在：" + str(task_copy)
            + "\nPowerPoint 固定暂存目录：" + str(stage_pages)
            + "\nPowerPoint PDF：" + str(pdf)
            + ("\nPowerPoint 往返副本：" + str(saved) if saved else "")
            + "\n已生成的 PDF、PPTX 和预览（如有）保留在：" + str(staged)
            + "\n" + detail.strip()
        ) from error
    finally:
        if published:
            shutil.rmtree(package_root)
            for artifact in (task_copy, pdf, saved):
                if artifact is not None:
                    artifact.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pptx")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--stage-root",
                        help="可选：已授权的固定暂存根目录；默认使用 PowerPoint 自有沙盒 Documents")
    parser.add_argument("--dpi", type=int, default=160)
    parser.add_argument("--pdftoppm")
    parser.add_argument("--roundtrip", action="store_true", help="同时保存 PowerPoint 重写后的副本")
    args = parser.parse_args(argv)
    try:
        manifest = render(args.pptx, args.out_dir, args.dpi, args.pdftoppm,
                          args.roundtrip, args.stage_root)
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, str(error) + "\n")
    print(f"PowerPoint {manifest['powerpoint_version']}: {manifest['page_count']} pages -> {args.out_dir}")


if __name__ == "__main__":
    main()
