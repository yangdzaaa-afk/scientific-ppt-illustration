# SPDX-License-Identifier: MIT
"""Bounded reuse of one verified producer output after a failed print stage.

The receipt contains checksums only. Never deserialize actions, options or
paths from it into a runnable workflow.
"""
from hashlib import sha256
import json
from pathlib import Path

from workflow_engine import _digest


def _present(p):
    return p.exists() or p.is_symlink()


class PrintContinuation:
    def __init__(self, destination, workflow, producer_request, producer_args, options):
        dest = Path(destination).expanduser().absolute()
        self.folder = dest if not dest.suffix else None
        self.deck = dest / "candidate.pptx" if self.folder else dest
        self.export = dest / "print" if self.folder else dest.with_name(dest.stem + ".print")
        self.receipt = self.deck.with_suffix(".print-input.json")
        self.policy_error = (None if self.folder or dest.suffix.lower() == ".pptx"
                             else "组合输出需要新的 .pptx 路径或新的无后缀目录。")
        src = [(key, a["path"], a["sha256"]) for key, a in workflow["artifacts"].items()
               if key.startswith("source_")]
        self.sources = [(Path(path), pin) for _, path, pin in src]
        self.producer = workflow["nodes"][2]["id"]
        self.options = options
        contract = [producer_request, self.producer, src,
                    {k:v for k,v in producer_args.items() if k not in {"destination", "allow_host"}},
                    str(self.deck.absolute())]
        self.binding = sha256(json.dumps(contract, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        self.reused = False
        self.sidecar = self.deck.with_suffix(".sidecar.json")

    def _row(self, pin, sidecar=False):
        data = {"schema":"ppt-print-input-v1", "binding_sha256":self.binding, "pptx_sha256":pin,
                "sidecar_sha256": None}
        if sidecar:
            if self.sidecar.is_symlink() or not self.sidecar.is_file():
                raise ValueError("missing required scene companion")
            data["sidecar_sha256"] = _digest(self.sidecar)
        # Bind evidence fields *together*: copying a newer output hash into an
        # old receipt, or dropping a required sidecar, is not a valid retry.
        data["binding_sha256"] = sha256(json.dumps([self.binding, pin, data["sidecar_sha256"]]).encode()).hexdigest()
        return data

    def bind(self, workflow):
        if self.policy_error:
            return self.policy_error
        if not any(_present(p) for p in [self.deck, self.export, self.receipt] + ([self.folder] if self.folder else [])):
            return None
        if ((self.folder and self.folder.is_symlink()) or self.deck.is_symlink() or self.receipt.is_symlink()
                or not self.deck.is_file() or not self.receipt.is_file()):
            return "目标已存在，但没有可核对的续印凭据；不会覆盖或打印未知文件。请用新输出位置；若为旧版留下的首件，请先与原回执 SHA-256 核对，再单独打印该 PPTX。"
        try:
            with self.receipt.open("rb") as f:
                raw = f.read(1025)
            if len(raw) > 1024:
                raise ValueError("oversize")
            pin = _digest(self.deck)
            stored = json.loads(raw)
            if not isinstance(stored, dict) or stored != self._row(pin, stored.get("sidecar_sha256") is not None):
                raise ValueError("mismatch")
        except (ValueError, OSError):
            return "续印凭据与当前请求、源文件或 PPTX 不一致；未重新制作、覆盖或打印。请核对后另选输出位置。"
        node = workflow["nodes"][2]
        # Only seed the fixed producer slot of the *fresh* plan; keep the
        # original print/verification gate. The CLI's current host consent
        # still applies and pending approval never triggers a host call.
        workflow["artifacts"]["result_1"] = {
            "id":"result_1", "kind":"file", "path":str(self.deck), "sha256":pin, "producer":node["id"],
            "metadata":{"status":"reused_verified_candidate", "review_required":True, "host_started":False,
                        "completion_claim":"previous_candidate_hash_verified"},
        }
        node.update(status="succeeded", result={"outputs":["result_1"],"artifact_sha256":{"result_1":pin},
                                               "reused_verified_candidate":True})
        workflow["nodes"][3]["depends_on"].append("resolve_entities")
        self.reused = True
        if stored.get("sidecar_sha256") is not None:
            workflow["artifacts"]["print_input_companion"] = {"kind":"file", "path":str(self.sidecar),
                                                             "sha256":stored["sidecar_sha256"]}
        if _present(self.export):
            return "已核对并保留首件，但印刷目标已存在；不覆盖、不把其中的旧文件当作交付。请只从已核对的 PPTX 打印到新目录。"
        return None

    def finish(self, state, issue):
        artifact = state["artifacts"].get("result_1", {})
        if state["nodes"][2]["status"] != "succeeded" or not artifact.get("sha256"):
            if issue:
                state["print_continuation"] = {"state":"not_resumable", "message":issue}
            return
        if state["nodes"][3]["status"] == "succeeded":
            if self.reused:
                state["print_continuation"] = {"state":"print_stage_succeeded", "reused_pptx":True,
                                               "pptx_sha256":artifact["sha256"]}
            return
        pin = artifact["sha256"]
        try:
            if self.deck.is_symlink() or (self.folder and self.folder.is_symlink()) or _digest(self.deck) != pin:
                raise ValueError("changed")
            if not self.reused:
                if (Path(artifact["path"]).absolute() != self.deck.resolve() or artifact["producer"] != self.producer
                        or any(not p.is_file() or _digest(p) != h for p,h in self.sources)):
                    raise ValueError("inputs or output changed")
                row = self._row(pin, artifact["metadata"].get("report", {}).get("sidecar_required") is True)
                with self.receipt.open("x", encoding="utf-8") as f:
                    json.dump(row, f)
        except (ValueError, OSError):
            state["print_continuation"] = {"state":"not_resumable",
                "message":"首步曾写出候选，但当前 PPTX 或续印凭据无法核对；不要自动续印，使用新的输出位置。"}
            return
        # If a failed backend left any files, never overwrite them. Supply
        # print-only arguments (not a shell string) preserving the exact scope.
        busy = _present(self.export)
        argv = ["print", str(self.deck), "<新的印刷输出目录>" if busy else str(self.export),
                "--formats", ",".join(self.options.get("formats", ["pdf"])),
                "--dpi", str(self.options.get("dpi", 600))]
        if "width_mm" in self.options:
            argv.extend(["--width-mm", str(self.options["width_mm"])])
        for page in self.options.get("slides", []):
            argv.extend(["--slide", str(page)])
        error = state["nodes"][3].get("error") or ""
        if "existing one-based slides" in error:
            issue = "首件已保留；所选页不存在。请只纠正印刷页码后重试，不需要重新制作 PPTX。"
        elif "Choose 300 or 600 dpi" in error:
            issue = "首件已保留；只支持 300 或 600 dpi。请纠正印刷分辨率后重试。"
        elif not issue and "allow_host" in state["action_registry"]["missing_parameters"].get("route_2_figure_print", []):
            issue = "首件已保留；本次未授权启动宿主。需要在 Windows 上明确允许 PowerPoint 才会续印。"
        state["print_continuation"] = {
            "state":"print_to_new_directory" if busy else "retry_print_only", "reused_pptx":self.reused,
            "pptx":str(self.deck), "pptx_sha256":pin, "receipt":str(self.receipt),
            "message":issue or ("已保留首件；印刷尚未完成。请从该 PPTX 单独打印到新目录，现有印刷输出不会被覆盖。"
                if busy else "已核对并保留首件；印刷尚未完成。在具备桌面 PowerPoint 的 Windows 环境，原命令重试只执行印刷。"),
            "manual_print":{"entry":"scripts/origin_figures.py", "argv":argv},
        }
