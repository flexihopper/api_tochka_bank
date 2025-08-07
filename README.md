# Асинхронный клиент для Tochka API

Неофициальный асинхронный Python-клиент для работы с [Open API банка Точка v2](https://enter.tochka.com/doc/v2/redoc/). Библиотека предоставляет удобный доступ ко всем методам API, используя `aiohttp` для асинхронных запросов.

## Особенности

- **Асинхронность**: Построена на `asyncio` и `aiohttp`, идеально для современных веб-приложений.
- **Полное покрытие API**: Поддерживает все основные разделы API: Эквайринг, Счета, Платежи, СБП, Вебхуки и др.
- **Простая аутентификация**: Поддерживает аутентификацию как по JWT, так и по OAuth 2.0 (grant_type `client_credentials`).
- **Режимы работы**: Поддерживает как продуктивный (`production`), так и тестовый (`sandbox`) контуры.
- **Проверка вебхуков**: Встроенный статический метод для верификации JWT-пейлоада из вебхуков Точки.
- **Структурированность**: Методы клиента сгруппированы по разделам API (например, `client.acquiring`, `client.open_banking`), что делает код интуитивно понятным.

## Установка

1.  Клонируйте репозиторий с вашим проектом.
2.  Установите необходимые зависимости. Рекомендуется создать файл `requirements.txt` и добавить в него:
    ```
    aiohttp
    PyJWT
    ```
    Затем выполнить установку:
    ```bash
    pip install -r requirements.txt
    ```

## Быстрый старт

Ниже приведены примеры использования клиента.

### 1. Инициализация и аутентификация

Сначала необходимо импортировать и инициализировать клиент, передав ему ваши `client_id` и `client_secret`.

```python
import asyncio
from tochka import TochkaAPIClient, TochkaAPIError

# Ваши учетные данные
CLIENT_ID = "your_client_id"
CLIENT_SECRET = "your_client_secret"

# Инициализация клиента (по умолчанию в режиме production)
# Для песочницы используйте: TochkaAPIClient(..., sandbox=True)
client = TochkaAPIClient(
    client_id=CLIENT_ID,
    client_secret=CLIENT_SECRET,
    sandbox=True # Используем песочницу для примера
)
```

### 2. Получение токена доступа (OAuth 2.0)

Для выполнения запросов к API необходимо получить `access_token`, указав нужные права доступа (`scope`).

```python
async def get_token():
    try:
        # Запрашиваем права на просмотр счетов и балансов
        scope = "accounts balances"
        access_token = await client.get_token_for_permissions(scope)
        print(f"Успешно получен токен: {access_token[:15]}...")
        # Клиент автоматически сохранит этот токен для последующих запросов
    except TochkaAPIError as e:
        print(f"Ошибка при получении токена: {e}")

# Запуск асинхронной функции
asyncio.run(get_token())
```

### 3. Вызов методов API

После получения токена можно вызывать методы API. Структура вызовов соответствует разделам документации. Например, для работы с Open Banking используется `client.open_banking`.

```python
async def main():
    try:
        # --- Шаг 1: Аутентификация ---
        scope = "accounts"
        await client.get_token_for_permissions(scope)
        print("Аутентификация прошла успешно.")

        # --- Шаг 2: Вызов метода API ---
        # Получаем список счетов
        print("Запрашиваем список счетов...")
        accounts_data = await client.open_banking.get_accounts_list()
        
        print("\n--- Список счетов ---")
        for account in accounts_data.get("Data", {}).get("Account", []):
            print(f"Счет: {account['accountId']}, Статус: {account['status']}")
        print("---------------------\n")

    except TochkaAPIError as e:
        print(f"Произошла ошибка API: {e}")
    finally:
        # --- Шаг 3: Закрытие сессии ---
        await client.close()
        print("Сессия закрыта.")


# Запуск основного сценария
asyncio.run(main())
```

### 4. Проверка входящих вебхуков

Вы можете легко проверить подлинность данных, пришедших от Точки на ваш webhook-адрес, используя статический метод `verify_webhook_payload`.

```python
# JWT, полученный от вебхука Точки
webhook_jwt = "eyJhbGciOiJSUzI1NiIsImtpZCI6InRvY2hrYS1qd3Qta2V5In0..." 

try:
    # Верифицируем и декодируем payload
    decoded_payload = TochkaAPIClient.verify_webhook_payload(webhook_jwt)
    print("Вебхук успешно верифицирован!")
    print("Содержимое:", decoded_payload)
    
    # Далее ваша логика обработки события
    # Например, проверка статуса платежа
    if decoded_payload.get("status") == "SUCCESS":
        print("Платеж прошел успешно!")

except TochkaAPIError as e:
    print(f"Ошибка верификации вебхука: {e}")

```

## Структура клиента API

Все методы сгруппированы по объектам, соответствующим разделам официальной документации:

-   `client.acquiring` - Методы интернет-эквайринга.
-   `client.consent` - Управление разрешениями.
-   `client.invoice` - Работа со счетами на оплату и закрывающими документами.
-   `client.open_banking` - Получение информации по счетам, балансам, выпискам.
-   `client.payment` - Создание и подписание платежей.
-   `client.sbp` - Работа с Системой Быстрых Платежей (QR-коды, платежи, возвраты).
-   `client.webhook` - Управление подписками на вебхуки.

Названия методов внутри этих объектов (например, `get_accounts_list`) в основном соответствуют `operationId` из [документации API](https://enter.tochka.com/doc/v2/redoc/).