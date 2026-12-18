# Authentication API

- Own credential verification, sessions, logout and self-service registration. Deployments bootstrap the administrator from environment configuration. Signup creates only reader accounts, observes the runtime registration switch and rate limits, and issues a session after the account is stored. Never write passwords to source, responses or logs.
- Preserve hashed credential/session storage and authentication boundaries. Refresh private data after identity changes.
- The shared session recheck binds private event streams to their original cookie and owner; expiry or revocation must stop delivery without changing a session.
- Test rejected credentials, secure-cookie configuration, session invalidation, origin checks, registration on/off, role boundaries and uniqueness under concurrency when affected.
