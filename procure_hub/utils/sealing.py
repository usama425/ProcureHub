"""Sealed bid envelopes.

A bid's technical and commercial parts are stored encrypted (Fernet, with the site's encryption key) from the
first draft on, so nobody reading the database or the desk sees a price before the opening. When a bid is
submitted its SHA-256 seal is computed over the exact content and printed on the bidder's receipt; at the
opening the envelopes are decrypted and the seal is checked again, so any change after submission shows.
"""

import json

from frappe.utils.password import decrypt, encrypt

from procure_hub.utils.calculations import canonical_json, seal_hash


def seal(payload: dict) -> str:
	return encrypt(canonical_json(payload or {}))


def unseal(token: str | None) -> dict:
	if not token:
		return {}
	return json.loads(decrypt(token))


def fingerprint(bid, technical: dict, commercial: dict) -> str:
	return seal_hash(bid.tender, bid.supplier, bid.revision, technical, commercial, bid.submitted_on)


def check(bid) -> tuple[bool, dict, dict]:
	"""Decrypt both envelopes of a submitted bid and check its seal. Returns (seal ok, technical, commercial)."""
	technical, commercial = unseal(bid.technical_payload), unseal(bid.commercial_payload)
	ok = bool(bid.seal_hash) and fingerprint(bid, technical, commercial) == bid.seal_hash
	return ok, technical, commercial
