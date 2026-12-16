from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from core.errors import UserAbort, ValidationError
from core.fields import Field
from ui.components.prompt import Prompt

_TRUE = {"1", "true", "yes", "y", "on"}
_FALSE = {"0", "false", "no", "n", "off"}


class Form:
    def __init__(self, prompt: Prompt, non_interactive: bool) -> None:
        self.prompt = prompt
        self.non_interactive = non_interactive
        self._askers: dict[str, Callable[[Field], Any]] = {
            "text": lambda field: self.prompt.text(field.prompt, default=field.default),
            "int": lambda field: self.prompt.integer(
                field.prompt, default=field.default
            ),
            "secret": lambda field: self.prompt.secret(field.prompt),
            "bool": lambda field: self.prompt.confirm(
                field.prompt, default=bool(field.default)
            ),
            "choice": lambda field: self.prompt.select(
                field.prompt, field.choices, default=field.default
            ),
            "path": lambda field: self.prompt.path(field.prompt, default=field.default),
            "list": lambda field: self.prompt.text(
                field.prompt, default=", ".join(field.default or [])
            ),
        }

    def ask(self, field: Field, value: Any | None = None) -> Any:
        if value is not None:
            return self._coerce_and_validate(field, value)
        if self.non_interactive:
            if field.default is not None:
                return self._coerce_and_validate(field, field.default)
            raise ValidationError(
                f"Missing {field.flag}",
                hint=f"Required in non-interactive mode: {field.prompt}",
            )
        return self._ask_until_valid(field)

    def collect(
        self, fields: Sequence[Field], values: dict[str, Any]
    ) -> dict[str, Any]:
        answers: dict[str, Any] = {}
        for field in fields:
            value = values.get(field.name)
            if field.when is None or field.when(answers):
                answers[field.name] = self.ask(field, value)
            elif value is not None:
                raise ValidationError(
                    field.skipped_message or f"{field.flag} does not apply here.",
                    hint=field.help,
                )
        return answers

    def text(
        self, prompt: str, *, value=None, default=None, validator=None, name="value"
    ) -> str:
        field = Field(name, prompt, "text", default=default, validator=validator)
        return self.ask(field, value)

    def integer(
        self, prompt: str, *, value=None, default=None, validator=None, name="value"
    ) -> int:
        field = Field(name, prompt, "int", default=default, validator=validator)
        return self.ask(field, value)

    def secret(self, prompt: str, *, value=None, validator=None, name="value") -> str:
        return self.ask(Field(name, prompt, "secret", validator=validator), value)

    def confirm(
        self, prompt: str, *, value=None, default: bool = False, name="value"
    ) -> bool:
        return self.ask(Field(name, prompt, "bool", default=default), value)

    def choice(
        self,
        prompt: str,
        choices: Sequence[str],
        *,
        value=None,
        default=None,
        name="value",
    ) -> str:
        field = Field(name, prompt, "choice", default=default, choices=tuple(choices))
        return self.ask(field, value)

    def _ask_until_valid(self, field: Field) -> Any:
        if field.help:
            self.prompt.console.print(f"[info]ℹ {field.help}[/info]")
        while True:
            answer = self._askers[field.kind](field)
            if answer is None:
                raise UserAbort()
            try:
                return self._coerce_and_validate(field, answer)
            except ValidationError as error:
                self.prompt.console.print(f"[danger]✖ {error.message}[/danger]")

    def _coerce_and_validate(self, field: Field, value: Any) -> Any:
        value = self._coerce(field, value)
        if field.kind == "choice" and value not in field.choices:
            raise ValidationError(
                f"Invalid value for {field.flag}: {value!r}",
                hint="Choices: " + ", ".join(field.choices),
            )
        if field.validator is not None:
            value = field.validator(value)
        return value

    @staticmethod
    def _coerce(field: Field, value: Any) -> Any:
        if field.kind == "int" and not isinstance(value, int):
            try:
                return int(str(value).strip())
            except ValueError as error:
                raise ValidationError(
                    f"{field.flag} must be a whole number, got {value!r}"
                ) from error
        if field.kind == "bool" and not isinstance(value, bool):
            normalized = str(value).strip().lower()
            if normalized in _TRUE:
                return True
            if normalized in _FALSE:
                return False
            raise ValidationError(f"{field.flag} must be true or false, got {value!r}")
        if field.kind in ("text", "secret", "path", "choice"):
            return str(value)
        if field.kind == "list":
            items = value.split(",") if isinstance(value, str) else value
            return [str(item).strip() for item in items if str(item).strip()]
        return value
