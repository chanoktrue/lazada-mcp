"""Read-only Lazada fee breakdown and per-SKU profit calculations."""

from __future__ import annotations

import json
import os
from decimal import Decimal, InvalidOperation
from typing import Any

from finance_service import LazadaFinanceService
from order_service import LazadaOrderService


class LazadaProfitService:
    """Combines Lazada ledger data with seller-maintained SKU costs."""

    def __init__(self) -> None:
        self.finance = LazadaFinanceService()
        self.orders = LazadaOrderService()

    def get_fee_breakdown(
        self, start_date: str, end_date: str, order_id: str | None = None
    ) -> dict[str, Any]:
        summary = self.finance.get_summary(start_date, end_date, order_id)
        return {
            "period": summary["period"],
            "currency": summary["currency"],
            "order_id": order_id,
            "total_deductions": summary["total_deductions"],
            "fees": summary["deductions"],
            "source": "Lazada Finance API transaction details",
        }

    def get_order_profit(self, order_id: str, start_date: str, end_date: str) -> dict[str, Any]:
        finance = self.finance.get_summary(start_date, end_date, order_id)
        order_finance = next(
            (item for item in finance["orders"] if item["order_id"] == order_id),
            None,
        )
        order_items = self.orders.get_order_items(order_id)
        items = self._extract_items(order_items)
        costs = self._load_costs()
        allocations = self._allocate_fees(order_finance, items)
        result_items: list[dict[str, Any]] = []

        for index, item in enumerate(items):
            sku = str(self._first(item, "seller_sku", "SellerSku", "sku", default="unknown"))
            quantity = self._decimal(self._first(item, "quantity", "qty", default=1), Decimal("1"))
            sales = self._decimal(
                self._first(item, "item_price", "paid_price", "price", "item_price_after_discount", default=0)
            ) * quantity
            cost = costs.get(sku, {})
            unit_cost = self._decimal(cost.get("unit_cost", 0))
            packaging = self._decimal(cost.get("packaging_cost", 0))
            fee = allocations[index] if index < len(allocations) else Decimal("0")
            net = sales - fee
            total_cost = (unit_cost + packaging) * quantity
            profit = net - total_cost
            result_items.append({
                "seller_sku": sku,
                "quantity": self._money(quantity),
                "sales_amount": self._money(sales),
                "allocated_fees": self._money(fee),
                "unit_cost": self._money(unit_cost),
                "packaging_cost": self._money(packaging),
                "net_amount": self._money(net),
                "profit": self._money(profit),
                "profit_per_unit": self._money(profit / quantity if quantity else Decimal("0")),
                "cost_status": "configured" if sku in costs else "missing",
            })

        return {
            "order_id": order_id,
            "currency": "THB",
            "finance": order_finance or {"transaction_count": 0, "net_received": 0.0},
            "items": result_items,
            "warnings": self._warnings(result_items, order_finance),
        }

    @staticmethod
    def _load_costs() -> dict[str, dict[str, Any]]:
        raw = os.getenv("LAZADA_SKU_COSTS_JSON", "{}")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("LAZADA_SKU_COSTS_JSON ต้องเป็น JSON ที่ถูกต้อง") from exc
        if not isinstance(data, dict):
            raise ValueError("LAZADA_SKU_COSTS_JSON ต้องเป็น object ที่ key คือ seller_sku")
        return {str(key): value for key, value in data.items() if isinstance(value, dict)}

    @classmethod
    def _allocate_fees(cls, finance: dict[str, Any] | None, items: list[dict[str, Any]]) -> list[Decimal]:
        total = cls._decimal((finance or {}).get("total_deductions", 0))
        if not items:
            return []
        weights = [cls._decimal(cls._first(item, "item_price", "paid_price", "price", default=0)) for item in items]
        weight_total = sum(weights, Decimal("0"))
        if weight_total <= 0:
            return [total / len(items)] * len(items)
        return [total * weight / weight_total for weight in weights]

    @staticmethod
    def _extract_items(body: Any) -> list[dict[str, Any]]:
        if isinstance(body, list):
            return [item for item in body if isinstance(item, dict)]
        if isinstance(body, dict):
            for key in ("order_items", "items", "data", "result"):
                value = body.get(key)
                found = LazadaProfitService._extract_items(value)
                if found:
                    return found
        return []

    @staticmethod
    def _warnings(items: list[dict[str, Any]], finance: dict[str, Any] | None) -> list[str]:
        warnings = []
        if not items:
            warnings.append("ไม่พบรายการสินค้า หรือรูปแบบ response ของ Order Items ไม่ตรงกับที่รองรับ")
        if any(item["cost_status"] == "missing" for item in items):
            warnings.append("มี SKU ที่ยังไม่กำหนดต้นทุนใน LAZADA_SKU_COSTS_JSON")
        if finance is None:
            warnings.append("ไม่พบ Finance Transaction ของ Order นี้")
        if finance and items:
            warnings.append("ค่าธรรมเนียมระดับ Order ถูกกระจายตามสัดส่วนยอดสินค้า ไม่ใช่ค่าที่ Lazada ระบุระดับ SKU โดยตรง")
        return warnings

    @staticmethod
    def _first(item: dict[str, Any], *keys: str, default: Any = None) -> Any:
        for key in keys:
            if item.get(key) is not None:
                return item[key]
        return default

    @staticmethod
    def _decimal(value: Any, default: Decimal = Decimal("0")) -> Decimal:
        try:
            return Decimal(str(value).replace(",", ""))
        except (InvalidOperation, ValueError, TypeError):
            return default

    @staticmethod
    def _money(value: Decimal) -> float:
        return float(value.quantize(Decimal("0.01")))
