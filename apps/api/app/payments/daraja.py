"""Thin client for Safaricom Daraja STK Push. Kept behind a small class so tests use a fake and no test
ever touches the network."""
import base64
from datetime import datetime

import httpx

from app.core.config import Settings

BASES = {"sandbox": "https://sandbox.safaricom.co.ke", "production": "https://api.safaricom.co.ke"}


class DarajaError(Exception):
    def __init__(self, message: str = "", definite: bool = True) -> None:
        super().__init__(message)
        self.definite = definite


class DarajaClient:
    def __init__(self, settings: Settings) -> None:
        self.s = settings
        self.base = BASES.get(settings.mpesa_env, BASES["sandbox"])

    @property
    def configured(self) -> bool:
        s = self.s
        return all([s.mpesa_consumer_key, s.mpesa_consumer_secret, s.mpesa_passkey, s.mpesa_callback_base_url, s.mpesa_callback_secret])

    def _token(self, http: httpx.Client) -> str:
        r = http.get(f"{self.base}/oauth/v1/generate", params={"grant_type": "client_credentials"}, auth=(self.s.mpesa_consumer_key, self.s.mpesa_consumer_secret))
        r.raise_for_status()
        return r.json()["access_token"]

    def stk_push(self, *, phone: str, amount_kes: int, account_ref: str, description: str, callback_url: str) -> dict:
        ts = datetime.utcnow().strftime("%Y%m%d%H%M%S")
        password = base64.b64encode(f"{self.s.mpesa_shortcode}{self.s.mpesa_passkey}{ts}".encode()).decode()
        body = {
            "BusinessShortCode": self.s.mpesa_shortcode, "Password": password, "Timestamp": ts,
            "TransactionType": "CustomerPayBillOnline", "Amount": amount_kes, "PartyA": phone,
            "PartyB": self.s.mpesa_shortcode, "PhoneNumber": phone, "CallBackURL": callback_url,
            "AccountReference": account_ref[:12], "TransactionDesc": description[:100],
        }
        try:
            with httpx.Client(timeout=15) as http:
                r = http.post(f"{self.base}/mpesa/stkpush/v1/processrequest", json=body, headers={"Authorization": f"Bearer {self._token(http)}"})
                r.raise_for_status()
                data = r.json()
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise DarajaError("Could not reach M-Pesa") from exc
        if str(data.get("ResponseCode")) != "0" or not data.get("CheckoutRequestID"):
            raise DarajaError(data.get("errorMessage") or data.get("ResponseDescription") or "M-Pesa rejected the request")
        return {"merchant_request_id": data.get("MerchantRequestID"), "checkout_request_id": data["CheckoutRequestID"]}


    def stk_query(self, checkout_request_id: str) -> dict:
        """Asks Safaricom what happened to a prompt. Returns {"result_code": int | None, "result_desc": str}.
        result_code is None while the transaction is still being processed. The answer carries no amount or
        receipt number, so it can prove failure but cannot, on its own, prove a payment matches an order."""
        ts = datetime.utcnow().strftime("%Y%m%d%H%M%S")
        password = base64.b64encode(f"{self.s.mpesa_shortcode}{self.s.mpesa_passkey}{ts}".encode()).decode()
        body = {"BusinessShortCode": self.s.mpesa_shortcode, "Password": password, "Timestamp": ts, "CheckoutRequestID": checkout_request_id}
        try:
            with httpx.Client(timeout=15) as http:
                r = http.post(f"{self.base}/mpesa/stkpushquery/v1/query", json=body, headers={"Authorization": f"Bearer {self._token(http)}"})
                if r.status_code >= 400:
                    err = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
                    if err.get("errorCode") == "500.001.1001":  # Daraja's wording for "still being processed"
                        return {"result_code": None, "result_desc": "Still processing"}
                    raise DarajaError("M-Pesa status check failed")
                data = r.json()
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise DarajaError("Could not reach M-Pesa") from exc
        try:
            code = int(data["ResultCode"])
        except (KeyError, TypeError, ValueError):
            return {"result_code": None, "result_desc": str(data.get("ResponseDescription", ""))[:300]}
        return {"result_code": code, "result_desc": str(data.get("ResultDesc", ""))[:300]}

    @property
    def b2c_configured(self) -> bool:
        s = self.s
        return all([s.mpesa_b2c_enabled, s.mpesa_consumer_key, s.mpesa_consumer_secret, s.mpesa_b2c_shortcode, s.mpesa_initiator_name, s.mpesa_security_credential, s.mpesa_callback_base_url, s.mpesa_callback_secret])

    def b2c_pay(self, *, originator_id: str, phone: str, amount_kes: int, remarks: str, result_url: str, timeout_url: str) -> dict:
        """Asks Safaricom to send money to a phone. A DarajaError with .definite=True means Safaricom clearly refused (safe to retry);
        otherwise the outcome is unknown and the caller must not retry until it is settled."""
        body = {
            "OriginatorConversationID": originator_id, "InitiatorName": self.s.mpesa_initiator_name, "SecurityCredential": self.s.mpesa_security_credential,
            "CommandID": "BusinessPayment", "Amount": amount_kes, "PartyA": self.s.mpesa_b2c_shortcode, "PartyB": phone,
            "Remarks": remarks[:100], "QueueTimeOutURL": timeout_url, "ResultURL": result_url, "Occassion": "Seller payout",
        }
        try:
            with httpx.Client(timeout=20) as http:
                r = http.post(f"{self.base}/mpesa/b2c/v3/paymentrequest", json=body, headers={"Authorization": f"Bearer {self._token(http)}"})
                if 400 <= r.status_code < 500:
                    err = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
                    raise DarajaError(str(err.get("errorMessage") or "M-Pesa rejected the request")[:200], definite=True)
                r.raise_for_status()
                data = r.json()
        except DarajaError:
            raise
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise DarajaError("Could not confirm with M-Pesa whether the payment was accepted", definite=False) from exc
        if str(data.get("ResponseCode")) != "0":
            raise DarajaError(str(data.get("ResponseDescription") or "M-Pesa rejected the request")[:200], definite=True)
        return {"conversation_id": data.get("ConversationID")}


def get_daraja() -> DarajaClient:
    from app.core.config import get_settings

    return DarajaClient(get_settings())
