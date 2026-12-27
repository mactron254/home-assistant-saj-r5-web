"""Tests for the documentation: what it says has to be true."""

import json
from pathlib import Path
import re
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.saj_local_web.const import DOMAIN
from custom_components.saj_local_web.faults import FAULT_NAMES
from homeassistant.components.automation import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.components.persistent_notification import (
    DOMAIN as NOTIFICATION_DOMAIN,
)
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.yaml import parse_yaml

from .common import (
    LOG,
    SUN_JUST_LOW,
    MockInverter,
    fault_log,
    poll,
    poll_at,
    setup_entry,
)

ROOT = Path(__file__).parent.parent
INTEGRATION = ROOT / "custom_components" / DOMAIN

READMES = {"en": "README.md", "es": "README.es.md"}
CHANGELOGS = {"en": "CHANGELOG.md", "es": "CHANGELOG.es.md"}

each_language = pytest.mark.parametrize("language", READMES)


def read(name: str) -> str:
    """Return the text of a file of the project."""
    return (ROOT / name).read_text(encoding="utf-8")


def texts(language: str) -> dict[str, Any]:
    """Return what the integration says in a language."""
    path = INTEGRATION / "translations" / f"{language}.json"
    result: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return result


def examples(language: str) -> list[dict[str, Any]]:
    """Return the automations of the README."""
    found = [
        parse_yaml(block)
        for block in re.findall(
            r"```yaml\n(.*?)```", read(READMES[language]), re.DOTALL
        )
    ]
    assert all(isinstance(example, dict) for example in found)
    return found  # type: ignore[return-value]


@each_language
def test_entities(language: str) -> None:
    """Every entity is there with its name, and the values that automations use."""
    readme = read(READMES[language])
    entities = texts(language)["entity"]

    for entity in (*entities["sensor"].values(), *entities["event"].values()):
        name = re.sub(r"\{\w+\}", "1", entity["name"])
        assert f"**{name}**" in readme

    fault = entities["event"]["fault"]["state_attributes"]
    for values in (
        entities["sensor"]["running_state"]["state"],
        fault["event_type"]["state"],
    ):
        for value, text in values.items():
            assert f"| `{value}` | {text} |" in readme
    for attribute in fault.keys() - {"event_type"}:
        assert f"`{attribute}`" in readme


@each_language
def test_form(language: str) -> None:
    """The fields and the errors have the words that the user sees."""
    readme = read(READMES[language])
    config = texts(language)["config"]

    for step in config["step"].values():
        for label in step["data"].values():
            assert f"| **{label}** |" in readme
    for error in ("cannot_connect", "invalid_response"):
        # Only the first sentence.
        assert f'<summary>"{config["error"][error].split(".")[0]}"' in readme
    issue = texts(language)["issues"]["wrong_inverter"]["title"]
    assert f'"{issue.removesuffix(" {name}")}…"' in readme


@each_language
async def test_examples(
    hass: HomeAssistant,
    noon: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_inverter: MockInverter,
    language: str,
) -> None:
    """The automations can be copied as they are, and do what they say."""
    hass.config.language = language
    mock_inverter.pages[LOG] = "n"
    await setup_entry(hass, mock_config_entry)
    automations = examples(language)
    assert len(automations) == 4

    # They name entities that a new user has.
    registry = er.async_get(hass)
    named = set(re.findall(r"\w+\.saj_r5_\w+", json.dumps(automations)))
    assert len(named) == 4
    assert all(registry.async_get(entity_id) for entity_id in named)

    assert await async_setup_component(
        hass, AUTOMATION_DOMAIN, {AUTOMATION_DOMAIN: automations}
    )
    await hass.async_block_till_done()
    states = hass.states.async_all(AUTOMATION_DOMAIN)
    assert [state.state for state in states] == [STATE_ON] * len(automations)

    switched: list[str] = []
    for action in ("turn_on", "turn_off"):
        hass.services.async_register(
            "switch", action, lambda call: switched.append(call.service)
        )
    notices: list[str] = []
    hass.services.async_register(
        NOTIFICATION_DOMAIN,
        "create",
        lambda call: notices.append(call.data["message"]),
    )

    # A fault, and plenty of sun for ten minutes.
    await poll(hass, noon)
    mock_inverter.pages[LOG] = fault_log("2026-06-15 12:05:00")
    mock_inverter.set_status(grid_connected_power=2500)
    await poll(hass, noon, 22)
    faults = ", ".join(FAULT_NAMES[code] for code in (24, 25, 26))
    assert notices == [f"12:05: {faults}"]
    assert switched == ["turn_on"]
    notices.clear()

    # A whole hour without an answer.
    mock_inverter.awake = False
    await poll(hass, noon, 125)
    assert len(notices) == 1
    notices.clear()

    # The night, which turns off the water heater and sums up the day. The sun sets
    # one hour after being low.
    mock_inverter.awake = True
    await poll_at(hass, noon, SUN_JUST_LOW)
    mock_inverter.awake = False
    await poll(hass, noon, 70, seconds=120)
    assert switched == ["turn_on", "turn_off"]
    assert [notice.partition(": ")[2] for notice in notices] == ["0.5 kWh"]

    # Or one of them would see that Home Assistant stops as the inverter not answering.
    await hass.services.async_call(
        AUTOMATION_DOMAIN, "turn_off", {"entity_id": "all"}, blocking=True
    )


@pytest.mark.parametrize("name", [*READMES.values(), *CHANGELOGS.values()])
def test_links(name: str) -> None:
    """The links to other files and to other sections lead somewhere."""
    links = re.findall(r"\]\((?!https?://)([^)]+)\)", read(name))
    assert links

    for link in links:
        path, _, section = link.partition("#")
        target = path or name
        assert (ROOT / target).exists(), link
        if section:
            titles = re.findall(r"^#+ (.+)$", read(target), re.MULTILINE)
            # As GitHub names them.
            assert section in {
                re.sub(r"[^\w\s-]", "", title.lower()).replace(" ", "-")
                for title in titles
            }, link


def test_versions() -> None:
    """The version and the Home Assistant that it needs are the same everywhere."""
    manifest = json.loads((INTEGRATION / "manifest.json").read_text())
    needed = json.loads(read("hacs.json"))["homeassistant"]

    assert f"pytest-homeassistant[bluetooth]=={needed}\n" in read(
        "requirements-dev.txt"
    )
    dates = set()
    for language, readme in READMES.items():
        assert f"Home Assistant {needed} " in read(readme)
        changelog = read(CHANGELOGS[language])
        assert f"Home Assistant {needed} " in changelog
        newest = re.search(r"^## (\S+) - (\d{4}-\d{2}-\d{2})$", changelog, re.MULTILINE)
        assert newest
        assert newest[1] == manifest["version"]
        dates.add(newest[2])
    assert len(dates) == 1


def test_quality_scale() -> None:
    """Nothing is left to do, and what does not apply says why."""
    rules = parse_yaml((INTEGRATION / "quality_scale.yaml").read_text())
    assert isinstance(rules, dict)

    for name, rule in rules["rules"].items():
        if isinstance(rule, dict):
            assert rule["status"] in {"done", "exempt"}, name
            assert rule["comment"], name
        else:
            assert rule == "done", name
