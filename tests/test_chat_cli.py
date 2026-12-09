from scripts.chat_cli import build_parser


def test_cli_send_arguments() -> None:
    arguments = build_parser().parse_args(
        ["--user", "alice", "send", "C1", "Hello", "--key", "k1"]
    )
    assert arguments.user == "alice"
    assert arguments.command == "send"
    assert arguments.conversation_id == "C1"
    assert arguments.text == "Hello"
    assert arguments.key == "k1"
