import asyncio
import time


class ProxyPool:
    def __init__(self, proxies: list[dict[str, str]], cooldown: float) -> None:
        self._proxies = proxies
        self._cooldown = cooldown
        self._blocked_until: dict[str, float] = {}  # server -> время разблокировки
        self._next = 0

    @property
    def enabled(self) -> bool:
        return bool(self._proxies)

    async def acquire(self) -> dict[str, str] | None:
        """Следующий прокси не на перезарядке. Нет прокси в пуле -> None (прямое соединение)."""
        if not self._proxies:
            return None

        while True:
            now = time.monotonic()
            for _ in range(len(self._proxies)):
                proxy = self._proxies[self._next % len(self._proxies)]
                self._next += 1
                if self._blocked_until.get(proxy["server"], 0) <= now:
                    return proxy

            # все на перезарядке -> ждём ближайшего
            wait = min(self._blocked_until.values()) - now
            await asyncio.sleep(max(wait, 0.1))

    def mark_failed(self, proxy: dict[str, str] | None) -> None:
        if proxy:
            self._blocked_until[proxy["server"]] = time.monotonic() + self._cooldown