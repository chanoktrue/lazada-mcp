"""Read-only Lazada order API service."""

from __future__ import annotations

import os
from typing import Any

import lazop


class LazadaOrderService:
    def __init__(self) -> None:
        self.client = lazop.LazopClient(
            os.environ["URL_THAI"],
            os.environ["LAZADA_APP_KEY"],
            os.environ["LAZADA_APP_SECRET"],
        )
        self.access_token = os.environ["ACCESS_TOKEN"]

    def get_order(self, order_id: str) -> dict[str, Any]:
        return self._execute("/order/get", {"order_id": order_id})

    def get_order_items(self, order_id: str) -> dict[str, Any]:
        return self._execute("/order/items/get", {"order_id": order_id})

    def list_orders(
        self,
        created_after: str,
        status: str = "all",
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        if not 1 <= limit <= 100:
            raise ValueError("limit ต้องอยู่ระหว่าง 1 ถึง 100")
        if offset < 0:
            raise ValueError("offset ต้องไม่น้อยกว่า 0")
        return self._execute(
            "/orders/get",
            {
                "created_after": created_after,
                "status": status,
                "limit": str(limit),
                "offset": str(offset),
            },
        )

    def _execute(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        request = lazop.LazopRequest(path, "GET")
        for key, value in params.items():
            request.add_api_param(key, value)
        response = self.client.execute(request, self.access_token)
        if response.code not in (None, "0", 0):
            raise RuntimeError(f"Lazada API error {response.code}: {response.message}")
        return response.body
