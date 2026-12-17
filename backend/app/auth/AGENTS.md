# Authentication API

- Own credential verification, sessions, logout and closed registration. Credentials come from environment configuration; never write passwords to source, responses or logs.
- Preserve hashed credential/session storage and authentication boundaries. Refresh private data after identity changes.
- The shared session recheck binds private event streams to their original cookie and owner; expiry or revocation must stop delivery without changing a session.
- Test rejected credentials, secure-cookie configuration, session invalidation, origin checks and closed registration when affected.
