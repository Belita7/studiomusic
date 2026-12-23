"""Pure payment currency validation and conversion helpers."""
from decimal import Decimal


def validate_plan_payment_currency(payment_method: str, plan_currency: str) -> None:
    method = str(payment_method or "").strip().lower()
    currency = str(plan_currency or "AOA").strip().upper()

    if method in {"bank_transfer", "multicaixa_express", "usdc"} and currency != "AOA":
        raise ValueError("Este método de pagamento só está disponível para planos em AOA.")
    if method == "unifi_transfer" and currency not in {"AOA", "USD"}:
        raise ValueError("A transferência UniFi só suporta planos em AOA ou USD.")


def unifi_transfer_amount(amount, plan_currency: str, aoa_per_usd) -> Decimal:
    currency = str(plan_currency or "AOA").strip().upper()
    value = Decimal(str(amount))
    if currency == "USD":
        result = value
    elif currency == "AOA":
        rate = Decimal(str(aoa_per_usd))
        if rate <= 0:
            raise ValueError("A taxa AOA/USD deve ser superior a zero.")
        result = value / rate
    else:
        raise ValueError("A transferência UniFi só suporta planos em AOA ou USD.")
    return result.quantize(Decimal("0.01"))
