"""Render SQLAlchemy 2.x declarative models for an application's databases (MAP-06, 4.6, 4.7).

Each database gets its own declarative base, so `Base.metadata.create_all` for one
database never creates another database's tables. Table and column names are the
model names exactly; SQLAlchemy quotes them where PostgreSQL needs it, preserving case.

Example:
    source = models_module(system, system.databases_of(application))
"""

from microservice_generator.emit.source import module
from microservice_generator.emit.types import PYTHON_TYPES
from microservice_generator.ir import DatabaseContainer, Entity, ForeignKey, Multiplicity, Primitive, System
from microservice_generator.naming import base_class_name

SQL_TYPES = {
    Primitive.STRING: 'sqlalchemy.Text',
    Primitive.INTEGER: 'sqlalchemy.BigInteger',
    Primitive.BOOLEAN: 'sqlalchemy.Boolean',
    Primitive.REAL: 'sqlalchemy.Double',
}


def models_module(system: System, databases: tuple[DatabaseContainer, ...]) -> str:
    lines = ['import sqlalchemy', 'from sqlalchemy import orm'] if databases else []
    for database in databases:
        lines += ['', '', f'class {base_class_name(database)}(orm.DeclarativeBase):']
        lines.append(f'    """Tables of the {database.name} database."""')
    for database in databases:
        for entity in system.entities:
            if entity.container_id == database.id:
                lines += ['', ''] + _entity_class(system, entity, base_class_name(database))
    return module('SQLAlchemy models for the databases this service uses.', lines)


def _annotation(python: str, multiplicity: Multiplicity) -> str:
    optional = ' | None' if multiplicity is Multiplicity.OPTIONAL else ''
    return f'orm.Mapped[{python}{optional}]'


def _nullable(multiplicity: Multiplicity) -> str:
    return f'nullable={multiplicity is Multiplicity.OPTIONAL}'


def _entity_class(system: System, entity: Entity, base: str) -> list[str]:
    lines = [f'class {entity.name}({base}):', f'    __tablename__ = {entity.name!r}', '']
    for attribute in entity.attributes:
        arguments = [SQL_TYPES[attribute.type]]
        if attribute.is_primary_key:
            # isID does not imply database-generated values (mappings.md Section 6).
            arguments += ['primary_key=True', 'autoincrement=False']
        arguments.append(_nullable(attribute.multiplicity))
        annotation = _annotation(PYTHON_TYPES[attribute.type], attribute.multiplicity)
        lines.append(f'    {attribute.name}: {annotation} = orm.mapped_column({", ".join(arguments)})')
    for key in system.foreign_keys(entity):
        lines.append(_foreign_key_column(system, key))
    for key in system.foreign_keys(entity):
        lines.append(_reference(entity, key, system.entity(key.association.target_id)))
    for owner, association in system.inverse_associations(entity):
        key = next(key for key in system.foreign_keys(owner) if key.association == association)
        lines.append(
            f'    {association.inverse_role}: orm.Mapped[list[{owner.name!r}]] = orm.relationship('
            f'back_populates={association.role!r}, foreign_keys={f"{owner.name}.{key.name}"!r})'
        )
    return lines


def _foreign_key_column(system: System, key: ForeignKey) -> str:
    target = system.entity(key.association.target_id)
    reference = f'{target.name}.{target.primary_key.name}'
    arguments = [
        SQL_TYPES[key.type],
        f"sqlalchemy.ForeignKey({reference!r}, ondelete='RESTRICT')",
        _nullable(key.multiplicity),
    ]
    annotation = _annotation(PYTHON_TYPES[key.type], key.multiplicity)
    return f'    {key.name}: {annotation} = orm.mapped_column({", ".join(arguments)})'


def _reference(entity: Entity, key: ForeignKey, target: Entity) -> str:
    association = key.association
    optional = ' | None' if key.multiplicity is Multiplicity.OPTIONAL else ''
    arguments = [f'back_populates={association.inverse_role!r}', f'foreign_keys=[{key.name}]']
    if target.id == entity.id:
        # A self-reference needs the referenced side named explicitly.
        arguments.append(f'remote_side=[{entity.primary_key.name}]')
    annotation = f'orm.Mapped[{f"{target.name}{optional}"!r}]'
    return f'    {association.role}: {annotation} = orm.relationship({", ".join(arguments)})'
