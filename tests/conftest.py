"""Factory tests never touch a real product: point the factory at an empty temporary product before anything imports it."""
import os
import tempfile

os.environ["SMEDVERK_PRODUCT"] = tempfile.mkdtemp(prefix="smedverk-test-product-")
