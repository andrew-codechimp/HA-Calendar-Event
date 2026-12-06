"""Config flow for calendar_event integration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import probatio

from homeassistant.const import CONF_NAME
from homeassistant.helpers import selector
from homeassistant.helpers.schema_config_entry_flow import (
    SchemaConfigFlowHandler,
    SchemaFlowFormStep,
)

from .const import (
    CONF_CALENDAR_ENTITY_ID,
    CONF_COMPARISON_METHOD,
    CONF_MATCH,
    CONF_MATCH_ATTRIBUTE,
    DOMAIN,
)

_COMPARISON_METHODS = ["contains", "starts_with", "ends_with", "exactly"]
_MATCH_ATTRIBUTES = ["any", "summary", "description", "location"]

OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_CALENDAR_ENTITY_ID): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="calendar")
        ),
        probatio.Required(CONF_MATCH): selector.TextSelector(),
        probatio.Required(
            CONF_MATCH_ATTRIBUTE, default="summary"
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=_MATCH_ATTRIBUTES,
                mode=selector.SelectSelectorMode.DROPDOWN,
                translation_key=CONF_MATCH_ATTRIBUTE,
            ),
        ),
        probatio.Required(
            CONF_COMPARISON_METHOD, default="contains"
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=_COMPARISON_METHODS,
                mode=selector.SelectSelectorMode.DROPDOWN,
                translation_key=CONF_COMPARISON_METHOD,
            ),
        ),
    }
)

CONFIG_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_NAME): selector.TextSelector(
            selector.TextSelectorConfig(
                type=selector.TextSelectorType.TEXT, autocomplete="off"
            ),
        )
    }
).extend(OPTIONS_SCHEMA.schema)

CONFIG_FLOW = {
    "user": SchemaFlowFormStep(CONFIG_SCHEMA),
}

OPTIONS_FLOW = {
    "init": SchemaFlowFormStep(OPTIONS_SCHEMA),
}


class ConfigFlowHandler(SchemaConfigFlowHandler, domain=DOMAIN):
    """Handle a config or options flow for calendar_event."""

    config_flow = CONFIG_FLOW
    options_flow = OPTIONS_FLOW
    options_flow_reloads = True

    VERSION = 2

    def async_config_entry_title(self, options: Mapping[str, Any]) -> str:
        """Return config entry title."""
        return cast(str, options[CONF_NAME])
