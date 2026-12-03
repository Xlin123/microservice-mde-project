# Model serialization and profile applications

Issue #5. How a Papyrus model is stored, which files a tool must load together, and how
to hand a saved model to the transformation pipeline.

## What must be loaded together

```mermaid
flowchart LR
    model["MicroServiceModels/&lt;model&gt;.uml"] -- "../MicroservicesProfile/... (relative)" --> profile["MicroservicesProfile/MicroservicesProfile.profile.uml"]
    model -- "pathmap://UML_LIBRARIES/" --> prims["UMLPrimitiveTypes.library.uml (in UML2 jar)"]
    profile -- "pathmap://UML_METAMODELS/, UML_LIBRARIES/" --> uml2["UML metamodel and libraries (in UML2 jar)"]
    di[".di / .notation / .aird"] -. "diagrams only, not needed" .-> model
```

| Resource | Needed by the pipeline | Why |
|---|---|---|
| `<model>.uml` | Yes | Elements and stereotype applications. |
| `MicroservicesProfile.profile.uml` | Yes | Defines the stereotypes and tag types. Referenced by a relative path, so keep the `MicroServiceModels/` and `MicroservicesProfile/` folders side by side. |
| `pathmap://UML_LIBRARIES/UMLPrimitiveTypes.library.uml` and other `pathmap://` resources | Yes | Primitive types. Supplied by the `org.eclipse.uml2.uml.resources` jar once `UMLResourcesUtil.init` is called. |
| `.di`, `.notation`, `.aird` | No | Papyrus and Sirius diagram state only. |

## How the profile data is stored

- Each stereotype application is a separate root element after `uml:Model`, linked to its
  element by `base_<Metaclass>`, for example
  `<MicroservicesProfile:Router base_Class="..." prefix="/bookings"/>`. If the link breaks,
  the element silently becomes plain UML.
- The profile file keeps every definition Papyrus has generated (currently v0 to v5). A model
  records which one it uses in its `profileApplication` annotation. After the profile is
  changed, a model must be re-applied to the latest definition (Papyrus asks on opening).
- Tagged values equal to the profile default are not marked as set in EMF, even when written
  to the file (`containerPort="8080"`, and `method` omitted for GET routes). Read the
  effective value, never "is it set?" or the raw XML.
- A tag with no profile default reads as the type's default: `hostPort` reads `0` when it was
  never entered. CON-13 rejects that.

## Checking a model

```bash
python3 tools/model-check/check_model.py MicroServiceModels/MicroServiceModels.uml MicroServiceModels/OrderMicroserviceDemo.uml
```

The check needs only the EMF and UML2 jars that come with Papyrus, not Epsilon. It looks in
`/Applications/Papyrus.app/Contents/Eclipse/plugins`, then
`~/Applications/papyrus-7.1/Papyrus/plugins`. Override with `--plugins` or `PAPYRUS_PLUGINS`.

A model fails when:

- the file, the profile or any referenced element cannot be resolved;
- `MicroservicesProfile` is not applied, or is applied at an older definition than the latest;
- a stereotype application is not attached to an element;
- saving it with EMF and reloading it changes any stereotype application or effective tagged
  value. The round trip is in memory; the file is never written.

On success it prints each stereotype application and its effective tagged values, with
`(default)` marking values that come from the profile. Run it after every Papyrus save, and
before running the transformation.

Tests: `python3 tools/model-check/run_tests.py`.

The check does not validate modelling rules; that is the EVL suite in `validation/`.

## Handing a model to the pipeline

1. Pull, and run `check_model.py` on the model. It must print `PASS`.
2. Give the pipeline the path to the `.uml` file inside the checkout, so the relative profile
   path resolves. Do not copy the `.uml` file on its own.
3. Load it as `ModelSerializationCheck.load` does, and read tags with `getValue`, which returns
   effective values:

```java
ResourceSet resources = new ResourceSetImpl();
UMLResourcesUtil.init(resources);
Resource resource = resources.getResource(URI.createFileURI(new File(path).getAbsolutePath()), true);
EcoreUtil.resolveAll(resources);
Model model = (Model) EcoreUtil.getObjectByType(resource.getContents(), UMLPackage.Literals.MODEL);
for (Element element : model.allOwnedElements()) {
    Stereotype router = element.getAppliedStereotype("MicroservicesProfile::Router");
    if (router != null) System.out.println(element.getValue(router, "prefix"));
}
```

If the transformation is written in Epsilon instead, use its UML model driver on the same
`.uml` path; it loads the same resources.

## Verification record

| Check | Booking model (`MicroServiceModels.uml`) | Order demo (`OrderMicroserviceDemo.uml`) |
|---|---|---|
| `check_model.py`, headless load and round trip | Pass, 11 applications | Pass, 13 applications |
| Close and reopen in Papyrus, stereotypes and tags in the Properties view match `check_model.py` | Not yet done | Not yet done |
