import json
from unittest.mock import patch

from scripts.verify_decisions_identity import SAVED_RECEIPT, replay


def test_saved_decisions_rebuild_without_a_network_read():
    with patch("socket.socket.connect", side_effect=AssertionError("offline replay opened a connection")):
        assert replay() == 0


def test_replay_fails_on_a_digest_mismatch(tmp_path):
    receipt = json.loads(SAVED_RECEIPT.read_text())
    receipt["bodies_sha256"] = "0" * 64
    changed = tmp_path / "receipt.json"
    changed.write_text(json.dumps(receipt))
    assert replay(changed) == 1
