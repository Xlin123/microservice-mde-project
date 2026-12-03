import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;

/** Tests ModelSerializationCheck on XMI fixtures saved beside a copy of the shared profile. */
public class ModelSerializationCheckTest {
    static final String LATEST_NS = "http:///schemas/MicroservicesProfile/_YeqwwORgEfGGDt29Q2iLbA/5";
    static final String LATEST_DEFINITION = "_YerX0ORgEfGGDt29Q2iLbA";
    static final String OLDER_NS = "http:///schemas/MicroservicesProfile/_KMEvgORNEfGtPdePy1LCEg/4";
    static final String OLDER_DEFINITION = "_KMHLwORNEfGtPdePy1LCEg";
    static final String PROFILE_HREF = "../MicroservicesProfile/MicroservicesProfile.profile.uml";

    // Mirrors what Papyrus writes: stereotype applications follow the model at the root, and
    // containerPort is stored explicitly even though it equals the profile default.
    static final String VALID = """
            <?xml version="1.0" encoding="UTF-8"?>
            <xmi:XMI xmi:version="20131001" xmlns:xmi="http://www.omg.org/spec/XMI/20131001" \
            xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:MicroservicesProfile="NS" \
            xmlns:ecore="http://www.eclipse.org/emf/2002/Ecore" xmlns:uml="http://www.eclipse.org/uml2/5.0.0/UML" \
            xsi:schemaLocation="NS PROFILE#DEFINITION">
              <uml:Model xmi:id="model" name="Fixture">
                <packageImport xmi:type="uml:PackageImport" xmi:id="primitives">
                  <importedPackage xmi:type="uml:Model" href="pathmap://UML_LIBRARIES/UMLPrimitiveTypes.library.uml#_0"/>
                </packageImport>
                <packagedElement xmi:type="uml:Component" xmi:id="app" name="app">
                  <packagedElement xmi:type="uml:Class" xmi:id="router" name="OrderRouter">
                    <ownedOperation xmi:type="uml:Operation" xmi:id="route" name="getOrder">
                      <ownedParameter xmi:type="uml:Parameter" xmi:id="route.id" name="id">
                        <type xmi:type="uml:PrimitiveType" href="pathmap://UML_LIBRARIES/UMLPrimitiveTypes.library.uml#Integer"/>
                      </ownedParameter>
                    </ownedOperation>
                  </packagedElement>
                </packagedElement>
                <profileApplication xmi:type="uml:ProfileApplication" xmi:id="profileApplication">
                  <eAnnotations xmi:type="ecore:EAnnotation" xmi:id="profileApplication.definition" source="http://www.eclipse.org/uml2/2.0.0/UML">
                    <references xmi:type="ecore:EPackage" href="PROFILE#DEFINITION"/>
                  </eAnnotations>
                  <appliedProfile xmi:type="uml:Profile" href="PROFILE#_D47iUN3-EfGlcuXNC_n1HQ"/>
                </profileApplication>
              </uml:Model>
              <MicroservicesProfile:ApplicationService xmi:id="st-app" base_Component="app" hostPort="8000" containerPort="8080"/>
              <MicroservicesProfile:Router xmi:id="st-router" base_Class="router" prefix="/orders"/>
              <MicroservicesProfile:Route xmi:id="st-route" base_Operation="route" path="/{id}"/>
            </xmi:XMI>
            """.replace("PROFILE", PROFILE_HREF);

    static Path workspace;
    static int cases = 0;

    static String latest(String xmi) { return xmi.replace("NS", LATEST_NS).replace("DEFINITION", LATEST_DEFINITION); }

    static ModelSerializationCheck.Report check(String name, String xmi) throws IOException {
        Path model = workspace.resolve("models").resolve(name + ".uml");
        Files.writeString(model, xmi);
        return ModelSerializationCheck.check(model.toFile());
    }

    static void passes(String name, String xmi, List<String> expected) throws IOException {
        ModelSerializationCheck.Report report = check(name, xmi);
        if (!report.passed()) throw new AssertionError(name + ": expected a pass, got " + report.problems());
        List<String> described = report.applications().stream().map(ModelSerializationCheck.Application::describe).toList();
        if (!described.equals(expected)) throw new AssertionError(name + ": expected " + expected + ", got " + described);
        cases++;
    }

    static void fails(String name, String xmi, String expectedProblem) throws IOException {
        ModelSerializationCheck.Report report = check(name, xmi);
        if (report.passed()) throw new AssertionError(name + ": expected a failure");
        if (report.problems().stream().noneMatch(p -> p.contains(expectedProblem)))
            throw new AssertionError(name + ": expected a problem containing '" + expectedProblem + "', got " + report.problems());
        cases++;
    }

    static void equal(String name, Object expected, Object actual) {
        if (!expected.equals(actual)) throw new AssertionError(name + ": expected " + expected + ", got " + actual);
        cases++;
    }

    public static void main(String[] args) throws Exception {
        Path root = Path.of(args[0]);
        workspace = Files.createTempDirectory("model-check-test-");
        try {
            Files.createDirectories(workspace.resolve("models"));
            Files.createDirectories(workspace.resolve("MicroservicesProfile"));
            Files.copy(root.resolve("MicroservicesProfile/MicroservicesProfile.profile.uml"),
                    workspace.resolve("MicroservicesProfile/MicroservicesProfile.profile.uml"));
            run();
        } finally {
            try (var paths = Files.walk(workspace)) {
                for (Path p : paths.sorted(Comparator.reverseOrder()).toList()) Files.delete(p);
            }
        }
        System.out.println("Passed " + cases + " model serialization cases.");
    }

    static void run() throws IOException {
        passes("valid model keeps stereotypes and effective tagged values", latest(VALID), List.of(
                "«ApplicationService» Fixture::app hostPort=8000 containerPort=8080 (default)",
                "«Router» Fixture::app::OrderRouter prefix=/orders",
                "«Route» Fixture::app::OrderRouter::getOrder method=GET (default) path=/{id}"));

        ModelSerializationCheck.Report missing = ModelSerializationCheck.check(workspace.resolve("models/absent.uml").toFile());
        equal("missing model file", List.of("file not found: " + workspace.resolve("models/absent.uml")), missing.problems());
        fails("profile file is missing", latest(VALID).replace(PROFILE_HREF, "../Missing/Missing.profile.uml"), "unresolved reference");
        fails("unresolved primitive type", latest(VALID).replace("#Integer", "#NoSuchType"), "unresolved reference");
        fails("stereotype application without a base element", latest(VALID).replace(" base_Class=\"router\"", ""),
                "«Router» application st-router is not attached");
        fails("stereotype application pointing at a missing element", latest(VALID).replace("base_Class=\"router\"", "base_Class=\"gone\""), "cannot load model: Unresolved reference 'gone'");
        fails("model applies an older profile definition",
                VALID.replace("NS", OLDER_NS).replace("DEFINITION", OLDER_DEFINITION), "is applied at " + OLDER_NS);
        fails("profile not applied", latest(VALID).replaceAll("(?s)<profileApplication.*</profileApplication>", "")
                .replaceAll("<MicroservicesProfile:[^>]*/>", ""), "MicroservicesProfile is not applied");

        ModelSerializationCheck.Application router = new ModelSerializationCheck.Application(
                "st-router", "Router", "Fixture::app::OrderRouter", List.of("prefix=/orders"));
        ModelSerializationCheck.Application changed = new ModelSerializationCheck.Application(
                "st-router", "Router", "Fixture::app::OrderRouter", List.of("prefix=/orders/"));
        equal("identical round trip has no differences", List.of(),
                ModelSerializationCheck.roundTripDifferences(List.of(router), List.of(router)));
        equal("lost application is reported", List.of("lost on save and reload: «Router» Fixture::app::OrderRouter prefix=/orders"),
                ModelSerializationCheck.roundTripDifferences(List.of(router), List.of()));
        equal("changed tagged value is reported", List.of(
                        "lost on save and reload: «Router» Fixture::app::OrderRouter prefix=/orders",
                        "changed on save and reload: «Router» Fixture::app::OrderRouter prefix=/orders/"),
                ModelSerializationCheck.roundTripDifferences(List.of(router), List.of(changed)));
    }
}
