from pathlib import Path

# -----------------------------------------------------
# CONFIG
# -----------------------------------------------------

# Always use the directory containing this script
ROOT_DIR = Path(__file__).resolve().parent

OUTPUT_FILE = ROOT_DIR / "project_dump.md"

EXCLUDED_DIRS = {
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    "env",
    "dist",
    "build"
}

# -----------------------------------------------------
# FILE TYPES TO EXPORT
# -----------------------------------------------------

ALLOWED_EXTENSIONS = {
    ".js",
    ".jsx",
    ".html"
}

ENCODINGS = [
    "utf-8",
    "utf-8-sig",
    "latin-1",
    "cp1252"
]

# -----------------------------------------------------
# HELPERS
# -----------------------------------------------------

def is_inside_root(path: Path, root: Path) -> bool:
    """
    Ensure path is inside project root.
    Prevents accidental traversal outside ROOT_DIR.
    """
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def read_file_safely(filepath: Path):
    """
    Read file using multiple encodings.
    """
    for encoding in ENCODINGS:
        try:
            with open(filepath, "r", encoding=encoding) as f:
                return f.read()
        except Exception:
            continue

    return None


def should_skip(path: Path) -> bool:
    """
    Check if path contains excluded directories.
    """
    return any(part in EXCLUDED_DIRS for part in path.parts)


# -----------------------------------------------------
# GENERATE TREE
# -----------------------------------------------------

def generate_tree(root: Path) -> str:
    """
    Generate project tree containing only allowed files.
    """
    lines = [f"{root.name}/"]

    for path in sorted(root.rglob("*")):

        if not is_inside_root(path, root):
            continue

        if should_skip(path):
            continue

        if path.is_file():
            if path.suffix.lower() not in ALLOWED_EXTENSIONS:
                continue

        relative = path.relative_to(root)

        depth = len(relative.parts)
        indent = "│   " * (depth - 1)

        if path.is_dir():
            lines.append(f"{indent}├── {path.name}/")
        else:
            lines.append(f"{indent}├── {path.name}")

    return "\n".join(lines)


# -----------------------------------------------------
# COLLECT FILES
# -----------------------------------------------------

files_to_export = []

for path in ROOT_DIR.rglob("*"):

    if not is_inside_root(path, ROOT_DIR):
        continue

    if not path.is_file():
        continue

    if should_skip(path):
        continue

    if path.suffix.lower() not in ALLOWED_EXTENSIONS:
        continue

    files_to_export.append(path)

files_to_export.sort()

# -----------------------------------------------------
# EXPORT
# -----------------------------------------------------

with open(OUTPUT_FILE, "w", encoding="utf-8") as out:

    # -------------------------------------------------
    # PROJECT TREE
    # -------------------------------------------------

    out.write("# PROJECT STRUCTURE\n\n")

    out.write("```text\n")
    out.write(generate_tree(ROOT_DIR))
    out.write("\n```\n\n")

    # -------------------------------------------------
    # FILE CONTENTS
    # -------------------------------------------------

    for path in files_to_export:

        relative_path = path.relative_to(ROOT_DIR)

        print(f"Exporting: {relative_path}")

        content = read_file_safely(path)

        if content is None:
            print(f"Skipped unreadable file: {relative_path}")
            continue

        language = path.suffix.lower().replace(".", "")

        out.write(f"# FILE: {relative_path}\n\n")
        out.write(f"```{language}\n")
        out.write(content)
        out.write("\n```\n\n")

print(f"\nExport completed -> {OUTPUT_FILE}")
print(f"Exported {len(files_to_export)} files")