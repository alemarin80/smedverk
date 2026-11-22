from smedverk import listen


class Flaky:
    """A channel whose first poll fails like a dropped connection, then delivers one message."""
    def __init__(self):
        self.sent, self.polls = [], 0

    def send(self, text):
        self.sent.append(text)

    def poll(self, wait_s):
        self.polls += 1
        if self.polls == 1:
            raise TimeoutError("The read operation timed out")
        return ["hello"] if self.polls == 2 else []


def test_listen_survives_a_network_error_and_keeps_answering():
    ch = Flaky()
    listen.listen(ch, pause_s=0, rounds=3)
    assert ch.polls == 3
    assert any("Commands:" in m for m in ch.sent)      # "hello" got the help text after the failed first poll
