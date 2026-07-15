"""Lazada finance transaction retrieval and settlement summarisation."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, InvalidOperation
import os
from typing import Any

import lazop


class LazadaFinanceService:
    TRANSACTION_TYPE_TH = {
        "Orders-Sales": "ยอดขายสินค้า",
        "Orders-Lazada Fees": "ค่าธรรมเนียม Lazada",
        "Orders-Marketing Fees": "ค่าธรรมเนียมการตลาด",
        "Orders-Shipping Fee": "ค่าจัดส่ง",
        "Orders-Commission": "ค่าคอมมิชชั่น",
        "Orders-VAT": "ภาษีมูลค่าเพิ่ม",
        "Orders-WHT": "ภาษีหัก ณ ที่จ่าย",
        "Commission": "ค่าคอมมิชชั่น",
        "Shipping Fee": "ค่าจัดส่ง",
        "Item Price Credit": "ยอดขายสินค้า",
    }

    def __init__(self) -> None:
        self.client = lazop.LazopClient(
            os.environ["URL_THAI"],
            os.environ["LAZADA_APP_KEY"],
            os.environ["LAZADA_APP_SECRET"],
        )
        self.access_token = os.environ["ACCESS_TOKEN"]
        # Lazada accounts may expose either path depending on API version.
        self.api_path = os.getenv(
            "LAZADA_FINANCE_API_PATH", "/finance/transaction/details/get"
        )

    def get_summary(
        self, start_date: str, end_date: str, order_id: str | None = None
    ) -> dict[str, Any]:
        transactions = self._get_all_transactions(start_date, end_date, order_id)
        credits = Decimal("0")
        deductions = Decimal("0")
        by_type: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        order_groups: dict[str, dict[str, Any]] = {}
        normalized: list[dict[str, Any]] = []

        for item in transactions:
            amount = self._amount(item)
            transaction_type = self._first(item, "transaction_type", "trans_type", "type", default="unknown")
            transaction = {
                "transaction_type": str(transaction_type),
                "transaction_type_th": self._transaction_type_th(transaction_type),
                "amount": self._money(amount),
                "transaction_date": self._first(item, "transaction_date", "trans_date", "date"),
                "order_id": self._first(item, "order_id", "trade_order_id", "order_no"),
                "details": self._first(item, "details", "detail"),
                "comments": self._first(item, "comments", "comment"),
            }
            normalized.append(transaction)
            order_key = str(transaction["order_id"] or "unknown")
            group = order_groups.setdefault(
                order_key,
                {"gross": Decimal("0"), "deductions": Decimal("0"),
                 "by_type": defaultdict(lambda: Decimal("0")), "transactions": []},
            )
            group["transactions"].append(transaction)
            if amount >= 0:
                group["gross"] += amount
            else:
                group["deductions"] += abs(amount)
                group["by_type"][str(transaction_type)] += abs(amount)
            if amount >= 0:
                credits += amount
            else:
                deduction = abs(amount)
                deductions += deduction
                by_type[str(transaction_type)] += deduction

        return {
            "period": {"start_date": start_date, "end_date": end_date},
            "currency": "THB",
            "gross_received": self._money(credits),
            "total_deductions": self._money(deductions),
            "net_received": self._money(credits - deductions),
            "deductions": [
                {
                    "type": name,
                    "type_th": self._transaction_type_th(name),
                    "amount": self._money(value),
                }
                for name, value in sorted(by_type.items())
            ],
            "transaction_count": len(normalized),
            "transactions": normalized,
            "orders": [self._format_order(order_id, group) for order_id, group in order_groups.items()],
        }

    def get_transactions(
        self, start_date: str, end_date: str, order_id: str | None = None
    ) -> dict[str, Any]:
        """Return normalized transaction rows while preserving Lazada's raw fields."""
        raw = self._get_all_transactions(start_date, end_date, order_id)
        return {
            "period": {"start_date": start_date, "end_date": end_date},
            "order_id": order_id,
            "transaction_count": len(raw),
            "transactions": raw,
            "source": "Lazada Finance API transaction details",
        }

    @classmethod
    def _format_order(cls, order_id: str, group: dict[str, Any]) -> dict[str, Any]:
        gross = group["gross"]
        deductions = group["deductions"]
        return {
            "order_id": order_id,
            "gross_received": cls._money(gross),
            "total_deductions": cls._money(deductions),
            "net_received": cls._money(gross - deductions),
            "deductions": [
                {
                    "type": name,
                    "type_th": cls._transaction_type_th(name),
                    "amount": cls._money(value),
                }
                for name, value in sorted(group["by_type"].items())
            ],
            "transaction_count": len(group["transactions"]),
            "transactions": group["transactions"],
        }

    @classmethod
    def _transaction_type_th(cls, transaction_type: Any) -> str:
        raw_type = str(transaction_type)
        return cls.TRANSACTION_TYPE_TH.get(raw_type, raw_type)

    def _get_all_transactions(
        self, start_date: str, end_date: str, order_id: str | None = None
    ) -> list[dict[str, Any]]:
        limit = min(int(os.getenv("LAZADA_FINANCE_PAGE_SIZE", "100")), 500)
        offset = 0
        result: list[dict[str, Any]] = []
        while True:
            request = lazop.LazopRequest(self.api_path, "GET")
            request.add_api_param("offset", str(offset))
            request.add_api_param("trans_type", "-1")
            request.add_api_param("limit", str(limit))
            request.add_api_param("start_time", start_date)
            request.add_api_param("end_time", end_date)
            if order_id:
                request.add_api_param("trade_order_id", order_id)
            response = self.client.execute(request, self.access_token)
            if response.code not in (None, "0", 0):
                raise RuntimeError(f"Lazada API error {response.code}: {response.message}")
            page = self._extract_transactions(response.body)
            result.extend(page)
            if len(page) < limit:
                return result
            offset += len(page)

    @staticmethod
    def _extract_transactions(body: Any) -> list[dict[str, Any]]:
        if isinstance(body, list):
            return [item for item in body if isinstance(item, dict)]
        if not isinstance(body, dict):
            return []
        for key in ("transaction_list", "transactions", "data", "result", "items"):
            value = body.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
            if isinstance(value, dict):
                found = LazadaFinanceService._extract_transactions(value)
                if found:
                    return found
        return []

    @staticmethod
    def _amount(item: dict[str, Any]) -> Decimal:
        value = LazadaFinanceService._first(
            item, "amount", "transaction_amount", "amt", default="0"
        )
        try:
            return Decimal(str(value).replace(",", "")).quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError):
            raise ValueError(f"Invalid Lazada transaction amount: {value!r}")

    @staticmethod
    def _first(item: dict[str, Any], *keys: str, default: Any = None) -> Any:
        for key in keys:
            if item.get(key) is not None:
                return item[key]
        return default

    @staticmethod
    def _money(value: Decimal) -> float:
        return float(value.quantize(Decimal("0.01")))
