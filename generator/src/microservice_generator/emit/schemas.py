"""Render the Pydantic schemas used as API request and response bodies.

Each entity gets one schema with its scalar columns and foreign-key columns.
Relationships are represented by foreign-key values, never by nested objects.

Example:
    source = schemas_module(system, system.entities)
"""

from microservice_generator.emit.source import module
from microservice_generator.emit.types import python_type
from microservice_generator.ir import Entity, Multiplicity, System
from microservice_generator.naming import schema_name


def schemas_module(system: System, entities: tuple[Entity, ...]) -> str:
    lines = ['import pydantic'] if entities else []
    for entity in entities:
        lines += ['', '', f'class {schema_name(entity)}(pydantic.BaseModel):']
        lines += ['    model_config = pydantic.ConfigDict(from_attributes=True)', '']
        for attribute in entity.attributes:
            lines.append(_field(attribute.name, attribute.type, attribute.multiplicity))
        for key in system.foreign_keys(entity):
            lines.append(_field(key.name, key.type, key.multiplicity))
    return module('API schemas for the entities this service uses.', lines)


def _field(name: str, type_, multiplicity: Multiplicity) -> str:
    default = ' = None' if multiplicity is Multiplicity.OPTIONAL else ''
    return f'    {name}: {python_type(type_, multiplicity, {})}{default}'
