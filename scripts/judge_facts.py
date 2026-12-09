import argparse
import asyncio
import json
from pathlib import Path

from openai import AsyncOpenAI
from pydantic import BaseModel, ValidationError

from nimbusdesk_support.config import get_settings
from nimbusdesk_support.llm_retry import with_llm_retries

JUDGE_MODEL = "qwen2.5-7b-instruct"
JUDGE_PROMPT_VERSION = "single-fact-judge-v1"


class SingleJudgeResponse(BaseModel):
    score: int
    explanation: str


def parse_json_object(text: str) -> dict[str, object]:
    start = text.find("{")
    if start < 0:
        raise ValueError("Judge returned no JSON object")
    value, _ = json.JSONDecoder().raw_decode(text[start:])
    if not isinstance(value, dict):
        raise ValueError("Judge response is not an object")
    return value


def judge_prompt(fact: str, answer: str) -> str:
    return f"""
Ты строгий оценщик ответа поддержки NimbusDesk.

Проверь ровно один обязательный факт:
- 1: факт явно подтверждается ответом и не противоречит ему;
- 0: факт отсутствует, неверен, противоречив или выдуман.

Не используй знания вне ответа и не оценивай стиль.
Верни только JSON без markdown:
{{"score": 0 или 1, "explanation": "краткая причина"}}

Обязательный факт:
{json.dumps(fact, ensure_ascii=False)}

Ответ агента:
{answer}
""".strip()


async def judge_fact(
    client: AsyncOpenAI,
    fact: str,
    answer: str,
) -> tuple[SingleJudgeResponse, dict[str, int], str]:
    usage = {"input_tokens": 0, "output_tokens": 0}
    raw = ""

    for _ in range(2):
        response = await with_llm_retries(
            lambda: client.chat.completions.create(
                model=JUDGE_MODEL,
                messages=[
                    {
                        "role": "user",
                        "content": judge_prompt(fact, answer),
                    }
                ],
                temperature=0,
                max_tokens=256,
            )
        )
        usage["input_tokens"] += response.usage.prompt_tokens
        usage["output_tokens"] += response.usage.completion_tokens
        raw = response.choices[0].message.content or ""

        try:
            parsed = parse_json_object(raw)
            judged = SingleJudgeResponse.model_validate(parsed)
            if judged.score not in {0, 1}:
                raise ValueError("Judge score must be 0 or 1")
            if not judged.explanation.strip():
                raise ValueError("Empty judge explanation")
            return judged, usage, raw
        except (ValueError, ValidationError):
            continue

    raise ValueError(f"Invalid judge response twice: {raw}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--attempt", type=int, required=True)
    parser.add_argument("--output-prefix", required=True)
    arguments = parser.parse_args()

    source = Path(
        f"artifacts/eval-{arguments.config}-attempt{arguments.attempt}.jsonl"
    )
    cases = {
        case["case_id"]: case
        for case in (
            json.loads(line)
            for line in Path("data/cases_eval.jsonl")
            .read_text()
            .splitlines()
        )
    }
    results = [
        json.loads(line)
        for line in source.read_text().splitlines()
    ]

    settings = get_settings()
    client = AsyncOpenAI(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        max_retries=0,
    )
    judged_results = []
    judge_input_tokens = 0
    judge_output_tokens = 0

    for result in results:
        case = cases[result["case_id"]]
        message_case_steps = [
            step for step in case["steps"] if step["operation"] == "message"
        ]
        message_results = [
            step
            for step in result["steps"]
            if step.get("operation") == "message"
        ]

        for case_step, result_step in zip(
            message_case_steps,
            message_results,
            strict=True,
        ):
            facts = case_step.get("required_facts", [])
            if not facts:
                continue

            scores = []
            explanations = []
            raw_outputs = []

            for fact in facts:
                judged, usage, raw = await judge_fact(
                    client,
                    fact,
                    result_step["answer"],
                )
                judge_input_tokens += usage["input_tokens"]
                judge_output_tokens += usage["output_tokens"]
                scores.append(judged.score)
                explanations.append(judged.explanation)
                raw_outputs.append(raw)

            judged_results.append(
                {
                    "case_id": result["case_id"],
                    "config": arguments.config,
                    "attempt": arguments.attempt,
                    "request_id": result_step["request_id"],
                    "required_facts": facts,
                    "scores": scores,
                    "explanations": explanations,
                    "answer": result_step["answer"],
                    "raw_judge": raw_outputs,
                    "judge_model": JUDGE_MODEL,
                    "judge_prompt_version": JUDGE_PROMPT_VERSION,
                }
            )

    fact_total = sum(
        len(result["scores"])
        for result in judged_results
    )
    fact_hits = sum(
        sum(result["scores"])
        for result in judged_results
    )
    summary = {
        "config": arguments.config,
        "attempt": arguments.attempt,
        "judge_model": JUDGE_MODEL,
        "judge_prompt_version": JUDGE_PROMPT_VERSION,
        "facts_total": fact_total,
        "facts_supported": fact_hits,
        "facts_score": (
            fact_hits / fact_total if fact_total else None
        ),
        "judge_input_tokens": judge_input_tokens,
        "judge_output_tokens": judge_output_tokens,
    }

    prefix = Path(arguments.output_prefix)
    prefix.parent.mkdir(parents=True, exist_ok=True)
    prefix.with_suffix(".json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    prefix.with_suffix(".jsonl").write_text(
        "\n".join(
            json.dumps(result, ensure_ascii=False)
            for result in judged_results
        )
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
