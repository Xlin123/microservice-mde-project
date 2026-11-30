# Acceptance criteria for the Python generator tickets:
#   #12 [Python] Create the Python generator entry point and project structure
#   #15 [Python] Generate SQLAlchemy entities and database setup
#   #13 [Python] Generate FastAPI applications and REST routers
#   #14 [Python] Generate typed API schemas and service interface stubs
#
# Rules are in build order: #12 -> #15 -> #13 -> #14. #14 depends on #15 for entity
# fields and on #13 for the routes it wires to stubs.
#
# Model semantics come from documentation/mappings.md (MAP-xx, REL-xx, SQL-xx,
# CON-xx). The IR format is documentation/generalized-system-schema.yaml; steps
# name IR concepts rather than its keys. Decisions are in decisions.md.
#
# Tags:
#   @needs-decision  depends on an open item in mappings.md Section 6 or a
#                    generator policy not yet recorded; the scenario states the
#                    proposed default.
#   @security        input is treated as hostile.

Feature: Generate FastAPI and SQLAlchemy microservices from the YAML IR
  As a developer modelling microservices in Papyrus
  I want one command to turn the validated YAML IR into runnable Python services
  So that only the business logic is left to write by hand

  The generator trusts nothing in the IR. EVL validates the UML model, but the IR
  is a file on disk and is revalidated before anything is written.

  Background:
    Given an IR describing the system "shop" with:
      | container      | kind        | depends on |
      | order-service  | application | orders-db  |
      | orders-db      | database    |            |
    And "orders-db" owns the entities "Customer" and "Order"
    And "order-service" owns the router "OrdersRouter" with prefix "/orders"
    And "order-service" owns the service "OrderService" and the repository "OrderRepository"

  @issue-12
  Rule: One command reads the IR and lays out one project per application service

    Scenario: Generate the project structure
      When I run the generator with the IR file and the output directory "out"
      Then the command exits with status 0
      And "out" contains exactly one service directory, "order_service"
      And "out/order_service" contains the packages "app", "routers", "schemas", "services", "repositories" and "db"

    @needs-decision
    Scenario: Directory and package names are derived from container names
      # Proposed: kebab-case container names become snake_case Python package names.
      Given the application container is named "order-service"
      When I run the generator
      Then its service directory is named "order_service"

    Scenario: Database containers do not get their own Python project
      When I run the generator
      Then no service directory is generated for "orders-db"
      And the entities of "orders-db" are generated inside "order_service" because it depends on "orders-db"

    Scenario: Output is deterministic
      When I run the generator twice into two empty directories
      Then both output trees are byte-for-byte identical

    Scenario: Missing input file
      When I run the generator with an IR path that does not exist
      Then the command exits with a non-zero status
      And the error names the missing path
      And nothing is written to the output directory

    @security
    Scenario Outline: Invalid IR is rejected before anything is written
      Given the IR <problem>
      When I run the generator
      Then the command exits with a non-zero status
      And the error names the offending IR location
      And nothing is written to the output directory

      Examples:
        | problem                                              |
        | is not well-formed YAML                              |
        | is missing a required field                          |
        | contains a key the schema does not define            |
        | uses a scalar type other than String, Integer, Boolean or Real |
        | has a route whose path parameter has no matching input |
        | has a router that depends on two repositories        |

    @security
    Scenario Outline: Names that would escape the output directory are rejected
      Given an application container named "<name>"
      When I run the generator
      Then the command exits with a non-zero status
      And no file is written outside the output directory

      Examples:
        | name           |
        | ../escape      |
        | /etc/passwd    |
        | order\\service |
        | .              |

    @needs-decision
    Scenario: Refuse to overwrite a non-empty output directory
      # Proposed: refuse by default; regeneration over hand-written code is #14's concern.
      Given the output directory "out" already contains files
      When I run the generator into "out"
      Then the command exits with a non-zero status
      And the existing files are unchanged

  @issue-15
  Rule: Entities become SQLAlchemy 2.x models with the mapped column types and keys

    Scenario Outline: Scalar attributes map to Python and PostgreSQL types (Section 4.6)
      Given the entity "Customer" has the attribute "<attribute>" of UML type "<uml>" at multiplicity "1..1"
      When I run the generator
      Then "Customer.<attribute>" is declared as "Mapped[<python>]"
      And its column type renders as "<postgres>" in PostgreSQL DDL
      And the column is NOT NULL

      Examples:
        | attribute | uml     | python | postgres         |
        | email     | String  | str    | TEXT             |
        | points    | Integer | int    | BIGINT           |
        | active    | Boolean | bool   | BOOLEAN          |
        | balance   | Real    | float  | DOUBLE PRECISION |

    Scenario: Optional attributes are nullable (SQL-01)
      Given the entity "Customer" has the attribute "nickname" of UML type "String" at multiplicity "0..1"
      When I run the generator
      Then "Customer.nickname" is declared as "Mapped[str | None]"
      And the column permits NULL

    Scenario: The identifying attribute becomes a single-column primary key (SQL-02)
      Given the entity "Customer" has the attribute "id" of UML type "Integer" with isID true
      When I run the generator
      Then "Customer.id" is the table's only primary-key column with type BIGINT

    @needs-decision
    Scenario: Primary-key values are not generated by the database
      # Section 6, "Primary-key value generation". Proposed: application-supplied
      # until decided, because isID does not imply identity.
      When I run the generator
      Then "Customer.id" has no autoincrement, sequence or identity default

    Scenario: A required reference generates a NOT NULL foreign key (SQL-03 to SQL-06, SQL-08)
      Given an association with end "customer" typed by "Customer" at "1..1"
      And the other end "orders" typed by "Order" at "0..*"
      When I run the generator
      Then the table for "Order" has the column "customer_id" of type BIGINT, NOT NULL
      And "customer_id" references the primary key of "Customer" with ON DELETE RESTRICT
      And "Customer" has no foreign-key column for "orders"
      And "Order.customer" and "Customer.orders" are relationship attributes of each other

    Scenario: An optional reference generates a nullable foreign key (SQL-06)
      Given an association with end "customer" typed by "Customer" at "0..1"
      And the other end "orders" typed by "Order" at "0..*"
      When I run the generator
      Then "Order.customer_id" permits NULL
      And it references "Customer" with ON DELETE RESTRICT

    Scenario: A String primary key gives a TEXT foreign key (SQL-05)
      Given "Customer.id" is of UML type "String" with isID true
      And "Order" references "Customer" through the end "customer"
      When I run the generator
      Then "Order.customer_id" has type TEXT and Python type "str"

    @needs-decision
    Scenario: Table and column identifiers keep their modelled case
      # Section 6, "SQL identifier rendering". Proposed: quoted, case-preserved,
      # matching the CON-45 collision check.
      When I run the generator
      Then the DDL creates the table "Order" with quoted, case-preserved identifiers

    @security
    Scenario: Database connection settings come only from the environment
      When I run the generator
      Then the generated "db" package reads the connection URL from the "DATABASE_URL" environment variable
      And no generated file contains a hostname, username or password literal

    Scenario: Missing database configuration fails loudly
      Given the generated service is started without "DATABASE_URL"
      Then startup fails with an error naming "DATABASE_URL"
      And the error does not fall back to a default database

    Scenario: Generated models create the expected schema in a test database
      Given an empty PostgreSQL test database
      When the generated models' metadata creates all tables
      Then the tables "Customer" and "Order" exist with the columns above
      And deleting a "Customer" still referenced by an "Order" is rejected

  @issue-13
  Rule: Each application service becomes a runnable FastAPI app exposing its routes

    Background:
      Given "OrdersRouter" has the routes:
        | operation   | method | path        | inputs        | returns       |
        | listOrders  | GET    | /           |               | Order [0..*]  |
        | getOrder    | GET    | /{order_id} | order_id: Integer | Order [1..1] |
        | createOrder | POST   | /           | customer_id: Integer | Order [1..1] |
        | deleteOrder | DELETE | /{order_id} | order_id: Integer |             |

    Scenario: The generated app imports and starts
      When I run the generator
      And I import "order_service.app.main"
      Then the module exposes a FastAPI instance named "app"

    Scenario: Each router becomes an APIRouter with the modelled prefix
      When I run the generator
      Then "order_service.routers.orders_router" defines an APIRouter with prefix "/orders"
      And the app includes that router

    Scenario: OpenAPI exposes every modelled route
      When I run the generator and load the app's OpenAPI document
      Then it lists exactly these operations:
        | method | path               |
        | GET    | /orders/           |
        | GET    | /orders/{order_id} |
        | POST   | /orders/           |
        | DELETE | /orders/{order_id} |

    Scenario: Path parameters are typed from their UML input
      When I run the generator
      Then the handler for "getOrder" takes "order_id: int" as a path parameter
      And a request to "/orders/abc" is rejected with status 422

    @needs-decision
    Scenario: The base route keeps the literal prefix-plus-path URL (CON-39)
      # Proposed: "/orders" + "/" is served at "/orders/" with no implicit
      # redirect from "/orders", so the URL matches the model exactly.
      When I request "GET /orders"
      Then the response is not a redirect to "/orders/"

    @needs-decision
    Scenario: Fixed segments are registered before parameterised ones
      # Section 6, "Route registration order".
      Given "OrdersRouter" also has the route "GET /latest"
      When I run the generator
      Then "GET /orders/latest" is registered before "GET /orders/{order_id}"
      And a request to "/orders/latest" reaches the "latest" handler

    @needs-decision
    Scenario: Non-path inputs are placed in the request
      # Section 6, "Python/API generation". Proposed: primitive non-path inputs are
      # query parameters; entity inputs are the JSON body.
      When I run the generator
      Then "createOrder" takes "customer_id" as a required query parameter

    Scenario: Module and handler names follow Python conventions
      When I run the generator
      Then the router module is "orders_router.py"
      And the handler for "getOrder" is the function "get_order"

  @issue-14
  Rule: Typed schemas and stubs are generated, and unimplemented logic is explicit

    Scenario: Entity returns use a response schema, not the ORM model
      When I run the generator
      Then "order_service.schemas" defines a Pydantic model "OrderRead"
      And "OrderRead" has one field per scalar column of "Order" with the mapped Python type
      And the "getOrder" route declares "OrderRead" as its response model

    Scenario: Collection returns are lists (CON-52)
      When I run the generator
      Then the "listOrders" route declares "list[OrderRead]" as its response model

    @needs-decision
    Scenario: Relationships are represented by foreign-key values, not nested objects
      # Section 6, "Python/API generation". Proposed: no nested expansion, per 5.10.
      When I run the generator
      Then "OrderRead" has the field "customer_id: int"
      And "OrderRead" has no field "customer"

    @needs-decision
    Scenario Outline: Return multiplicity selects the HTTP response
      # Section 6. Proposed defaults below.
      Given a route returning <returns>
      When its handler completes normally
      Then the response status is <status>

      Examples:
        | returns               | status                           |
        | an entity at 1..1     | 200 with the body                |
        | an entity at 0..1     | 404 when the result is None      |
        | a collection at 0..*  | 200 with a JSON array            |
        | nothing               | 204 with no body                 |

    Scenario: Service and repository methods become typed stubs
      Given "OrderService" has the method "createOrder(customer_id: Integer): Order"
      When I run the generator
      Then "OrderService.create_order" has the signature "(self, customer_id: int) -> Order"
      And calling it raises NotImplementedError naming "OrderService.create_order"

    Scenario: Optional inputs with a null default become None defaults (CON-53)
      Given "OrderService" has the method "listOrders(status: String [0..1] = null): Order [0..*]"
      When I run the generator
      Then "OrderService.list_orders" has the parameter "status: str | None = None"

    Scenario: Routes call only the methods the model declares (REL-16, REL-17)
      Given "OrdersRouter.createOrder" depends on "OrderService.createOrder"
      When I run the generator
      Then the "createOrder" handler calls "OrderService.create_order"
      And the handler calls no other service or repository method

    Scenario: Dependencies are injected, not constructed globally
      When I run the generator
      Then "OrderService" receives "OrderRepository" through its constructor
      And the router obtains "OrderService" through a FastAPI dependency
      And no generated module creates a service or repository at import time

    Scenario: An unimplemented route reports itself instead of faking success
      Given the generated service with no hand-written implementations
      When I request "POST /orders/?customer_id=1"
      Then the response status is 501
      And the body names "OrderService.create_order" as not implemented

    @needs-decision
    Scenario: Regeneration never overwrites hand-written implementations
      # Proposed: generated code and user code live in separate files; the generator
      # owns only the generated files and leaves user files alone.
      Given I have implemented "OrderService.create_order" in the user implementation file
      When I change the IR and run the generator again
      Then my implementation is unchanged
      And the generated signatures reflect the new IR
