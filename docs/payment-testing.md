# Paddle webhook testing

Use a Paddle sandbox notification destination and a test API deployment with its own database. Configure that deployment with the destination’s `PADDLE_WEBHOOK_SECRET`.

1. Set the notification URL to `https://<test-api-host>/webhooks/paddle`.
2. Use the [Paddle webhook simulator](https://developer.paddle.com/webhooks/simulator/) to send an event.
3. Check delivery in the Paddle dashboard and inspect the test API logs. A configured endpoint rejects requests with an invalid signature.
4. For a subscription lifecycle test, use an event that maps to a user and price in the test database. Confirm the user’s plan and expiry in the database and in **My Page → Subscription**.

The live receiver is `https://lexara-api-ijbt.onrender.com/webhooks/paddle`. Its logs are available in the `lexara-api` service on Render.

| Event | Handler |
| --- | --- |
| `subscription.created`, `subscription.updated` | `_handle_subscription_active` |
| `subscription.canceled` | `_handle_subscription_canceled` |
| `subscription.past_due` | `_handle_subscription_past_due` |
| `transaction.completed` | `_handle_transaction_completed` |
