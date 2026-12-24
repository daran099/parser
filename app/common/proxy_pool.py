from itertools import cycle


class ProxyPool:
    def __init__(self, proxies: list[dict[str, str]]) -> None:
        self._proxies = cycle(proxies) if proxies else None

    @property
    def enabled(self) -> bool:
        return self._proxies is not None

    def acquire(self) -> dict[str, str] | None:
        if self._proxies is None:
            return None

        return next(self._proxies)
