# -*- coding: utf-8 -*-
"""Persist raw group events and captcha training samples."""

from datetime import datetime, timedelta
import json
import logging
import mimetypes
from pathlib import Path
import re
from urllib.parse import urlparse
from urllib.request import Request, urlopen


logger = logging.getLogger("logcatch")


class EventStore:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.saved_count = 0
        self.backup_days = cfg["log_backup_days"]
        self._cleanup_date = None
        self.cleanup_expired_logs()

    def save_group_event(self, event: dict, captured_at: datetime) -> Path:
        path = self._append_event(
            self.cfg["output_dir"] / f"group_{self.cfg['group_id']}",
            event,
            captured_at,
        )
        logger.info(
            "已保存群事件 #%d：type=%s message_id=%s 文件=%s",
            self.saved_count,
            event.get("post_type"),
            event.get("message_id", "-"),
            path,
        )
        return path

    def save_private_event(
        self, event: dict, captured_at: datetime, user_id: int
    ) -> Path:
        path = self._append_event(
            self.cfg["output_dir"] / f"private_{user_id}",
            event,
            captured_at,
        )
        logger.info(
            "已保存私聊事件 #%d：user_id=%s message_id=%s 文件=%s",
            self.saved_count,
            user_id,
            event.get("message_id", "-"),
            path,
        )
        return path

    def cleanup_expired_logs(self):
        """删除所有会话目录中超出保留天数的旧日志（文件名日期早于截止日）。"""
        cutoff = datetime.now().date() - timedelta(days=self.backup_days)
        for conversation_dir in sorted(self.cfg["output_dir"].glob("*")):
            if not conversation_dir.is_dir():
                continue
            for log_file in sorted(conversation_dir.glob("*.jsonl")):
                try:
                    file_date = datetime.strptime(
                        log_file.name[:10], "%Y-%m-%d"
                    ).date()
                except ValueError:
                    continue
                if file_date < cutoff:
                    log_file.unlink()
                    logger.info("已删除过期日志：%s", log_file)

    def _append_event(
        self, conversation_dir: Path, event: dict, captured_at: datetime
    ) -> Path:
        record = {
            "captured_at": captured_at.isoformat(timespec="milliseconds"),
            "event": event,
        }
        path = conversation_dir / f"{captured_at:%Y-%m-%d}.jsonl"
        conversation_dir.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as output:
            output.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
            output.write("\n")
            output.flush()

        # 跨天时清理一次过期日志
        if self._cleanup_date != captured_at.date():
            self._cleanup_date = captured_at.date()
            self.cleanup_expired_logs()

        self.saved_count += 1
        return path


class CaptchaSampleStore:
    ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}

    def __init__(self, cfg: dict):
        self.output_dir = cfg["captcha_output_dir"]
        self.download_timeout = cfg["captcha_download_timeout"]
        self._seen_source_ids = set()

    def save(self, challenge: dict, event: dict, captured_at: datetime):
        source_message_id = event.get("message_id")
        source_message_seq = event.get("message_seq")
        source_id = source_message_id or source_message_seq
        if source_id is not None:
            source_id = str(source_id)
            if source_id in self._seen_source_ids:
                return None
            self._seen_source_ids.add(source_id)

        suffix = re.sub(
            r"[^A-Za-z0-9_-]", "_", str(source_id or captured_at.strftime("%f"))
        )
        sample_id = f"{captured_at:%Y%m%d_%H%M%S}_{suffix}"
        day_dir = self.output_dir / f"{captured_at:%Y-%m-%d}"
        day_dir.mkdir(parents=True, exist_ok=True)
        metadata_path = day_dir / f"captcha_{sample_id}.json"
        if metadata_path.exists():
            return None

        image_file = None
        try:
            image_file = self._download_image(
                challenge["image_url"], day_dir, f"captcha_{sample_id}"
            )
        except Exception as error:
            logger.warning("验证码图片下载失败（仍保存元数据）：%s", error)

        metadata = {
            "sample_id": sample_id,
            "captured_at": captured_at.isoformat(timespec="milliseconds"),
            "image_file": image_file,
            "image_url": challenge["image_url"],
            "question": challenge["question"],
            "target_index": challenge["target_index"],
            "options": challenge["options"],
            "source_message_id": source_message_id,
            "source_message_seq": source_message_seq,
            "label": None,
        }
        with metadata_path.open("w", encoding="utf-8", newline="\n") as output:
            json.dump(metadata, output, ensure_ascii=False, indent=2)
            output.write("\n")
        logger.info("已保存验证码样本：%s", metadata_path)
        return metadata_path

    def _download_image(self, image_url: str, day_dir: Path, file_stem: str):
        request = Request(image_url, headers={"User-Agent": "LogCatch/1.0"})
        with urlopen(request, timeout=self.download_timeout) as response:
            content = response.read()
            content_type = response.headers.get_content_type()

        extension = mimetypes.guess_extension(content_type or "")
        if extension not in self.ALLOWED_EXTENSIONS:
            extension = Path(urlparse(image_url).path).suffix.lower()
        if extension not in self.ALLOWED_EXTENSIONS:
            extension = ".bin"

        image_path = day_dir / f"{file_stem}{extension}"
        image_path.write_bytes(content)
        return image_path.name
