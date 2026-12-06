"""DigiLocker as a document source (SPEC F18).

* `client.py`: OAuth 2.0 authorization-code client with PKCE for the DigiLocker
  "Requester" API (authorize -> token -> list issued documents -> fetch XML). The
  same client talks to the real service or to the mock; only the base URL differs.
* `mock_server.py`: a MOCK DigiLocker inside this app (`/api/mock-digilocker`) with the
  same flow and SYNTHETIC issued documents. Everything it returns is labelled MOCK.
* `importer.py`: issued-document XML -> our documents with trust=high (no OCR).

Production use needs DigiLocker partner onboarding via API Setu (an organisation
registered in India, server in India). This project only demonstrates the flow on
the mock; the real mode stays disabled without partner credentials. We never
scrape or automate the DigiLocker website (CLAUDE.md rule 8).
"""
