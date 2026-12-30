"""Phrasing of the edits as user requests: by a template and by an LLM (few-shot).

The pure add/remove edits are phrased with the prompt they had before mixed edits existed,
the mixed ones with a prompt that also explains and shows a mixed change, so the add/remove
queries of every KG are phrased alike, whenever they were made.
"""

import json
import time

from agent.llm import ThinkTagSplitter
from bench.diff.edits import Edit

# --- template ---


def mention(identifier: str, known: set[str]) -> str:
    """A node in the request: "the" if it is in the graph at this step, else "a new"."""
    return f"the {identifier}" if identifier in known else f"a new {identifier}"


def templated_text(edit: Edit) -> str:
    """Counterpart of erl_to_templated_query (llm_query_gen.py) for an edit, step by step."""
    known = {e.identifier for e in edit.start.entities}
    parts = []
    for step in edit.steps:
        rel = step.relation
        fact = f"{mention(rel.entity, known)} has a {rel.relation} with {mention(rel.target, known)}"
        if step.op == "remove":
            parts.append(f"remove the {step.node}, where {fact}")
        elif edit.op == "mixed":
            parts.append(f"extend the query so that {fact}")
        else:
            parts.append(fact)
        known.add(step.node)
    text = ", and ".join(parts)
    return f"extend the query so that {text}" if edit.op == "add" else text


# --- LLM ---


def fact(entity: str, relation: str, target: str) -> dict:
    return {"entity": entity, "relation": relation, "target": target}


def relation_fact(relation) -> dict:
    return fact(relation.entity, relation.relation, relation.target)


def change_prompt(entities: list[str], relations: list[dict], change: dict) -> str:
    """The JSON the generator gets: the current query (identifiers and facts) and the change."""
    query = {"entities": entities, "relations": relations}
    return json.dumps({"current_query": query, "change": change}, ensure_ascii=False)


def edit_change(edit: Edit) -> dict:
    """The change of an edit: the nodes and links of a pure edit, the steps of a mixed one."""
    if edit.op == "mixed":
        steps = [
            {"operation": step.op, "entity": step.node, "relation": relation_fact(step.relation)}
            for step in edit.steps
        ]
        return {"operation": "mixed", "steps": steps}
    return {
        "operation": edit.op,
        "entities": [step.node for step in edit.steps],
        "relations": [relation_fact(step.relation) for step in edit.steps],
    }


def edit_prompt(edit: Edit) -> str:
    """The edit as JSON for the generator model."""
    entities = [e.identifier for e in edit.start.entities]
    relations = [relation_fact(r) for r in edit.start.relations]
    return change_prompt(entities, relations, edit_change(edit))


def assistant_message(text: str) -> dict:
    """An earlier answer as Responses API output item (llama.cpp rejects the short form)."""
    content = [{"type": "output_text", "text": text, "annotations": []}]
    return {"type": "message", "role": "assistant", "status": "completed", "content": content}


SYSTEM_RULES = [
    "- Mention every added or removed entity and how it is related to the rest of the query.",
    "- If several entities have the same type, make clear which one is meant by its relations.",
    "- Keep the direction of the relations. Do not describe unchanged parts beyond what is needed"
    " to identify the entities.",
]
MIXED_RULE = (
    "- A mixed change lists steps, each adding or removing one entity with its relation. Ask for"
    " all of them in one message, in the given order."
)
FORMAT_RULE = "- No JSON, identifiers with numbers, explanations or quotes; answer with the message only."
SYSTEM_INTRO = (
    "You write the messages of a user who edits a query over a knowledge graph in a chat."
    " You get the current query and the change the user wants. Write the one message that asks"
    " for exactly this change, in natural language."
)

# the few-shot examples: a person employed by a company, living in a place
EMPLOYS = fact("company", "employs", "person")
RESIDENCE = fact("person", "residence", "place")
ADD_EXAMPLE = (
    change_prompt(
        ["person", "company"],
        [EMPLOYS],
        {"operation": "add", "entities": ["place"], "relations": [RESIDENCE]},
    ),
    "also include the place where the employed person resides",
)
REMOVE_EXAMPLE = (
    change_prompt(
        ["person", "company", "place"],
        [EMPLOYS, RESIDENCE],
        {"operation": "remove", "entities": ["company"], "relations": [EMPLOYS]},
    ),
    "I don't need the company employing the person anymore, drop it",
)
MIXED_EXAMPLE = (
    change_prompt(
        ["person", "company", "place"],
        [EMPLOYS, RESIDENCE],
        {
            "operation": "mixed",
            "steps": [
                {"operation": "remove", "entity": "place", "relation": RESIDENCE},
                {
                    "operation": "add",
                    "entity": "university",
                    "relation": fact("person", "alma mater", "university"),
                },
            ],
        },
    ),
    "leave out where the person lives, and add the university the employed person studied at",
)


def few_shot(rules: list[str], examples: list[tuple[str, str]]) -> list[dict]:
    system = "\n".join([SYSTEM_INTRO, *rules, FORMAT_RULE])
    messages = [{"role": "system", "content": system}]
    for prompt, answer in examples:
        messages += [{"role": "user", "content": prompt}, assistant_message(answer)]
    return messages


# the prompt of the add/remove queries (as before mixed edits existed)
PURE_MESSAGES = few_shot(SYSTEM_RULES, [ADD_EXAMPLE, REMOVE_EXAMPLE])
MIXED_MESSAGES = few_shot([*SYSTEM_RULES, MIXED_RULE], [ADD_EXAMPLE, REMOVE_EXAMPLE, MIXED_EXAMPLE])


def generator_messages(edit: Edit) -> list[dict]:
    """The generator's input for an edit: the few-shot prompt of its kind, then the edit."""
    messages = MIXED_MESSAGES if edit.op == "mixed" else PURE_MESSAGES
    return [*messages, {"role": "user", "content": edit_prompt(edit)}]


def clean_answer(text: str) -> str:
    """The message without the model's thinking and surrounding quotes."""
    return ThinkTagSplitter.split(text)[1].strip().strip('"').strip()


def phrase(client, model: str, edit: Edit, temperature: float, tries: int = 3) -> str:
    """The LLM's request for ``edit``; raises if it returns no text ``tries`` times."""
    messages = generator_messages(edit)
    for attempt in range(tries):
        response = client.responses.create(model=model, input=messages, temperature=temperature)
        text = clean_answer(response.output_text)
        if text:
            return text
        time.sleep(attempt)
    raise RuntimeError(f"The generator returned no text {tries} times")
