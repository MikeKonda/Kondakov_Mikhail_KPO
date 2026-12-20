Асинхронное межсервисное взаимодействие «ВышМаркет» ДЗ4 по КПО
Кондаков Михаил Андреевич БПИ257

ЗАПУСК ПРОЕКТА

docker compose up --build

Swagger:
http://localhost:8001/docs — Payments Service
http://localhost:8002/docs — Orders Service

RabbitMQ UI: http://localhost:15672, guest/guest.

В каждом запросе передаётся заголовок X-User-Id — по нему определяются владелец счёта и владелец заказа.

АРХИТЕКТУРА

Система разделена на два сервиса, общающихся через брокер:

1. Payments Service (порт 8001): создание счёта, пополнение, просмотр баланса, база payments.
2. Orders Service (порт 8002): создание заказа, список заказов, статус заказа, база orders.

Между сервисами - RabbitMQ. Очереди payment_tasks (задача на оплату) и payment_results (результат оплаты). Маршрутизация идёт по портам.

API

Payments:
- POST /accounts - создать счёт.
- POST /accounts/top-up - пополнить счёт, тело {"amount": N}.
- GET /accounts/balance - баланс.

Orders:
- POST /orders - создать заказ, тело {"amount": N, "description": "..."}.
- GET /orders - список заказов.
- GET /orders/{id} - статус заказа.

Статусы заказа: NEW, FINISHED, CANCELLED.

СЦЕНАРИЙ СОЗДАНИЯ ЗАКАЗА И АВТООПЛАТЫ

1. Пользователь отправляет POST /orders в Orders Service.
2. Orders Service создаёт заказ и запись в outbox с задачей на оплату.
3. Фоновый воркер Orders Service читает неопубликованные записи outbox и публикует их в очередь payment_tasks. После публикации запись помечается published = true.
4. Payments Service читает сообщение из payment_tasks и в одной транзакции:
   - вставляет message_id в inbox через ON CONFLICT DO NOTHING;
   - вставляет платёж в payments через ON CONFLICT DO NOTHING по order_id;
   - пытается списать сумму атомарно: UPDATE accounts SET balance = balance - amount WHERE user_id = ... AND balance >= amount RETURNING id;
   - выставляет статус платежа SUCCESS при успешном списании, иначе FAILED;
   - пишет в outbox событие о результате оплаты.
5. Фоновый воркер Payments Service публикует событие из outbox в очередь payment_results.
6. Orders Service читает событие из payment_results и обновляет статус заказа: SUCCESS → FINISHED, FAILED → CANCELLED. Обновление выполняется через UPDATE orders SET status = ... WHERE id = ... AND status = NEW.

ОБЕСПЕЧЕНИЕ ОТКАЗОУСТОЙЧИВОСТИ

Доставка сообщений. RabbitMQ в режиме at-least-once: сообщения persistent, очереди durable, подтверждение только после успешной транзакции. При падении потребителя сообщение будет доставлено повторно.

Transactional Outbox в Orders Service. Заказ и задача на оплату создаются в одной транзакции. При падении до публикации запись останется в outbox с published = false и будет опубликована после перезапуска. Публикация идёт через SELECT ... FOR UPDATE SKIP LOCKED, чтобы несколько экземпляров не обработали одну запись дважды.

Transactional Inbox в Payments Service. message_id уникален в таблице inbox, вставка через ON CONFLICT DO NOTHING. При повторной доставке вставка не проходит, обработка прекращается. Это защищает от повторного списания.

Transactional Outbox в Payments Service. Событие о результате оплаты пишется в outbox в той же транзакции, что и списание. Результат оплаты не потеряется при падении между списанием и публикацией.

Идемпотентность списания. Списание - одна атомарная инструкция UPDATE с условием balance >= amount. Повторное применение того же сообщения не проходит через inbox, деньги списываются не более одного раза за заказ. Дополнительно payments имеет уникальный индекс по order_id: другое message_id с тем же order_id не создаст второй платёж.

Параллельные операции по балансу. Изменение баланса выполняется атомарным UPDATE ... SET balance = balance ± amount. PostgreSQL блокирует строку на время инструкции, поэтому параллельные списания и пополнения не приводят к потерянным обновлениям.

Идемпотентность обновления статуса заказа. UPDATE ограничен условием status = NEW. Повторная обработка события о том же заказе не меняет статус, если он уже выставлен.

ОГРАНИЧЕНИЯ

Остатки на складе не моделируются. У одного пользователя не более одного счёта. API Gateway не реализован отдельным сервисом.

РОЛЬ ИИ В РЕШЕНИИ

ИИ-помощник использовался как инструмент для генерации базового каркаса проекта и составления README.