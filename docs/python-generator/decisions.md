# Python generator decisions

## Decided

| # | Decision | Why |
|---|---|---|
| 1 | The generator reads `documentation/generalized-system-schema.yaml` (IR version `"1.0"`) as its input format. | It is the team's IR for #8; the generator does not define its own. |
| 2 | The generator is a uv project in `generator/`, Python 3.13, with PyYAML as its only runtime dependency. Code is emitted with stdlib string building, not a template engine. | One runtime dependency keeps the supply chain small; the output is simple enough not to need Jinja. |
| 3 | YAML is parsed with a `SafeLoader` subclass that also rejects aliases and duplicate keys, and input is capped at 1 MiB. | Aliases allow exponential expansion; PyYAML silently keeps the last duplicate key. |
| 4 | Unknown keys anywhere in the IR are errors. | A typo such as `prefx` would otherwise silently drop part of the model. |
| 5 | Multiplicities must be quoted strings (`"1"`, `"0..1"`, `"0..*"`). | YAML reads unquoted `1` as an integer; accepting both would make the schema ambiguous. |
| 6 | The rules the generator depends on are rechecked on the IR, citing their CON-xx id: ownership, dependency directions, calls (CON-22, CON-23), path parameters, route uniqueness, router scopes, keys and foreign-key collisions. Docker-only rules (volumes, CON-15 contents) are not rechecked. | The IR is a separate file that can be edited or produced by a faulty transformation; generated code must not be built on a broken model. |
| 7 | Names are stricter than EVL: ASCII Python identifiers, no dunder names; URL segments use only letters, digits and `. _ ~ -`. | Every accepted string ends up in generated source or file paths. |
| 8 | One package per application container, named from the container name with `-` → `_`, lower-cased. Names that cannot become a package, or two containers mapping to one package, are errors. | Container names are free text in the model (CON-30 only requires non-empty), so they must not reach the filesystem unchecked. |
| 9 | Database containers get no package. Their entities are generated inside each application that depends on them. | The database is a PostgreSQL container, not Python code. |
| 10 | Output goes to a directory that must not exist or must be empty. Files are staged in a sibling temporary directory and moved in with one `rename`. | Failure leaves nothing behind, and existing content is never overwritten. |
| 11 | The output directory is created with mode `0700` (from `mkdtemp`). | Least privilege; widen with `chmod` if the output is shared. |
| 12 | The app is created with `redirect_slashes=False`, so `/orders` + `/` is served at `/orders/` only. | The served URL matches the modelled prefix plus path exactly (CON-39). |
| 13 | Within a router, routes are registered with fixed segments before placeholders at the first differing segment; otherwise model order is kept. | Starlette matches in registration order, so `/{order_id}` would otherwise capture `/latest`. |
| 14 | Path placeholders are path parameters, other primitive inputs are query parameters, and entity inputs are the JSON body. Optional inputs default to `None`. | Primitive inputs fit in a URL; entities do not. |
| 15 | Each entity gets one Pydantic schema, `<Entity>Schema`, used for both request and response bodies. It holds scalar columns and foreign-key columns, never nested related objects. | Primary keys are application-supplied (pending Section 6), so input and output shapes are the same. One schema avoids two copies that could drift. |
| 16 | A route without a return answers 204. Until #14 wires handlers to services, every handler raises a 501 naming its model operation. | A stub must not pretend to succeed. |
| 17 | Handlers are keyword-only functions named in snake_case, e.g. `getOrder` → `get_order`. Names that collide after conversion, become keywords, or shadow the module's own globals (`fastapi`, `schemas`, `router`, `not_implemented`) are errors. Columns that would shadow `pydantic.BaseModel` attributes are errors too. | Keyword-only parameters keep the model's order when optional inputs precede required ones; collisions must fail rather than silently merge two routes. |
| 18 | Each database the application depends on gets its own declarative base (`OrdersDbBase`) in `db/models.py`, holding that database's entities. | `metadata.create_all` for one database must never create another database's tables. |
| 19 | Primary keys have `autoincrement=False`: no sequence, identity or serial. | `isID` does not imply database-generated values (mappings.md Section 6); the application supplies keys until that policy is decided. |
| 20 | Table and column names are the model names exactly. SQLAlchemy quotes them where PostgreSQL needs it (e.g. `"Order"`), so case is preserved. Names over 63 bytes are errors. | PostgreSQL silently truncates longer identifiers, which could merge two names; this matches the CON-45 comparison. |
| 21 | Each database's URL comes only from the environment variable `<DATABASE>_URL`, e.g. `ORDERS_DB_URL` for `orders-db`. A missing variable raises an error naming the variable, never the URL, with no default database. | One variable per database supports applications with several databases, and credentials never appear in generated code. |
| 22 | The app's lifespan creates the engines at startup and disposes them at shutdown, storing them on `app.state`. Tables are not created at startup. | Missing configuration stops the service before it serves requests. Schema creation belongs to deployment, not to every process start. |
| 23 | Every foreign key relationship names its column (`foreign_keys=`), and self-references set `remote_side`. Column, foreign-key and relationship names on one entity must be distinct and must not shadow `orm.DeclarativeBase` attributes. | Several associations to the same entity, or to itself, would otherwise be ambiguous to SQLAlchemy. |

## Open

1. **Regeneration over hand-written code (#14).** Decision 10 refuses a non-empty output
   directory, which conflicts with regenerating a project that already holds user
   implementations. Settle the generated/user file split first.
2. **Parameter defaults (CON-53).** The IR schema has no field for input defaults, so
   optional inputs cannot carry a modelled default yet.
