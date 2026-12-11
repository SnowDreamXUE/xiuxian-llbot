# -*- coding: utf-8 -*-
"""修仙 WebSocket 客户端。"""

import asyncio
import inspect
import json
import logging
import uuid

import websockets

logger = logging.getLogger("xiuxian")


class LLBotClient:
    def __init__(self, cfg: dict, on_message, account_id: int | None = None):
        self.cfg = cfg
        self.on_message = on_message
        self.account_id = account_id
        self.ws = None
        self.connected = asyncio.Event()
        self.ready = asyncio.Event()
        # Existing bot modules use online, whose meaning is now business-ready.
        self.online = self.ready
        self._send_lock = asyncio.Lock()
        self._last_send = 0.0
        self._stopped = False
        self._echo_futures: dict = {}
        self.login_info: dict | None = None
        self.last_error: str | None = None
        self._connection_generation = 0
        self._login_echo: str | None = None
        self._login_response_received = False
        self._pending_identity_events: list[dict] = []
        self._loop = None
        self._send_lock = None

    async def _connect_ws(self):
        headers = []
        token = str(self.cfg.get("access_token") or "").strip()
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
        self._loop = asyncio.get_running_loop()
        self._send_lock = asyncio.Lock()
        backoff = max(float(self.cfg.get("reconnect_initial_seconds", 5)), 1)
        max_backoff = max(float(self.cfg.get("reconnect_max_seconds", 60)), backoff)
        while not self._stopped:
            ws = None
            receiver_task = None
            identity_task = None
            try:
                ws = await self._connect_ws()
                self.ws = ws
                self._connection_generation += 1
                generation = self._connection_generation
                self.login_info = None
                self._login_echo = None
                self._login_response_received = False
                self._pending_identity_events.clear()
                self.connected.set()
                backoff = max(float(self.cfg.get("reconnect_initial_seconds", 5)), 1)
                logger.info("OneBot WebSocket transport connected")
                receiver_task = asyncio.create_task(self._receive(ws))
                identity_task = asyncio.create_task(
                    self._verify_login(ws, generation))
                done, _pending = await asyncio.wait(
                    {receiver_task, identity_task},
                    return_when=asyncio.FIRST_COMPLETED)
                if identity_task in done:
                    identity_task.result()
                    await receiver_task
                else:
                    await receiver_task
                    self._fail_pending(ConnectionError("OneBot 连接已关闭"))
                    await identity_task
            except asyncio.CancelledError:
                raise
            except Exception as error:
                self.last_error = self._safe_error(error)
                logger.error("LLBot 连接或身份校验失败（%s），%g 秒后重试",
                             type(error).__name__, backoff)
            finally:
                previous_generation = self._connection_generation
                self._connection_generation += 1
                self.ready.clear()
                self.connected.clear()
                if identity_task is not None:
                    identity_task.cancel()
                if receiver_task is not None:
                    receiver_task.cancel()
                await asyncio.gather(*(
                    task for task in (identity_task, receiver_task)
                    if task is not None), return_exceptions=True)
                self._fail_pending(ConnectionError("OneBot 连接已重置"),
                                   previous_generation)
                self.login_info = None
                self._login_echo = None
                self._login_response_received = False
                self._pending_identity_events.clear()
                self.ws = None
                if ws is not None:
                    try:
                        await ws.close()
                    except Exception:
                        pass
            if not self._stopped:
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, max_backoff)

    async def _receive(self, ws):
        async for raw in ws:
            if ws is not self.ws:
                return
            await self._handle(raw)

    async def _verify_login(self, ws, generation: int) -> None:
        echo = self._next_echo()
        self._login_echo = echo
        future = asyncio.get_running_loop().create_future()
        self._echo_futures[echo] = future
        try:
            await ws.send(json.dumps({
                "action": "get_login_info", "params": {}, "echo": echo,
            }))
            response = await asyncio.wait_for(
                future, float(self.cfg.get("api_timeout", 15)))
            if response.get("retcode") != 0:
                raise RuntimeError("get_login_info 返回失败")
            login = response.get("data") or {}
            expected = str(self.cfg.get("self_qq") or "")
            actual = str(login.get("user_id") or "")
            if generation != self._connection_generation:
                raise ConnectionError("连接已更换，忽略过期身份响应")
            if not expected or actual != expected:
                self.last_error = (
                    f"配置登录 QQ {expected or '未配置'} 与 OneBot 实际登录号 "
                    f"{actual or '未知'} 不一致")
                raise LoginIdentityError(self.last_error)
            self.login_info = login
            self.last_error = None
            self.ready.set()
            logger.info("OneBot 登录身份已验证，QQ=%s", actual)
            pending_events = self._pending_identity_events
            self._pending_identity_events = []
            for event in pending_events:
                await self._dispatch_event(event)
        finally:
            self._login_echo = None
            self._echo_futures.pop(echo, None)

    def _next_echo(self) -> str:
        return f"{self._connection_generation}:{uuid.uuid4().hex}"

    def _safe_error(self, error: Exception) -> str:
        message = str(error)[:1000]
        for secret in (self.cfg.get("access_token"), self.cfg.get("ws_url")):
            secret = str(secret or "")
            if secret:
                message = message.replace(secret, "[redacted]")
        return message[:300]

    def _fail_pending(self, error: Exception,
                      generation: int | None = None) -> None:
        prefix = f"{generation}:" if generation is not None else None
        for echo, future in tuple(self._echo_futures.items()):
            if prefix is not None and not echo.startswith(prefix):
                continue
            if not future.done():
                future.set_exception(error)
            self._echo_futures.pop(echo, None)

    async def _handle(self, raw):
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")
        try:
            data = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            logger.warning("收到非 JSON 消息，已忽略：%s", str(raw)[:500])
            return
        if not isinstance(data, dict):
            logger.debug("收到非对象 JSON，已忽略：%s", data)
            return

        echo = data.get("echo")
        if echo and str(echo) in self._echo_futures:
            future = self._echo_futures[str(echo)]
            if not future.done():
                if str(echo) == self._login_echo:
                    self._login_response_received = True
                future.set_result(data)
            return

        if (
            data.get("post_type") == "meta_event"
            and data.get("meta_event_type") == "heartbeat"
        ):
            return

        if not self.ready.is_set():
            if self._login_response_received:
                if len(self._pending_identity_events) < 100:
                    self._pending_identity_events.append(data)
                return
            logger.warning("身份校验完成前收到 OneBot 事件，已忽略")
            return

        await self._dispatch_event(data)

    async def _dispatch_event(self, data: dict) -> None:
        event_self_id = data.get("self_id")
        if str(event_self_id or "") != str(self.cfg.get("self_qq") or ""):
            logger.warning("忽略 self_id 与当前档案不匹配的 OneBot 事件")
            return

        logger.debug("← LLBot 原始消息：%s", json.dumps(data, ensure_ascii=False))
        # region debug-point daily-message-shape
        if data.get("post_type") == "message":
            logger.debug(
                "LLBot 消息结构：message_type=%s group_id=%s segments=%s",
                data.get("message_type"), data.get("group_id"),
                [segment.get("type") for segment in data.get("message", [])
                 if isinstance(segment, dict)],
            )
        # endregion
        result = self.on_message(data)
        if inspect.isawaitable(result):
            await result

    async def _wait_for_ws(self, timeout: float = 15):
        """等待可用 WebSocket，避免断线重连窗口访问 None。"""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + float(timeout)
        while True:
            if self.ready.is_set() and self.ws is not None:
                return self.ws
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise ConnectionError("LLBot 当前未连接，等待重连超时")
            if self.online.is_set():
                await asyncio.sleep(min(0.05, remaining))
            else:
                try:
                    await asyncio.wait_for(self.online.wait(), remaining)
                except asyncio.TimeoutError as error:
                    raise ConnectionError(
                        "LLBot 当前未连接，等待重连超时"
                    ) from error

    async def _send_message(self, action: str, params: dict, text: str):
        """限速发送 OneBot API 请求，并校验回执。"""
        if self._send_lock is None:
            raise RuntimeError("OneBot 客户端尚未启动")
        async with self._send_lock:
            interval = float(self.cfg.get("send_interval", 2.0))
            elapsed = asyncio.get_running_loop().time() - self._last_send
            if elapsed < interval:
                await asyncio.sleep(interval - elapsed)

            ws = await self._wait_for_ws()
            self._last_send = asyncio.get_running_loop().time()
            generation = self._connection_generation
            echo = self._next_echo()
            future = asyncio.get_running_loop().create_future()
            self._echo_futures[echo] = future
            payload = {"action": action, "params": params, "echo": echo}
            try:
                await ws.send(json.dumps(payload, ensure_ascii=False))
                response = await asyncio.wait_for(
                    future, float(self.cfg.get("api_timeout", 15))
                )
                if generation != self._connection_generation or ws is not self.ws:
                    raise ConnectionError("OneBot 连接已更换，操作结果已丢弃")
                if response.get("retcode") != 0:
                    raise RuntimeError(
                        "%s 失败 retcode=%s：%s"
                        % (
                            action,
                            response.get("retcode"),
                            response.get("wording") or response.get("message"),
                        )
                    )
                logger.info("→ %s", text)
            finally:
                self._echo_futures.pop(echo, None)

    async def send_group(self, text: str):
        await self._send_message(
            "send_group_msg",
            {"group_id": int(self.cfg["group_id"]), "message": text},
            text,
        )

    async def send_private(self, text: str, user_id):
        await self._send_message(
            "send_private_msg",
            {"user_id": int(user_id), "message": text},
            text,
        )

    async def call_api(
        self, action: str, params: dict = None, timeout: float = 15
    ) -> dict:
        """调用 OneBot API 并返回 data 字段。"""
        ws = await self._wait_for_ws(timeout)
        generation = self._connection_generation
        echo = self._next_echo()
        future = asyncio.get_running_loop().create_future()
        self._echo_futures[echo] = future
        payload = {"action": action, "params": params or {}, "echo": echo}
        try:
            await ws.send(json.dumps(payload, ensure_ascii=False))
            response = await asyncio.wait_for(future, timeout)
            if generation != self._connection_generation or ws is not self.ws:
                raise ConnectionError("OneBot 连接已更换，操作结果已丢弃")
            if response.get("retcode") != 0:
                raise RuntimeError(
                    "%s 失败 retcode=%s：%s"
                    % (
                        action,
                        response.get("retcode"),
                        response.get("wording") or response.get("message"),
                    )
                )
            return response.get("data") or {}
        finally:
            self._echo_futures.pop(echo, None)

    def stop(self):
        self._stopped = True


class LoginIdentityError(ConnectionError):
    """The configured account QQ differs from OneBot's login identity."""
