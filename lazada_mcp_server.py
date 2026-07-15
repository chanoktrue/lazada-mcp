"""Read-only MCP server for Lazada finance data.

Run this server over stdio from an MCP-compatible client.
"""

from datetime import date
from typing import Any

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

from finance_service import LazadaFinanceService
from order_service import LazadaOrderService
from lazada_profit_service import LazadaProfitService

load_dotenv()

mcp = FastMCP(
    "Lazada Finance",
    instructions=(
        "อ่านข้อมูลการเงิน Lazada เท่านั้น ห้ามเดาหรือคำนวณค่าธรรมเนียมเอง "
        "ให้ยึดข้อมูล transaction ที่ Lazada ส่งกลับมา"
    ),
)


def _validate_dates(start_date: str, end_date: str) -> tuple[str, str]:
    try:
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date)
    except ValueError as exc:
        raise ValueError("วันที่ต้องอยู่ในรูปแบบ YYYY-MM-DD") from exc
    if start > end:
        raise ValueError("start_date ต้องไม่มากกว่า end_date")
    return start.isoformat(), end.isoformat()


@mcp.tool()
def get_finance_summary(
    start_date: str,
    end_date: str,
    order_id: str | None = None,
) -> dict[str, Any]:
    """สรุปยอดขาย ยอดหัก และเงินสุทธิของ Lazada ตามช่วงวันที่หรือเลขออเดอร์."""
    start, end = _validate_dates(start_date, end_date)
    return LazadaFinanceService().get_summary(start, end, order_id)


@mcp.tool()
def get_transaction_details(
    start_date: str,
    end_date: str,
    order_id: str | None = None,
) -> dict[str, Any]:
    """ดึงรายการ Transaction ดิบจาก Lazada ตามช่วงวันที่หรือ Order."""
    start, end = _validate_dates(start_date, end_date)
    return LazadaFinanceService().get_transactions(start, end, order_id)


@mcp.tool()
def get_order_finance(
    order_id: str,
    start_date: str,
    end_date: str,
) -> dict[str, Any]:
    """ดูยอดขาย ค่าหัก และเงินสุทธิของ Order เดียว."""
    if not order_id or not order_id.strip():
        raise ValueError("ต้องระบุ order_id")
    start, end = _validate_dates(start_date, end_date)
    summary = LazadaFinanceService().get_summary(start, end, order_id.strip())
    matched = [order for order in summary["orders"] if order["order_id"] == order_id.strip()]
    return matched[0] if matched else {
        "order_id": order_id.strip(),
        "gross_received": 0.0,
        "total_deductions": 0.0,
        "net_received": 0.0,
        "deductions": [],
        "transaction_count": 0,
        "transactions": [],
    }


@mcp.tool()
def get_order(order_id: str) -> dict[str, Any]:
    """ดูรายละเอียด Order จาก Lazada โดยใช้เลข order_id."""
    if not order_id or not order_id.strip():
        raise ValueError("ต้องระบุ order_id")
    return LazadaOrderService().get_order(order_id.strip())


@mcp.tool()
def get_order_items(order_id: str) -> dict[str, Any]:
    """ดูรายการสินค้า SKU ราคา และสถานะภายใน Order."""
    if not order_id or not order_id.strip():
        raise ValueError("ต้องระบุ order_id")
    return LazadaOrderService().get_order_items(order_id.strip())


@mcp.tool()
def list_orders(
    created_after: str,
    status: str = "all",
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    """ค้นหา Order ตั้งแต่วันเวลาที่กำหนด เช่น 2026-07-01T00:00:00+07:00."""
    if not created_after.strip():
        raise ValueError("ต้องระบุ created_after")
    return LazadaOrderService().list_orders(created_after, status, limit, offset)


@mcp.tool()
def get_order_details(order_id: str) -> dict[str, Any]:
    """ดูรายละเอียดและสถานะ Order จาก Lazada Seller API โดยตรง."""
    return LazadaOrderService().get_order(order_id)


@mcp.tool()
def get_fee_breakdown(
    start_date: str,
    end_date: str,
    order_id: str | None = None,
) -> dict[str, Any]:
    """แจกแจงค่าธรรมเนียมจาก Transaction จริงของ Lazada ตามช่วงวันที่หรือ Order."""
    start, end = _validate_dates(start_date, end_date)
    return LazadaProfitService().get_fee_breakdown(start, end, order_id)


@mcp.tool()
def get_order_profit(order_id: str, start_date: str, end_date: str) -> dict[str, Any]:
    """คำนวณกำไรต่อ SKU ของ Order โดยใช้ค่าธรรมเนียม Lazada และต้นทุนจาก environment."""
    if not order_id or not order_id.strip():
        raise ValueError("ต้องระบุ order_id")
    start, end = _validate_dates(start_date, end_date)
    return LazadaProfitService().get_order_profit(order_id.strip(), start, end)


if __name__ == "__main__":
    mcp.run(transport="stdio")
