import re

from ..extensions import db
from ..models import LanguageRule, MonitorRule, MonitoredSystem

DEFAULT_LANGUAGE_RULES = [
    {
        "language_key": "java",
        "name": "Java",
        "description": "Java 应用默认监控 JAR、WAR、类文件和配置文件，排除构建与日志目录。",
        "include_patterns": ["*.jar", "*.war", "*.class", "*.properties", "*.yml", "*.yaml", "*.xml"],
        "exclude_patterns": ["logs/**", "temp/**", "cache/**", "target/**", "build/**", ".git/**"],
        "interval_seconds": 300,
        "stable_checks": 3,
        "session_window_minutes": 30,
    },
    {
        "language_key": "python",
        "name": "Python",
        "description": "Python 应用默认监控源码和配置文件，排除虚拟环境、缓存与日志目录。",
        "include_patterns": ["*.py", "*.pyi", "*.json", "*.yaml", "*.yml", "*.toml", "*.ini", "*.sql"],
        "exclude_patterns": [".venv/**", "venv/**", "__pycache__/**", ".pytest_cache/**", "logs/**", "temp/**", "cache/**", ".git/**"],
        "interval_seconds": 300,
        "stable_checks": 3,
        "session_window_minutes": 30,
    },
    {
        "language_key": "nodejs",
        "name": "Node.js",
        "description": "Node.js 应用默认监控 JS/TS 源码和配置，排除 node_modules 与构建产物。",
        "include_patterns": ["*.js", "*.cjs", "*.mjs", "*.ts", "*.tsx", "*.jsx", "*.json", "*.html", "*.css"],
        "exclude_patterns": ["node_modules/**", "dist/**", "build/**", "coverage/**", ".next/**", ".nuxt/**", ".git/**", "logs/**", "cache/**"],
        "interval_seconds": 300,
        "stable_checks": 3,
        "session_window_minutes": 30,
    },
    {
        "language_key": "c",
        "name": "C",
        "description": "C 项目默认监控源码、头文件和编译产物，排除构建输出目录。",
        "include_patterns": ["*.c", "*.h", "*.o", "*.a", "*.so", "*.dll", "*.exe"],
        "exclude_patterns": ["build/**", "out/**", "cmake-build-*/**", "target/**", ".git/**", "logs/**", "temp/**", "cache/**"],
        "interval_seconds": 300,
        "stable_checks": 3,
        "session_window_minutes": 30,
    },
    {
        "language_key": "cpp",
        "name": "C++",
        "description": "C++ 项目默认监控 C++ 源码、头文件和动态库，排除构建输出目录。",
        "include_patterns": ["*.cpp", "*.cc", "*.cxx", "*.h", "*.hpp", "*.hh", "*.o", "*.a", "*.so", "*.dll", "*.exe"],
        "exclude_patterns": ["build/**", "out/**", "cmake-build-*/**", "target/**", ".git/**", "logs/**", "temp/**", "cache/**"],
        "interval_seconds": 300,
        "stable_checks": 3,
        "session_window_minutes": 30,
    },
    {
        "language_key": "csharp",
        "name": "C#",
        "description": "C# / .NET 项目默认监控程序集、项目文件和配置文件，排除 bin、obj 与包目录。",
        "include_patterns": ["*.cs", "*.csproj", "*.sln", "*.dll", "*.exe", "*.config", "*.json"],
        "exclude_patterns": ["bin/**", "obj/**", ".vs/**", "packages/**", "TestResults/**", ".git/**", "logs/**", "temp/**", "cache/**"],
        "interval_seconds": 300,
        "stable_checks": 3,
        "session_window_minutes": 30,
    },
]


def slugify_language_key(value):
    slug = re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower()).strip("-")
    return slug or "custom"


def normalize_language_key(value):
    text = str(value or "").strip().lower()
    compact = re.sub(r"[\s_.\-/]+", "", text)
    if "node" in compact or "javascript" in compact:
        return "nodejs"
    if "c#" in text or "csharp" in compact or "dotnet" in compact:
        return "csharp"
    if "c++" in text or "cpp" in compact or "cxx" in compact:
        return "cpp"
    if "java" in compact:
        return "java"
    if "python" in compact:
        return "python"
    if re.search(r"(^|[^a-z])c([^a-z]|$)", text):
        return "c"
    return slugify_language_key(text)


def ensure_default_language_rules(commit=True):
    added = 0
    for definition in DEFAULT_LANGUAGE_RULES:
        existing = LanguageRule.query.filter_by(language_key=definition["language_key"]).first()
        if existing:
            continue
        rule = LanguageRule(
            language_key=definition["language_key"],
            name=definition["name"],
            description=definition["description"],
            include_patterns=list(definition["include_patterns"]),
            exclude_patterns=list(definition["exclude_patterns"]),
            interval_seconds=definition["interval_seconds"],
            stable_checks=definition["stable_checks"],
            session_window_minutes=definition["session_window_minutes"],
            builtin=True,
        )
        db.session.add(rule)
        added += 1
    if added and commit:
        db.session.commit()
    return added


def find_language_rule(language):
    with db.session.no_autoflush:
        ensure_default_language_rules()
        key = normalize_language_key(language)
        rule = LanguageRule.query.filter_by(language_key=key).first()
        if rule:
            return rule
        normalized_name = str(language or "").strip().casefold()
        for item in LanguageRule.query.all():
            if item.name.strip().casefold() == normalized_name:
                return item
    return None


def apply_language_rule(target_rule, language_rule):
    if target_rule is None or language_rule is None:
        return
    target_rule.include_patterns = list(language_rule.include_patterns or [])
    target_rule.exclude_patterns = list(language_rule.exclude_patterns or [])
    target_rule.interval_seconds = language_rule.interval_seconds
    target_rule.stable_checks = language_rule.stable_checks
    target_rule.session_window_minutes = language_rule.session_window_minutes


def systems_for_language_rule(language_rule, systems=None):
    systems = systems if systems is not None else MonitoredSystem.query.all()
    targets = []
    normalized_name = language_rule.name.strip().casefold()
    for system in systems:
        language = str(system.language or "").strip()
        if normalize_language_key(language) == language_rule.language_key or language.casefold() == normalized_name:
            targets.append(system)
    return targets


def apply_language_rule_to_matching_systems(language_rule):
    systems = systems_for_language_rule(language_rule)
    for system in systems:
        if system.rule is None:
            system.rule = MonitorRule()
        apply_language_rule(system.rule, language_rule)
    db.session.flush()
    return len(systems)