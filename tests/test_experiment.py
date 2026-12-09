from nimbusdesk_support.experiment import ExperimentConfig


def test_baseline_and_candidate_differ_only_in_ranking() -> None:
    baseline = ExperimentConfig.model_validate(
        {
            "name": "baseline",
            "prompt_version": "support-v1",
            "knowledge_ranking": "vector",
            "knowledge_limit": 4,
            "memory_limit": 3,
            "agent_max_steps": 3,
            "max_tool_calls": 6,
        }
    )
    candidate = ExperimentConfig.model_validate(
        {
            **baseline.model_dump(),
            "name": "candidate",
            "knowledge_ranking": "hybrid",
        }
    )

    assert baseline.knowledge_ranking == "vector"
    assert candidate.knowledge_ranking == "hybrid"
    assert baseline.prompt_version == candidate.prompt_version
    assert baseline.knowledge_limit == candidate.knowledge_limit
