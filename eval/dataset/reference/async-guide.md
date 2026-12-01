# Async Python services

## The event loop
asyncio runs coroutines on a single-threaded event loop. A coroutine yields control only at an await. One blocking call, such as time.sleep or a synchronous database driver, stalls every request served by that loop.

## FastAPI concurrency
FastAPI runs async def endpoints on the event loop and plain def endpoints in a thread pool. CPU-bound work belongs in a process pool or a background worker, never in an async endpoint.

## Cancellation and timeouts
asyncio.wait_for cancels the awaited task when the timeout expires; the task receives CancelledError at its current await. Code must not swallow CancelledError, or cancellation never completes.

## Connection pools
An async engine keeps a pool of connections; each request should check one out for the shortest time possible. Holding a connection across an external HTTP call exhausts the pool under load.
