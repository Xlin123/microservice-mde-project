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
# CON-xx). The IR format is documentation/generalized-system-schema.yaml, and
# output/system.yaml, generated from the UML model, is the source of truth
# (generator/tests/test_system_yaml.py). Steps name IR concepts rather than its keys.
# Decisions are in decisions.md.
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
      And "out" contains exactly one project directory, "order-service"
      And "out/order-service" contains the packages "order_service" and "order_service_generated"

    Scenario: Directory and package names are derived from container names
      # Decided: decisions.md 34 and 39.
      Given the application container is named "OrderApplication"
      When I run the generator
      Then its project directory is named "order-application"
      And its packages are named "order_application" and "order_application_generated"

    @security
    Scenario: Output from the flat layout is refused
      # Decided: decisions.md 40.
      Given "out/order_service/main.py" or "out/order_service_generated" exists
      When I run the generator into "out"
      Then the command exits with a non-zero status
      And the error names the leftover path and where to move the client code
      And nothing in "out" changes

    Scenario: Each project declares the dependencies it was tested with
      # Decided: decisions.md 41 and 42.
      When I run the generator into "out"
      Then "out/order-service/pyproject.toml" lists fastapi, pydantic, sqlalchemy, psycopg and uvicorn
      And its dev group lists pytest, ruff and ty
      And each range starts at the version locked in "generator/uv.lock" and admits it
      And rerunning the generator leaves an edited "pyproject.toml" unchanged

    Scenario: Generated and client code pass the project's own checks
      # Decided: decisions.md 43.
      When I run the generator into "out"
      And I run ruff check, ruff format --check and ty check in "out/order-service"
      Then each exits with status 0

    Scenario: Regeneration refuses a manifest that lost a needed dependency
      # Decided: decisions.md 44.
      Given "out/order-service/pyproject.toml" no longer lists "uvicorn"
      When I run the generator into "out"
      Then the command exits with a non-zero status
      And the error names "uvicorn (dependencies)"
      And nothing in "out" changes

    Scenario: Database containers do not get their own Python project
      When I run the generator
      Then no project directory is generated for "orders-db"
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

    Scenario: Only the generator's own package is ever replaced
      # Decided: decisions.md 18.
      Given the output directory "out" already contains other files
      When I run the generator into "out"
      Then "out/order-service/order_service_generated" is replaced whole
      And every other file in "out" is unchanged

    @security
    Scenario: A directory the generator did not create is never replaced
      Given "out/order-service/order_service_generated" exists without the generator's marker, or is a symbolic link
      When I run the generator into "out"
      Then the command exits with a non-zero status
      And nothing in "out" changes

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

    Scenario: Primary-key values are not generated by the database
      # Decided: decisions.md 28.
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

    Scenario: Table and column identifiers keep their modelled case
      # Decided: decisions.md 29.
      When I run the generator
      Then the DDL creates the table "Order" with quoted, case-preserved identifiers

    @security
    Scenario: Database connection settings come only from the environment
      When I run the generator
      Then "order_service_generated.db.session" reads the URL of "orders-db" from "ORDERS_DB_URL"
      And no generated file contains a hostname, username or password literal

    Scenario: Missing database configuration fails loudly
      Given the scaffolded service is started without "ORDERS_DB_URL"
      Then importing "order_service.main" fails with an error naming "ORDERS_DB_URL"
      And the error does not fall back to a default database

    Scenario: Generated models create the expected schema in a test database
      Given an empty PostgreSQL test database
      When the generated models' metadata creates all tables
      Then the tables "Customer" and "Order" exist with the columns above
      And deleting a "Customer" still referenced by an "Order" is rejected

    Scenario: Repositories receive the engines of their databases
      # Decided: decisions.md 31.
      When I run the generator
      Then "OrderRepository" receives "orders_db_engine: sqlalchemy.Engine" through its constructor
      And "order_service/main.py" creates the engine once and passes it in

  @issue-13
  Rule: Each application service becomes a runnable FastAPI app exposing its routes

    Background:
      Given "OrdersRouter" has the routes:
        | operation   | method | path        | inputs        | returns       |
        | listOrders  | GET    | /           |               | Order [0..*]  |
        | getOrder    | GET    | /{order_id} | order_id: Integer | Order [1..1] |
        | createOrder | POST   | /           | customer_id: Integer | Order [1..1] |
        | deleteOrder | DELETE | /{order_id} | order_id: Integer |             |

    Scenario: The scaffolded service starts
      # Architecture: architecture.md.
      When I run the generator
      And I import "order_service.main"
      Then the module exposes a FastAPI instance named "app"
      And it was built by "order_service_generated.app.create_app"

    Scenario: Each router becomes an abstract class and a builder with the modelled prefix
      When I run the generator
      Then "order_service_generated.routers" defines the abstract class "OrdersRouter"
      And "build_orders_router" registers its routes under "/orders" with the tag "OrdersRouter"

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
      Then "OrdersRouter.get_order" takes "order_id: int"
      And a request to "/orders/abc" is rejected with status 422

    Scenario: The HTTP interface follows the model, not the implementation
      # Decided: decisions.md 24.
      Given a router implementation whose "get_order" declares other parameters
      When the app serves it
      Then OpenAPI still shows only the modelled parameter "order_id: int"

    Scenario: The base route keeps the literal prefix-plus-path URL (CON-39)
      # Decided: decisions.md 12.
      When I request "GET /orders"
      Then the response is not a redirect to "/orders/"

    Scenario: Fixed segments are registered before parameterised ones
      # Decided: decisions.md 13.
      Given "OrdersRouter" also has the route "GET /latest"
      When I run the generator
      Then "GET /orders/latest" is registered before "GET /orders/{order_id}"
      And a request to "/orders/latest" reaches the "latest" handler

    Scenario: Non-path inputs are placed in the request
      # Decided: decisions.md 14.
      When I run the generator
      Then "createOrder" takes "customer_id" as a required query parameter
      And a route with an "Order" input takes it as the required JSON body

    Scenario: Method names follow Python conventions
      When I run the generator
      Then the method for "getOrder" is "get_order"

  @issue-14
  Rule: Typed schemas and abstract interfaces are generated; logic lives only in client code

    Scenario: Entity returns use a response schema, not the ORM model
      When I run the generator
      Then "order_service_generated.schemas" defines a Pydantic model "OrderSchema"
      And "OrderSchema" has one field per scalar column of "Order" with the mapped Python type
      And the "getOrder" route declares "OrderSchema" as its response model

    Scenario: Collection returns are lists (CON-52)
      When I run the generator
      Then the "listOrders" route declares "list[OrderSchema]" as its response model

    Scenario: Relationships are represented by foreign-key values, not nested objects
      # Decided: decisions.md 15.
      When I run the generator
      Then "OrderSchema" has the field "customer_id: int"
      And "OrderSchema" has no field "customer"

    Scenario Outline: Return multiplicity selects the HTTP response
      # Decided: decisions.md 16 and 36.
      Given a route returning <returns>
      When its handler completes normally
      Then the response status is <status>

      Examples:
        | returns               | status                           |
        | an entity at 1..1     | 200 with the body                |
        | an entity at 0..1     | 404 when the result is None      |
        | a collection at 0..*  | 200 with a JSON array            |
        | nothing               | 204 with no body                 |

    Scenario: Service and repository methods become abstract methods
      Given "OrderService" has the method "createOrder(customer_id: Integer): Order"
      When I run the generator
      Then "order_service_generated.services.OrderService.create_order" is abstract
      And its signature is "(self, *, customer_id: int) -> schemas.OrderSchema"

    Scenario: Optional inputs become keyword arguments defaulting to None
      Given "OrderService" has the method "listOrders(status: String [0..1]): Order [0..*]"
      When I run the generator
      Then "OrderService.list_orders" has the parameter "status: str | None = None"

    Scenario: Dependencies are injected through constructors
      When I run the generator
      Then "OrderService" receives "order_repository: OrderRepository" through its constructor
      And "OrdersRouter" receives "order_service: OrderService" through its constructor
      And no generated module creates a service or repository at import time

    Scenario: Services are built after the services they depend on
      # Decided: decisions.md 25.
      Given "OrderService" depends on "PricingService", declared after it
      When I run the generator
      Then "order_service/main.py" builds "PricingService" before "OrderService"
      And cyclic service dependencies are rejected

    Scenario: The first run scaffolds stub implementations
      When I run the generator into an empty directory
      Then "order_service" holds "OrdersRouterImpl", "OrderServiceImpl" and "OrderRepositoryImpl"
      And each stub method raises "NotImplementedOperation" naming its model operation

    Scenario: An unimplemented route reports itself instead of faking success
      Given the scaffolded service with no hand-written implementations
      When I request "GET /orders/1"
      Then the response status is 501
      And the body names "OrdersRouter.getOrder" as not implemented

    @security
    Scenario: Other NotImplementedErrors do not leak their message
      Given a route implementation raising NotImplementedError("internal detail")
      When I request it
      Then the response status is 500 and does not contain "internal detail"

    Scenario: Regeneration never overwrites hand-written implementations
      # Decided: decisions.md 18.
      Given I have implemented "OrdersRouter.get_order" in "order_service/routers.py"
      When I change the IR and run the generator again
      Then my implementation is unchanged
      And the generated abstractions reflect the new IR
      And an implementation missing a new abstract method fails at startup, naming the method

  Rule: Each project builds into an image only after its checks pass

    # Decided: decisions.md 45 to 47. generator/tests/test_image.py builds and runs
    # the images of output/system.yaml.

    Background:
      Given I ran the generator and "uv lock" in "out/order-service"

    Scenario: The image serves the modelled routes as an unprivileged user
      When I build "order_service_generated/Dockerfile" from "out/order-service"
      And I run the image with each database URL set
      Then "/openapi.json" lists exactly the modelled routes
      And the server runs as a non-root user on the modelled container port

    Scenario: A type error in hand-written code fails the build
      Given a scaffolded method in "order_service/routers.py" returns a value of the wrong type
      When I build "order_service_generated/Dockerfile" from "out/order-service"
      Then the build fails at ty check
      And no image is created

    Scenario: A client missing a newly modelled method fails the startup test
      Given the model gains the method "OrderService.archiveOrder"
      When I run the generator into "out" again
      And I run pytest in "out/order-service"
      Then the startup test fails naming "archive_order"

    Scenario: Only allowlisted files enter the build context
      Given "out/order-service" also holds ".env", ".venv/" and "notes.txt"
      When I build the check stage
      Then its "/app" holds only "pyproject.toml", "uv.lock", both packages and "tests"

