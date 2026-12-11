from nimbusdesk_support.agent_tools import TOOL_SCHEMAS


def test_tool_schemas_do_not_accept_trusted_identity_fields() -> None:
    names = {
        tool["function"]["name"]
        for tool in TOOL_SCHEMAS
    }
    assert names == {
        "search_knowledge",
        "get_account",
        "get_service_status",
        "get_ticket",
        "prepare_ticket"
    }

    for tool in TOOL_SCHEMAS:
        properties = tool["function"]["parameters"].get(
            "properties",
            {},
        )
        assert "user_id" not in properties
        assert "tenant_id" not in properties
        assert "region" not in properties
        assert tool["function"]["parameters"]["additionalProperties"] is False
