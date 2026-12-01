# Testing and security practices

## Test isolation
Each test should run inside a transaction that is rolled back at the end, so tests never see each other's data. Tests that commit to a shared database pass alone and fail in a suite.

## Password storage
Passwords are hashed with a slow, salted algorithm such as argon2id. A plain SHA-256 of a password is not acceptable because it can be brute-forced quickly on GPUs.

## JWT validation
A JWT must be decoded with an explicit list of allowed algorithms. Accepting the algorithm named in the token header enables the algorithm-confusion attack.

## Rate limiting
Login and public endpoints are rate-limited per client address, and failure messages are generic so they do not reveal whether an account exists.
