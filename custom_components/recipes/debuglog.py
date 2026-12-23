"""debug.json, kept small. Pure Python (tested in dev/test_parser.py).

A reading's material is written once, as its pieces (`input_text`, `caption`, `transcript`,
`web_text`, `page_text`). `material` (the blocks the AI read) and the prompts that contain it
are rebuilt when the file is read (`unpack`), so the pipeline and the developer view see the
whole record. The developer view gets long texts cut (`cut`) and loads one in full when it is
opened (`pick`).
"""

from __future__ import annotations

from typing import Any

RECIPE_TEXT = "RECIPE TEXT:\n"
CAPTION = "SOCIAL MEDIA CAPTION:\n"
TRANSCRIPT = "SPEECH TRANSCRIPT OF THE VIDEO:\n"
# Where the material sat in a stored prompt ("prompt_template" + "prompt_holds").
MARK = "⟦material⟧"
CUT_AT = 3000  # characters of a text the developer view gets before it opens the block


def material(data: dict[str, Any]) -> list[str]:
    """The blocks the AI reads, from the pieces of a reading, in this order.

    The pipeline builds its material with this too, so it can always be rebuilt from the file.
    """
    blocks = []
    if data.get("input_text"):
        blocks.append(RECIPE_TEXT + data["input_text"])
    if data.get("caption"):
        blocks.append(CAPTION + data["caption"])
    if data.get("transcript"):
        blocks.append(TRANSCRIPT + data["transcript"])
    if data.get("web_text") is not None:
        blocks.append(data["web_text"])
    if data.get("page_text"):
        blocks.append(data["page_text"])
    return blocks


def _texts(data: dict[str, Any], ai: dict[str, Any]) -> dict[str, str]:
    """The big texts a prompt can contain: the material, or the prepared material in files from the removed lean mode."""
    return {
        "material": "\n\n".join(data.get("material") or []),
        "prepared": "\n\n".join(ai.get("prepared") or []),
    }


def pack(data: dict[str, Any]) -> dict[str, Any]:
    """The record as it is written: nothing twice. The input is not changed."""
    out = dict(data)
    if isinstance(out.get("material"), list) and out["material"] == material(out):
        blocks = out.pop("material")
    else:
        blocks = None  # odd record: keep its material as it is
    ai = out.get("ai")
    if isinstance(ai, dict):
        ai = out["ai"] = dict(ai)
        if out.get("prepared") == ai.get("prepared"):
            out.pop("prepared", None)
        prompt = ai.get("prompt")
        if isinstance(prompt, str) and MARK not in prompt:
            for holds, text in _texts({"material": blocks or data.get("material")}, ai).items():
                if text and text in prompt:
                    del ai["prompt"]
                    ai["prompt_template"], ai["prompt_holds"] = prompt.replace(text, MARK, 1), holds
                    break
        retry = ai.get("retry")
        if isinstance(retry, dict) and isinstance(prompt, str) and str(retry.get("prompt") or "").startswith(prompt):
            # the second reading's prompt is the first one plus a note about what differed
            retry = ai["retry"] = dict(retry)
            retry["prompt_after"] = retry.pop("prompt")[len(prompt):]
    return out


def unpack(data: dict[str, Any]) -> dict[str, Any]:
    """The record as it was before `pack` (also fine for files written before packing)."""
    out = dict(data)
    if "material" not in out:
        out["material"] = material(out)
    ai = out.get("ai")
    if isinstance(ai, dict):
        ai = out["ai"] = dict(ai)
        if "prompt_template" in ai:
            text = _texts(out, ai).get(ai.pop("prompt_holds", "material"), "")
            ai["prompt"] = ai.pop("prompt_template").replace(MARK, text, 1)
        retry = ai.get("retry")
        if isinstance(retry, dict) and "prompt_after" in retry and isinstance(ai.get("prompt"), str):
            retry = ai["retry"] = dict(retry)
            retry["prompt"] = ai["prompt"] + retry.pop("prompt_after")
    return out


def cut(data: Any, limit: int = CUT_AT) -> tuple[Any, dict[str, int]]:
    """Every text longer than ``limit`` cut to it, and {path: full length} of what was cut.

    A path is the keys and list positions joined by dots ("ai.prompt", "material.1").
    """
    lengths: dict[str, int] = {}

    def walk(value: Any, path: str) -> Any:
        if isinstance(value, str):
            if len(value) <= limit:
                return value
            lengths[path] = len(value)
            return value[:limit]
        if isinstance(value, dict):
            return {k: walk(v, f"{path}.{k}" if path else str(k)) for k, v in value.items()}
        if isinstance(value, list):
            return [walk(v, f"{path}.{i}") for i, v in enumerate(value)]
        return value

    return walk(data, ""), lengths


def pick(data: Any, path: str) -> Any:
    """The value at a `cut` path (a text, or a list of texts such as "ai.prepared"); None if absent."""
    value = data
    for key in path.split("."):
        if isinstance(value, dict):
            value = value.get(key)
        elif isinstance(value, list) and key.isdigit() and int(key) < len(value):
            value = value[int(key)]
        else:
            return None
    return value
