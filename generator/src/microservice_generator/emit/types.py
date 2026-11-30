"""Python type expressions for IR types (mappings.md 4.6).

Example:
    assert python_type(Primitive.INTEGER, Multiplicity.OPTIONAL, schemas) == 'int | None'
"""

from collections.abc import Mapping

from microservice_generator.ir import EntityRef, Multiplicity, Primitive, TypeRef

PYTHON_TYPES = {
    Primitive.STRING: 'str',
    Primitive.INTEGER: 'int',
    Primitive.BOOLEAN: 'bool',
    Primitive.REAL: 'float',
}


def python_type(type_ref: TypeRef, multiplicity: Multiplicity, schema_names: Mapping[str, str]) -> str:
    """The annotation for a value of `type_ref` at `multiplicity`.

    `schema_names` maps entity ids to the expression naming their Pydantic schema,
    for example `{'order': 'schemas.OrderSchema'}`.
    """
    element = schema_names[type_ref.entity_id] if isinstance(type_ref, EntityRef) else PYTHON_TYPES[type_ref]
    match multiplicity:
        case Multiplicity.ONE:
            return element
        case Multiplicity.OPTIONAL:
            return f'{element} | None'
        case Multiplicity.MANY:
            return f'list[{element}]'
