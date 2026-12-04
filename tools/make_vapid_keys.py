"""Print a new VAPID key pair for push notifications, as two .env lines.

    python tools/make_vapid_keys.py

Put both lines in your hosting dashboard's environment variables (and .env if you
run the server locally). Keep VAPID_PRIVATE_KEY secret. Changing the keys later
means every device has to turn notifications on again.
"""

from base64 import urlsafe_b64encode

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


def b64(data: bytes) -> str:
    return urlsafe_b64encode(data).decode().rstrip("=")


key = ec.generate_private_key(ec.SECP256R1())
print("VAPID_PUBLIC_KEY=" + b64(key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)))
print("VAPID_PRIVATE_KEY=" + b64(key.private_numbers().private_value.to_bytes(32, "big")))
