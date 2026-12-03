import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.util.*;
import org.eclipse.emf.common.util.Enumerator;
import org.eclipse.emf.common.util.URI;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EPackage;
import org.eclipse.emf.ecore.EStructuralFeature;
import org.eclipse.emf.ecore.resource.Resource;
import org.eclipse.emf.ecore.resource.ResourceSet;
import org.eclipse.emf.ecore.resource.impl.ResourceSetImpl;
import org.eclipse.emf.ecore.util.EcoreUtil;
import org.eclipse.uml2.uml.*;
import org.eclipse.uml2.uml.resources.util.UMLResourcesUtil;
import org.eclipse.uml2.uml.util.UMLUtil;

/**
 * Checks, without Papyrus, that a saved model keeps its MicroservicesProfile data.
 *
 * <p>A model passes when it loads with every reference resolved, applies the profile's latest
 * definition, every stereotype application is attached to an element, and saving and reloading
 * it yields the same stereotype applications and effective tagged values.
 *
 * <pre>
 * ModelSerializationCheck.Report report =
 *     ModelSerializationCheck.check(new File("MicroServiceModels/MicroServiceModels.uml"));
 * if (!report.passed()) report.problems().forEach(System.err::println);
 * </pre>
 */
public final class ModelSerializationCheck {
    static final String PROFILE_NAME = "MicroservicesProfile";

    private ModelSerializationCheck() {}

    /**
     * One stereotype application. {@code tags} holds every tagged value as {@code name=value},
     * suffixed with {@code (default)} when the value comes from the profile rather than the file.
     */
    public record Application(String id, String stereotype, String element, List<String> tags) {
        /** Returns a one-line form such as {@code «Router» Model::app::OrderRouter prefix=/orders}. */
        public String describe() {
            return ("«" + stereotype + "» " + element + " " + String.join(" ", tags)).strip();
        }
    }

    /** The outcome of checking one model file. An empty {@code problems} list means it passed. */
    public record Report(List<String> problems, List<Application> applications) {
        /** Returns true when no problem was found. */
        public boolean passed() { return problems.isEmpty(); }
    }

    /**
     * Loads {@code modelFile} with the resources it references, checks it and round-trips it in
     * memory. The file itself is never written.
     */
    public static Report check(File modelFile) {
        List<String> problems = new ArrayList<>();
        if (!modelFile.isFile()) return new Report(List.of("file not found: " + modelFile), List.of());
        URI uri = URI.createFileURI(modelFile.getAbsolutePath());
        Resource resource;
        try {
            resource = load(uri, null);
        } catch (IOException e) {
            return new Report(List.of("cannot load model: " + e.getMessage()), List.of());
        }
        problems.addAll(loadProblems(resource.getResourceSet()));
        problems.addAll(profileProblems(resource));
        List<Application> before = applications(resource, problems);
        if (!problems.isEmpty()) return new Report(problems, before);

        try {
            ByteArrayOutputStream saved = new ByteArrayOutputStream();
            resource.save(saved, null);
            // Reload under the original URI so relative hrefs such as ../MicroservicesProfile/
            // resolve exactly as they did for the file on disk.
            Resource reloaded = load(uri, saved.toByteArray());
            List<String> reloadProblems = new ArrayList<>(loadProblems(reloaded.getResourceSet()));
            List<Application> after = applications(reloaded, reloadProblems);
            reloadProblems.forEach(p -> problems.add("after save and reload: " + p));
            problems.addAll(roundTripDifferences(before, after));
        } catch (IOException e) {
            problems.add("cannot save and reload model in memory: " + e.getMessage());
        }
        return new Report(problems, before);
    }

    /** Loads {@code uri} into a fresh resource set, from {@code bytes} when given, else from disk. */
    static Resource load(URI uri, byte[] bytes) throws IOException {
        ResourceSet resources = new ResourceSetImpl();
        UMLResourcesUtil.init(resources);
        Resource resource = resources.createResource(uri);
        if (bytes == null) resource.load(null);
        else resource.load(new ByteArrayInputStream(bytes), null);
        EcoreUtil.resolveAll(resources);
        return resource;
    }

    /** Reports errors recorded on any loaded resource and every reference left unresolved. */
    static List<String> loadProblems(ResourceSet resources) {
        List<String> problems = new ArrayList<>();
        for (Resource r : resources.getResources()) {
            for (Resource.Diagnostic d : r.getErrors()) problems.add("error in " + r.getURI() + ": " + d.getMessage());
        }
        EcoreUtil.UnresolvedProxyCrossReferencer.find(resources).forEach((proxy, settings) -> {
            for (EStructuralFeature.Setting s : settings) {
                problems.add("unresolved reference " + EcoreUtil.getURI(proxy) + " from " + label(s.getEObject()));
            }
        });
        return problems;
    }

    /** Requires the profile to be applied, at the definition the profile currently declares. */
    static List<String> profileProblems(Resource resource) {
        Model model = (Model) EcoreUtil.getObjectByType(resource.getContents(), UMLPackage.Literals.MODEL);
        if (model == null) return List.of("no uml:Model at the root of the file");
        List<String> problems = new ArrayList<>();
        boolean isApplied = false;
        for (ProfileApplication application : model.getProfileApplications()) {
            Profile profile = application.getAppliedProfile();
            if (profile == null || profile.eIsProxy() || !PROFILE_NAME.equals(profile.getName())) continue;
            isApplied = true;
            EPackage applied = application.getAppliedDefinition(), latest = profile.getDefinition();
            if (applied == null || latest == null) {
                problems.add(PROFILE_NAME + " application has no resolvable definition");
            } else if (!Objects.equals(applied.getNsURI(), latest.getNsURI())) {
                problems.add(PROFILE_NAME + " is applied at " + applied.getNsURI() + " but the profile's latest definition is "
                        + latest.getNsURI() + "; re-apply the profile in Papyrus and save");
            }
        }
        if (!isApplied) problems.add(PROFILE_NAME + " is not applied to model " + model.getName());
        return problems;
    }

    /**
     * Collects the stereotype applications stored at the root of {@code resource}, sorted by
     * element and stereotype. Root objects that are not attached stereotype applications are
     * added to {@code problems}.
     */
    static List<Application> applications(Resource resource, List<String> problems) {
        List<Application> found = new ArrayList<>();
        for (EObject root : resource.getContents()) {
            if (root instanceof Element) continue;
            String id = resource.getURIFragment(root);
            Stereotype stereotype = UMLUtil.getStereotype(root);
            Element base = UMLUtil.getBaseElement(root);
            if (stereotype == null) {
                problems.add("root object " + id + " (" + root.eClass().getName() + ") is not a stereotype application");
            } else if (base == null) {
                problems.add("«" + stereotype.getName() + "» application " + id + " is not attached to any element");
            } else {
                found.add(new Application(id, stereotype.getName(), label(base), tags(root)));
            }
        }
        found.sort(Comparator.comparing(Application::element).thenComparing(Application::stereotype));
        return found;
    }

    /**
     * Reads effective values rather than only stored ones: EMF does not mark a value equal to
     * the profile default as set, even when Papyrus wrote it to the file.
     */
    static List<String> tags(EObject application) {
        List<String> tags = new ArrayList<>();
        for (EStructuralFeature feature : application.eClass().getEAllStructuralFeatures()) {
            if (feature.getName().startsWith(Extension.METACLASS_ROLE_PREFIX)) continue;
            String value = format(application.eGet(feature));
            tags.add(feature.getName() + "=" + value + (application.eIsSet(feature) ? "" : " (default)"));
        }
        return tags;
    }

    static String format(Object value) {
        if (value instanceof Enumerator literal) return literal.getName();
        if (value instanceof EObject element) return label(element);
        if (value instanceof Collection<?> values) {
            List<String> parts = new ArrayList<>();
            for (Object v : values) parts.add(format(v));
            return "[" + String.join(", ", parts) + "]";
        }
        return String.valueOf(value);
    }

    static String label(EObject object) {
        if (object instanceof NamedElement named && named.getQualifiedName() != null) return named.getQualifiedName();
        return EcoreUtil.getURI(object).toString();
    }

    /** Lists applications present on only one side of a save and reload. */
    static List<String> roundTripDifferences(List<Application> before, List<Application> after) {
        List<String> differences = new ArrayList<>();
        Set<Application> beforeSet = new HashSet<>(before), afterSet = new HashSet<>(after);
        for (Application a : before) if (!afterSet.contains(a)) differences.add("lost on save and reload: " + a.describe());
        for (Application a : after) if (!beforeSet.contains(a)) differences.add("changed on save and reload: " + a.describe());
        return differences;
    }

    /** Checks each model path given and exits 1 if any fails, or 2 when no path is given. */
    public static void main(String[] args) {
        if (args.length == 0) {
            System.err.println("usage: ModelSerializationCheck MODEL.uml...");
            System.exit(2);
        }
        boolean hasFailure = false;
        for (String path : args) {
            Report report = check(new File(path));
            hasFailure |= !report.passed();
            System.out.println((report.passed() ? "PASS " : "FAIL ") + path
                    + " (" + report.applications().size() + " stereotype applications)");
            report.problems().forEach(p -> System.out.println("  problem: " + p));
            report.applications().forEach(a -> System.out.println("  " + a.describe()));
        }
        System.exit(hasFailure ? 1 : 0);
    }
}
