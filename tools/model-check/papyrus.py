"""Locate the Papyrus jars and compile and run Java sources against them.

Used by check_model.py and run_tests.py. Example:

    jars = papyrus.jars(papyrus.plugins_dir(None))
    papyrus.compile_and_run([source], 'ModelSerializationCheck', ['model.uml'], jars)
"""
import os
import subprocess
import tempfile
from pathlib import Path

DEFAULT_PLUGIN_DIRS = (
    Path('/Applications/Papyrus.app/Contents/Eclipse/plugins'),
    Path.home() / 'Applications/papyrus-7.1/Papyrus/plugins',
)
JAR_PREFIXES = ('org.eclipse.emf.', 'org.eclipse.uml2.', 'org.eclipse.core.',
                'org.eclipse.equinox.', 'org.eclipse.osgi_')


def plugins_dir(explicit):
    """Return --plugins if given, else PAPYRUS_PLUGINS, else the first default that exists."""
    if explicit is not None:
        return explicit
    if os.environ.get('PAPYRUS_PLUGINS'):
        return Path(os.environ['PAPYRUS_PLUGINS'])
    for candidate in DEFAULT_PLUGIN_DIRS:
        if candidate.is_dir():
            return candidate
    return DEFAULT_PLUGIN_DIRS[0]


def jars(plugins):
    """Return the EMF and UML2 jars in plugins, or raise FileNotFoundError naming the directory."""
    found = sorted(p for p in plugins.glob('*.jar')
                   if p.name.startswith(JAR_PREFIXES) and '.source_' not in p.name)
    if not any(p.name.startswith('org.eclipse.uml2.uml_') for p in found):
        raise FileNotFoundError(f'UML2 jars not found in {plugins}; pass --plugins or set PAPYRUS_PLUGINS')
    return found


def compile_and_run(sources, main_class, args, classpath_jars):
    """Compile sources into a temporary directory and run main_class; return its exit code."""
    classpath = os.pathsep.join(str(p) for p in classpath_jars)
    with tempfile.TemporaryDirectory(prefix='model-check-') as classes:
        subprocess.run(['javac', '-encoding', 'UTF-8', '-cp', classpath, '-d', classes,
                        *map(str, sources)], check=True)
        return subprocess.run(['java', '-cp', classes + os.pathsep + classpath,
                               main_class, *args], check=False).returncode
