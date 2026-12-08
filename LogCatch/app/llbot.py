# -*- coding: utf-8 -*-
"""LLBot OneBot v11 forward WebSocket client."""

import asyncio
import logging

import websockets


logger = logging.getLogger("logcatch")


class LLBotClient:
    def __init__(self, cfg: dict, on_event):
        self.cfg = cfg
        self.on_event = on_event
        self._stopped = False

    async def _connect_ws(self):
        headers = []
        token = self.cfg["access_token"]
        if token:
            headers.append(("Authorization", f"Bearer {token}"))

        kwargs = {"max_size": 2**22}
        if headers:
            kwargs["additional_headers"] = headers
        try:
            return await websockets.connect(self.cfg["ws_url"], **kwargs)
        except TypeError as error:
            if "additional_headers" not in str(error):
                raise
            kwargs.pop("additional_headers", None)
            if headers:
                kwargs["extra_headers"] = headers
            return await websockets.connect(self.cfg["ws_url"], **kwargs)

    async def run(self):
        backoff = self.cfg["reconnect_initial_seconds"]
        max_backoff = self.cfg["reconnect_max_seconds"]
        while not self._stopped:
            ws = None
            try:
                ws = await self._connect_ws()
                backoff = self.cfg["reconnect_initial_seconds"]
                logger.info("已连接 LLBot：%s", self.cfg["ws_url"])
                async for raw in ws:
                    await self.on_event(raw)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                logger.error(
                    "LLBot 连接断开/失败：%r（%s），%g 秒后重连",
                    error,
                    type(error).__name__,
                    backoff,
                )
            finally:
                if ws is not None:
                    try:
                        await ws.close()
                    except Exception:
                        pass

            if not self._stopped:
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, max_backoff)

    def stop(self):
        self._stopped = True
