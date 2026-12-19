Eventix from Task-Web/eventix_web 4ed784f8c5ca666572e70a0e450e560617747d55 for OSWorld V2.1 task 21-021. Single-container FastAPI backend and built Vite frontend on port 8000. Initialize per-user concert/seat state via loopback PUT /api/state; all external media and links replaced with offline assets.

Save the selected seats with `PUT /api/eventix/cart`. The payment page submits the checkout and payment together to `POST /api/eventix/orders`. Retry the same request with the same order number if the response is lost. The confirmation page reads the saved receipt via `GET /api/eventix/orders/{order_number}`. The complete mock payment form stays in the operator snapshot for scoring.

Run the API tests from `backend` with `uv run --frozen --extra dev pytest -q`.
