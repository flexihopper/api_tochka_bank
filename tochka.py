from typing import Any, Dict, Optional, Union
from decimal import Decimal

import aiohttp
import jwt


class TochkaAPIError(Exception):
    """Кастомное исключение для ошибок API."""

    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = f"Ошибка API: {status_code}, {message}"
        super().__init__(self.message)


class TochkaAPIClient:
    """
    Асинхронный клиент для работы с Tochka Open API.
    """

    _PROD_URL = "https://enter.tochka.com/uapi"
    _SANDBOX_URL = "https://enter.tochka.com/sandbox/v2"
    _AUTH_URL = "https://enter.tochka.com/connect/token"

    # Публичный ключ для верификации JWT в вебхуках
    _TOCHKA_PUBLIC_KEY = {
        "kty": "RSA",
        "e": "AQAB",
        "n": "rwm77av7GIttq-JF1itEgLCGEZW_zz16RlUQVYlLbJtyRSu61fCec_rroP6PxjXU2uLzUOaGaLgAPeUZAJrGuVp9nryKgbZceHckdHDYgJd9TsdJ1MYUsXaOb9joN9vmsCscBx1lwSlFQyNQsHUsrjuDk-opf6RCuazRQ9gkoDCX70HV8WBMFoVm-YWQKJHZEaIQxg_DU4gMFyKRkDGKsYKA0POL-UgWA1qkg6nHY5BOMKaqxbc5ky87muWB5nNk4mfmsckyFv9j1gBiXLKekA_y4UwG2o1pbOLpJS3bP_c95rm4M9ZBmGXqfOQhbjz8z-s9C11i-jmOQ2ByohS-ST3E5sqBzIsxxrxyQDTw--bZNhzpbciyYW4GfkkqyeYoOPd_84jPTBDKQXssvj8ZOj2XboS77tvEO1n1WlwUzh8HPCJod5_fEgSXuozpJtOggXBv0C2ps7yXlDZf-7Jar0UYc_NJEHJF-xShlqd6Q3sVL02PhSCM-ibn9DN9BKmD",
    }

    def __init__(self, client_id: str, client_secret: str = "", sandbox: bool = False):
        self.client_id = client_id
        self.client_secret = client_secret
        self.base_url = self._SANDBOX_URL if sandbox else self._PROD_URL
        self.is_sandbox = sandbox

        self.session: Optional[aiohttp.ClientSession] = None
        self.access_token: Optional[str] = None
        self.jwt_token: Optional[str] = None

        # Инициализация вложенных классов для каждого раздела API
        self.acquiring = self.Acquiring(self)
        self.consent = self.Consent(self)
        self.invoice = self.Invoice(self)
        self.open_banking = self.OpenBanking(self)
        self.payment = self.Payment(self)
        self.sbp = self.SBP(self)
        self.webhook = self.Webhook(self)

    async def _get_session(self) -> aiohttp.ClientSession:
        """Инициализирует и возвращает aiohttp сессию."""
        if self.session is None or self.session.closed:
            self.session = aiohttp.ClientSession()
        return self.session

    async def _request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        json_data: Optional[Dict[str, Any]] = None,
        data: Optional[Dict[str, Any]] = None,  # для application/x-www-form-urlencoded
        headers: Optional[Dict[str, str]] = None,
    ) -> Union[Dict[str, Any], bytes]:
        """Основной метод для выполнения запросов к API."""
        session = await self._get_session()

        # В песочнице JWT-токен всегда один и тот же
        if self.is_sandbox:
            self.jwt_token = "sandbox.jwt.token"

        # Формируем заголовки
        request_headers = headers or {}
        if "Authorization" not in request_headers:
            token = self.jwt_token or self.access_token
            if not token:
                raise TochkaAPIError(
                    401,
                    "Токен не установлен. "
                    "Используйте set_jwt_token() или методы авторизации OAuth.",
                )
            request_headers["Authorization"] = f"Bearer {token}"

        if "Content-Type" not in request_headers and (json_data or data):
            request_headers["Content-Type"] = (
                "application/json" if json_data else "application/x-www-form-urlencoded"
            )

        url = f"{self.base_url}{path}"

        try:
            async with session.request(
                method,
                url,
                params=params,
                json=json_data,
                data=data,
                headers=request_headers,
            ) as response:
                if 200 <= response.status < 300:
                    # Если ответ - это PDF-файл, возвращаем байты
                    if response.content_type == "application/pdf":
                        return await response.read()
                    # Иначе, считаем, что это JSON
                    return await response.json()
                else:
                    error_text = await response.text()
                    raise TochkaAPIError(response.status, error_text)
        except aiohttp.ClientError as e:
            raise TochkaAPIError(500, f"Ошибка соединения: {e}")

    async def close(self):
        """Закрывает aiohttp сессию."""
        if self.session and not self.session.closed:
            await self.session.close()

    # --- Методы Аутентификации ---

    def set_jwt_token(self, jwt_token: str):
        """Устанавливает JWT токен для авторизации."""
        self.jwt_token = jwt_token
        self.access_token = None

    async def get_token_for_permissions(self, scope: str) -> str:
        """
        Получает токен для работы с разрешениями (grant_type=client_credentials).
        :param scope: Строка с разрешениями через пробел, например "accounts balances"
        :return: access_token
        """
        session = await self._get_session()
        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "grant_type": "client_credentials",
            "scope": scope,
        }
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        async with session.post(self._AUTH_URL, data=data, headers=headers) as response:
            if response.status == 200:
                token_data = await response.json()
                self.access_token = token_data["access_token"]
                return self.access_token
            else:
                error_text = await response.text()
                raise TochkaAPIError(
                    response.status, f"Ошибка получения токена: {error_text}"
                )

    # ... другие методы OAuth 2.0 можно добавить по аналогии (exchange_code, refresh_token) ...

    # --- Вспомогательный метод для верификации Вебхуков ---

    @staticmethod
    def verify_webhook_payload(payload: str) -> Dict[str, Any]:
        """
        Проверяет подпись JWT, полученного в вебхуке, и возвращает его содержимое.
        """
        try:
            jwk_key = jwt.PyJWK(TochkaAPIClient._TOCHKA_PUBLIC_KEY)
            decoded_payload = jwt.decode(
                payload,
                jwk_key.key,
                algorithms=["RS256"],
            )
            return decoded_payload
        except jwt.exceptions.InvalidSignatureError:
            raise TochkaAPIError(400, "Неверная подпись вебхука.")
        except jwt.exceptions.DecodeError as e:
            raise TochkaAPIError(400, f"Ошибка декодирования вебхука: {e}")

    # --- Вложенные классы для разделов API ---

    class Acquiring:
        def __init__(self, client: "TochkaAPIClient"):
            self._client = client

        async def get_payment_operation_list(
            self, customerCode: str, **kwargs
        ) -> Dict[str, Any]:
            """Получить список платежных операций."""
            params = {"customerCode": customerCode, **kwargs}
            return await self._client._request(
                "GET", "/acquiring/v1.0/payments", params=params
            )

        async def create_payment_operation(
            self, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Создать платежную операцию (ссылку на оплату)."""
            return await self._client._request(
                "POST", "/acquiring/v1.0/payments", json_data=data
            )

        async def get_payment_operation_info(self, operationId: str) -> Dict[str, Any]:
            """Получить информацию о платежной операции."""
            path = f"/acquiring/v1.0/payments/{operationId}"
            return await self._client._request("GET", path)

        async def capture_payment(self, operationId: str) -> Dict[str, Any]:
            """Подтвердить списание (Capture) для двухэтапной оплаты."""
            path = f"/acquiring/v1.0/payments/{operationId}/capture"
            return await self._client._request("POST", path)

        async def refund_payment_operation(
            self, operationId: str, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Выполнить возврат по операции."""
            path = f"/acquiring/v1.0/payments/{operationId}/refund"
            return await self._client._request("POST", path, json_data=data)

        async def create_payment_operation_with_receipt(
            self, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Создать платежную операцию с чеком."""
            return await self._client._request(
                "POST", "/acquiring/v1.0/payments_with_receipt", json_data=data
            )

        async def get_retailers(self, customerCode: str) -> Dict[str, Any]:
            """Получить список торговых точек."""
            params = {"customerCode": customerCode}
            return await self._client._request(
                "GET", "/acquiring/v1.0/retailers", params=params
            )

        # Методы для подписок

        async def create_subscription(self, data: Dict[str, Any]) -> Dict[str, Any]:
            """Создать подписку (рекуррентный платеж)."""
            return await self._client._request(
                "POST", "/acquiring/v1.0/subscriptions", json_data=data
            )

        async def get_subscription_list(
            self, customerCode: str, **kwargs
        ) -> Dict[str, Any]:
            """Получить список подписок."""
            params = {"customerCode": customerCode, **kwargs}
            return await self._client._request(
                "GET", "/acquiring/v1.0/subscriptions", params=params
            )

        async def charge_subscription(
            self, operationId: str, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Списать средства по подписке."""
            path = f"/acquiring/v1.0/subscriptions/{operationId}/charge"
            return await self._client._request("POST", path, json_data=data)

        async def set_subscription_status(
            self, operationId: str, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Установить статус подписки."""
            path = f"/acquiring/v1.0/subscriptions/{operationId}/status"
            return await self._client._request("POST", path, json_data=data)

        async def get_subscription_status(self, operationId: str) -> Dict[str, Any]:
            """Получить статус подписки."""
            path = f"/acquiring/v1.0/subscriptions/{operationId}/status"
            return await self._client._request("GET", path)

        async def create_subscription_with_receipt(
            self, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Создать подписку с чеком."""
            path = "/acquiring/v1.0/subscriptions_with_receipt"
            return await self._client._request("POST", path, json_data=data)

    class Consent:
        def __init__(self, client: "TochkaAPIClient"):
            self._client = client

        async def get_all_consents_list(self, **kwargs) -> Dict[str, Any]:
            """Получить список всех разрешений."""
            headers = (
                {"customer-code": kwargs.get("customer_code")}
                if "customer_code" in kwargs
                else {}
            )
            return await self._client._request(
                "GET", "/consent/v1.0/consents", headers=headers
            )

        async def create_new_consent(self, data: Dict[str, Any]) -> Dict[str, Any]:
            """Создать новое разрешение."""
            return await self._client._request(
                "POST", "/consent/v1.0/consents", json_data=data
            )

        async def get_all_child_consents(self, consentId: str) -> Dict[str, Any]:
            """Получить все дочерние разрешения."""
            path = f"/consent/v1.0/consents/{consentId}/child"
            return await self._client._request("GET", path)

        async def get_consent_info(self, consentId: str, **kwargs) -> Dict[str, Any]:
            """Получить информацию о разрешении."""
            path = f"/consent/v1.0/{consentId}"
            headers = (
                {"customer-code": kwargs.get("customer_code")}
                if "customer_code" in kwargs
                else {}
            )
            return await self._client._request("GET", path, headers=headers)

    class Invoice:
        def __init__(self, client: "TochkaAPIClient"):
            self._client = client

        async def create_invoice(self, data: Dict[str, Any]) -> Dict[str, Any]:
            """Создать счет на оплату."""
            return await self._client._request(
                "POST", "/invoice/v1.0/bills", json_data=data
            )

        async def delete_invoice(
            self, customerCode: str, documentId: str
        ) -> Dict[str, Any]:
            """Удалить счет на оплату."""
            path = f"/invoice/v1.0/bills/{customerCode}/{documentId}"
            return await self._client._request("DELETE", path)

        async def send_invoice_to_email(
            self, customerCode: str, documentId: str, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Отправить счет на email."""
            path = f"/invoice/v1.0/bills/{customerCode}/{documentId}/email"
            return await self._client._request("POST", path, json_data=data)

        async def get_invoice(self, customerCode: str, documentId: str) -> bytes:
            """Получить файл счета (PDF)."""
            path = f"/invoice/v1.0/bills/{customerCode}/{documentId}/file"
            return await self._client._request("GET", path)

        async def get_invoice_payment_status(
            self, customerCode: str, documentId: str
        ) -> Dict[str, Any]:
            """Получить статус оплаты счета."""
            path = f"/invoice/v1.0/bills/{customerCode}/{documentId}/payment-status"
            return await self._client._request("GET", path)

        async def create_closing_document(self, data: Dict[str, Any]) -> Dict[str, Any]:
            """Создать закрывающий документ."""
            return await self._client._request(
                "POST", "/invoice/v1.0/closing-documents", json_data=data
            )

        async def delete_closing_documents(
            self, customerCode: str, documentId: str
        ) -> Dict[str, Any]:
            """Удалить закрывающий документ."""
            path = f"/invoice/v1.0/closing-documents/{customerCode}/{documentId}"
            return await self._client._request("DELETE", path)

        async def send_closing_documents_to_email(
            self, customerCode: str, documentId: str, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Отправить закрывающий документ на email."""
            path = f"/invoice/v1.0/closing-documents/{customerCode}/{documentId}/email"
            return await self._client._request("POST", path, json_data=data)

        async def get_closing_document(
            self, customerCode: str, documentId: str
        ) -> bytes:
            """Получить файл закрывающего документа (PDF)."""
            path = f"/invoice/v1.0/closing-documents/{customerCode}/{documentId}/file"
            return await self._client._request("GET", path)

    class OpenBanking:
        def __init__(self, client: "TochkaAPIClient"):
            self._client = client

        async def get_accounts_list(self) -> Dict[str, Any]:
            """Получить список счетов."""
            return await self._client._request("GET", "/open-banking/v1.0/accounts")

        async def get_account_info(self, accountId: str) -> Dict[str, Any]:
            """Получить информацию о счете."""
            path = f"/open-banking/v1.0/accounts/{accountId.replace('/', '%2F')}"
            return await self._client._request("GET", path)

        async def get_authorized_card_transactions(
            self, accountId: str
        ) -> Dict[str, Any]:
            """Получить авторизованные карточные транзакции."""
            path = f"/open-banking/v1.0/accounts/{accountId.replace('/', '%2F')}/authorized-card-transactions"
            return await self._client._request("GET", path)

        async def get_balance_info(self, accountId: str) -> Dict[str, Any]:
            """Получить информацию о балансе."""
            path = (
                f"/open-banking/v1.0/accounts/{accountId.replace('/', '%2F')}/balances"
            )
            return await self._client._request("GET", path)

        async def get_statement(
            self, accountId: str, statementId: str
        ) -> Dict[str, Any]:
            """Получить выписку."""
            path = f"/open-banking/v1.0/accounts/{accountId.replace('/', '%2F')}/statements/{statementId}"
            return await self._client._request("GET", path)

        async def get_balances_list(self) -> Dict[str, Any]:
            """Получить список балансов."""
            return await self._client._request("GET", "/open-banking/v1.0/balances")

        async def get_customers_list(self) -> Dict[str, Any]:
            """Получить список клиентов."""
            return await self._client._request("GET", "/open-banking/v1.0/customers")

        async def get_customer_info(self, customerCode: str) -> Dict[str, Any]:
            """Получить информацию о клиенте."""
            path = f"/open-banking/v1.0/customers/{customerCode}"
            return await self._client._request("GET", path)

        async def init_statement(self, data: Dict[str, Any]) -> Dict[str, Any]:
            """Инициировать создание выписки."""
            return await self._client._request(
                "POST", "/open-banking/v1.0/statements", json_data=data
            )

        async def get_statements_list(self, **kwargs) -> Dict[str, Any]:
            """Получить список выписок."""
            return await self._client._request(
                "GET", "/open-banking/v1.0/statements", params=kwargs
            )

    class Payment:
        def __init__(self, client: "TochkaAPIClient"):
            self._client = client

        async def create_payment_for_sign(self, data: Dict[str, Any]) -> Dict[str, Any]:
            """Создать платеж на подпись."""
            return await self._client._request(
                "POST", "/payment/v1.0/for-sign", json_data=data
            )

        async def get_payment_for_sign_list(self, customerCode: str) -> Dict[str, Any]:
            """Получить список платежей на подпись."""
            params = {"customerCode": customerCode}
            return await self._client._request(
                "GET", "/payment/v1.0/for-sign", params=params
            )

        async def create_payment(self, data: Dict[str, Any]) -> Dict[str, Any]:
            """Создать и подписать платеж."""
            return await self._client._request(
                "POST", "/payment/v1.0/order", json_data=data
            )

        async def create_internal_transfer(
            self,
            from_account: str,
            to_account: str,
            amount: Union[float, Decimal],
            purpose: str,
            recipient_name: str,
            recipient_inn: str,
            bank_code: str,
        ) -> Dict[str, Any]:
            """
            Создать платеж для перевода между своими счетами (на подпись).
            """
            from datetime import datetime

            data = {
                "Data": {
                    "accountCode": from_account,
                    "bankCode": bank_code,
                    "counterpartyBankBic": bank_code,
                    "counterpartyAccountNumber": to_account,
                    "counterpartyName": recipient_name,
                    "counterpartyINN": recipient_inn,
                    "paymentAmount": str(amount),
                    "paymentDate": datetime.now().strftime("%Y-%m-%d"),
                    "paymentPurpose": f"{purpose}. НДС не облагается.",
                }
            }
            return await self.create_payment_for_sign(data)

        async def create_external_transfer(
            self,
            from_account: str,
            sender_bank_code: str,
            to_account: str,
            amount: Union[float, Decimal],
            purpose: str,
            recipient_name: str,
            recipient_inn: str,
            recipient_kpp: str,
            recipient_bic: str,
            recipient_corr_account: str,
            payer_inn: Optional[str] = None,
            payer_kpp: Optional[str] = None,
            tax_info: str = "НДС не облагается.",
        ) -> Dict[str, Any]:
            """
            Создать платеж для перевода контрагенту в другой банк (на подпись).
            """
            from datetime import datetime

            payload_data = {
                "accountCode": from_account,
                "bankCode": sender_bank_code,
                "counterpartyBankBic": recipient_bic,
                "counterpartyAccountNumber": to_account,
                "counterpartyBankCorrAccount": recipient_corr_account,
                "counterpartyName": recipient_name,
                "counterpartyINN": recipient_inn,
                "counterpartyKPP": recipient_kpp,
                "paymentAmount": str(amount),
                "paymentDate": datetime.now().strftime("%Y-%m-%d"),
                "paymentPurpose": f"{purpose} {tax_info}".strip(),
            }
            if payer_inn:
                payload_data["payerINN"] = payer_inn
            if payer_kpp:
                payload_data["payerKPP"] = payer_kpp

            data = {"Data": payload_data}
            return await self.create_payment_for_sign(data)

        async def get_payment_status(self, requestId: str) -> Dict[str, Any]:
            """Получить статус платежа."""
            path = f"/payment/v1.0/status/{requestId}"
            return await self._client._request("GET", path)

    class SBP:
        def __init__(self, client: "TochkaAPIClient"):
            self._client = client

        async def get_accounts_list(self, legalId: str) -> Dict[str, Any]:
            """Получить список счетов юрлица в СБП."""
            path = f"/sbp/v1.0/account/{legalId}"
            return await self._client._request("GET", path)

        async def register_b2b_qr_code(
            self, merchantId: str, accountId: str, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Зарегистрировать B2B QR-код."""
            path = f"/sbp/v1.0/b2b-qr-code/merchant/{merchantId}/{accountId.replace('/', '%2F')}"
            return await self._client._request("POST", path, json_data=data)

        async def get_b2b_qr_code(self, qrcId: str, **kwargs) -> Dict[str, Any]:
            """Получить информацию о B2B QR-коде."""
            path = f"/sbp/v1.0/b2b-qr-code/{qrcId}"
            return await self._client._request("GET", path, params=kwargs)

        async def register_cashbox_qrcode(self, data: Dict[str, Any]) -> Dict[str, Any]:
            """Зарегистрировать кассовый QR-код."""
            return await self._client._request(
                "POST", "/sbp/v1.0/cashbox-qr-code", json_data=data
            )

        async def get_cashbox_qrcode_list(
            self, merchantId: str, accountId: str
        ) -> Dict[str, Any]:
            """Получить список кассовых QR-кодов."""
            path = f"/sbp/v1.0/cashbox-qr-code/merchant/{merchantId}/{accountId.replace('/', '%2F')}"
            return await self._client._request("GET", path)

        async def get_cashbox_qrcode(
            self, qrcId: str, data: Optional[Dict[str, Any]] = None
        ) -> Dict[str, Any]:
            """Получить информацию о кассовом QR-коде."""
            path = f"/sbp/v1.0/cashbox-qr-code/{qrcId}"
            return await self._client._request("POST", path, json_data=data)

        async def change_cashbox_qrcode_account(
            self, qrcId: str, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Изменить счет для кассового QR-кода."""
            path = f"/sbp/v1.0/cashbox-qr-code/{qrcId}/account"
            return await self._client._request("POST", path, json_data=data)

        async def activate_cashbox_qrcode(
            self, qrcId: str, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Активировать кассовый QR-код."""
            path = f"/sbp/v1.0/cashbox-qr-code/{qrcId}/activate"
            return await self._client._request("POST", path, json_data=data)

        async def deactivate_cashbox_qrcode(self, qrcId: str) -> Dict[str, Any]:
            """Деактивировать кассовый QR-код."""
            path = f"/sbp/v1.0/cashbox-qr-code/{qrcId}/deactivate"
            return await self._client._request("POST", path)

        async def get_cashbox_qrcode_operation_info(
            self, qrcId: str, paramsId: str
        ) -> Dict[str, Any]:
            """Получить информацию об операции по кассовому QR-коду."""
            path = f"/sbp/v1.0/cashbox-qr-code/{qrcId}/operation"
            return await self._client._request(
                "GET", path, params={"paramsId": paramsId}
            )

        async def get_cashbox_qrcode_status(self, qrcId: str) -> Dict[str, Any]:
            """Получить статус кассового QR-кода."""
            path = f"/sbp/v1.0/cashbox-qr-code/{qrcId}/status"
            return await self._client._request("GET", path)

        async def get_customer_info(
            self, customerCode: str, bankCode: str
        ) -> Dict[str, Any]:
            """Получить информацию о клиенте в СБП."""
            path = f"/sbp/v1.0/customer/{customerCode}/{bankCode}"
            return await self._client._request("GET", path)

        async def get_payments(self, customerCode: str, **kwargs) -> Dict[str, Any]:
            """Получить платежи СБП."""
            params = {"customerCode": customerCode, **kwargs}
            return await self._client._request(
                "GET", "/sbp/v1.0/get-sbp-payments", params=params
            )

        async def get_legal_entity(self, legalId: str) -> Dict[str, Any]:
            """Получить юрлицо в СБП."""
            path = f"/sbp/v1.0/legal-entity/{legalId}"
            return await self._client._request("GET", path)

        async def set_legal_entity_status(
            self, legalId: str, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Установить статус юрлица в СБП."""
            path = f"/sbp/v1.0/legal-entity/{legalId}"
            return await self._client._request("POST", path, json_data=data)

        async def register_merchant(
            self, legalId: str, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Зарегистрировать торговую точку в СБП."""
            path = f"/sbp/v1.0/merchant/legal-entity/{legalId}"
            return await self._client._request("POST", path, json_data=data)

        async def get_merchants_list(self, legalId: str) -> Dict[str, Any]:
            """Получить список торговых точек в СБП."""
            path = f"/sbp/v1.0/merchant/legal-entity/{legalId}"
            return await self._client._request("GET", path)

        async def set_merchant_status(
            self, merchantId: str, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Установить статус торговой точки в СБП."""
            path = f"/sbp/v1.0/merchant/{merchantId}"
            return await self._client._request("PUT", path, json_data=data)

        async def get_merchant(self, merchantId: str) -> Dict[str, Any]:
            """Получить информацию о торговой точке в СБП."""
            path = f"/sbp/v1.0/merchant/{merchantId}"
            return await self._client._request("GET", path)

        async def get_qr_codes_list(self, legalId: str) -> Dict[str, Any]:
            """Получить список QR-кодов в СБП."""
            path = f"/sbp/v1.0/qr-code/legal-entity/{legalId}"
            return await self._client._request("GET", path)

        async def register_qr_code(
            self, merchantId: str, accountId: str, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Зарегистрировать QR-код в СБП."""
            path = f"/sbp/v1.0/qr-code/merchant/{merchantId}/{accountId.replace('/', '%2F')}"
            return await self._client._request("POST", path, json_data=data)

        async def get_qr_code(self, qrcId: str) -> Dict[str, Any]:
            """Получить информацию о QR-коде в СБП."""
            path = f"/sbp/v1.0/qr-code/{qrcId}"
            return await self._client._request("GET", path)

        async def get_qr_codes_payment_status(self, qrc_ids: str) -> Dict[str, Any]:
            """Получить статус оплаты по QR-кодам в СБП."""
            path = f"/sbp/v1.0/qr-codes/{qrc_ids}/payment-status"
            return await self._client._request("GET", path)

        async def start_refund(self, data: Dict[str, Any]) -> Dict[str, Any]:
            """Инициировать возврат в СБП."""
            return await self._client._request(
                "POST", "/sbp/v1.0/refund", json_data=data
            )

        async def get_refund_data(self, request_id: str) -> Dict[str, Any]:
            """Получить данные о возврате в СБП."""
            path = f"/sbp/v1.0/refund/{request_id}"
            return await self._client._request("GET", path)

        async def register_legal_entity(self, data: Dict[str, Any]) -> Dict[str, Any]:
            """Зарегистрировать юрлицо в СБП."""
            return await self._client._request(
                "POST", "/sbp/v1.0/register-sbp-legal-entity", json_data=data
            )

    class Webhook:
        def __init__(self, client: "TochkaAPIClient"):
            self._client = client

        async def create_webhook(
            self, client_id: str, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Создать вебхук."""
            path = f"/webhook/v1.0/{client_id}"
            return await self._client._request("PUT", path, json_data=data)

        async def edit_webhook(
            self, client_id: str, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Изменить вебхук."""
            path = f"/webhook/v1.0/{client_id}"
            return await self._client._request("POST", path, json_data=data)

        async def get_webhooks(self, client_id: str) -> Dict[str, Any]:
            """Получить вебхуки."""
            path = f"/webhook/v1.0/{client_id}"
            return await self._client._request("GET", path)

        async def delete_webhook(self, client_id: str) -> Dict[str, Any]:
            """Удалить вебхук."""
            path = f"/webhook/v1.0/{client_id}"
            return await self._client._request("DELETE", path)

        async def send_webhook(
            self, client_id: str, data: Dict[str, Any]
        ) -> Dict[str, Any]:
            """Отправить тестовый вебхук."""
            path = f"/webhook/v1.0/{client_id}/test_send"
            return await self._client._request("POST", path, json_data=data)
