# -*- coding: utf-8 -*-
"""
Code validation and normalization functions.
"""
import re

import ast

# --------------------- VALIDATION -----------------
FORBIDDEN = [
    # OS / system / processes
    r"\bimport\s+os\b",
    r"\bos\.",                      # os.remove, os.system, etc.
    r"\bimport\s+sys\b",
    r"\bsys\.",                     # sys.exit, sys.path hacks
    r"\bsubprocess\b",
    r"\bctypes\b",
    r"\bthreading\b",
    r"\bmultiprocessing\b",

    # Network / IO / dynamic imports / code exec
    r"\brequests\b",
    r"\bsocket\b",
    r"__import__\(",
    r"\beval\(",
    r"\bexec\(",
    r"\bopen\s*\(",
    r"shutil",
    r"win32",
    r"registry",

    # Revit / Dynamo patterns you don’t want in generated scripts
    r"(?<!\.)\bLevel\s*\(",         # direct Level() construction (instead of proper APIs)
    r"from\s+Autodesk\.Revit\.UI\s+import\s+TaskDialog",
    r"\bTaskDialog\.Show\s*\(",
    r"\bTransactionManager\.",      # Dynamo-style transaction manager
    r"\bAutodesk\.DesignScript\.",  # Dynamo DesignScript APIs

    r"\bTransactionGroup\s*\(",
    r"\bAutodesk\.",
    r"OfClass\s*\(\s*type\s*\(",

    # Wrong transaction sources / patterns
    r"from\s+pyrevit\.revit\s+import\s+Transaction",
    r"\bpyrevit\.revit\b",
    r"\bdoc\.Transaction\s*\(",

    r"from\s+pyrevit\.revit\s+import\s+Transaction",
    r"from\s+pyrevit\s+import\s+revit",
    r"\bpyrevit\.revit\b",
    r"\bTransactionManager\b",
    r"\bTransactionManager\.Instance\b",
    r"\bdoc\.Transaction\s*\(",
]

def validate_code(code_text):
    issues = []

    # Basic checks
    if not code_text or len(code_text.strip()) < 10:
        issues.append("Empty or too short code.")
    if len(code_text) > 60000:
        issues.append("Code too long (>60k chars).")
    if "Delete" in code_text or "DeleteElements" in code_text:
        issues.append("Deletion detected: Delete/DeleteElements not allowed.")

    # Regex-based checks (your original)
    for p in FORBIDDEN:
        if re.search(p, code_text):
            issues.append("Blocked pattern detected: " + p)

    # ---------- AST PARSING ----------
    try:
        tree = ast.parse(code_text)
    except Exception as e:
        issues.append("Code failed to parse (syntax error): {0}".format(e))
        return issues

    # Walk through AST for dangerous operations
    class Validator(ast.NodeVisitor):

        banned_imports = {
            "os", "sys", "subprocess", "requests", "socket",
            "multiprocessing", "threading", "pathlib",
            "shutil"
        }

        banned_calls = {
            "eval", "exec", "compile", "open", "system",
            "popen", "remove", "rmdir", "mkdir"
        }

        def visit_Import(self, node):
            for alias in node.names:
                if alias.name.split('.')[0] in self.banned_imports:
                    issues.append("Forbidden import detected: {0}".format(alias.name))
            self.generic_visit(node)

        def visit_ImportFrom(self, node):
            if node.module and node.module.split('.')[0] in self.banned_imports:
                issues.append("Forbidden import-from detected: {0}".format(node.module))
            self.generic_visit(node)

        def visit_Call(self, node):
            # ----- 1) Check banned function names -----
            if isinstance(node.func, ast.Name):
                if node.func.id in self.banned_calls:
                    issues.append("Forbidden function call: {0}()".format(node.func.id))

                # Enforce correct Transaction usage: Transaction(doc, "...")
                if node.func.id == "Transaction":
                    # Must have at least one argument and first must be `doc`
                    if not node.args:
                        issues.append("Transaction(...) must be called as Transaction(doc, \"...\").")
                    else:
                        first_arg = node.args[0]
                        if not (isinstance(first_arg, ast.Name) and first_arg.id == "doc"):
                            issues.append(
                                "First argument to Transaction(...) must be `doc`; "
                                "use Transaction(doc, \"...\")."
                            )

            # ----- 2) Check attribute calls like os.remove(), doc.Transaction(...) -----
            if isinstance(node.func, ast.Attribute):
                attr_full = "{0}.{1}".format(getattr(node.func.value, 'id', ''), node.func.attr)

                # Dangerous stdlib / IO / network calls
                for bad in ["os.", "sys.", "subprocess.", "requests.", "shutil."]:
                    if attr_full.startswith(bad):
                        issues.append("Dangerous call detected: {0}".format(attr_full))

                # Block doc.Transaction(...)
                if getattr(node.func.value, "id", None) == "doc" and node.func.attr == "Transaction":
                    issues.append(
                        "Do not call doc.Transaction(...); "
                        "use Transaction(doc, \"...\") instead."
                    )

            # Continue walking the tree
            self.generic_visit(node)


        def visit_While(self, node):
            # Detect infinite loops
            if isinstance(node.test, ast.Constant) and node.test.value is True:
                issues.append("Potential infinite loop detected: while True")
            self.generic_visit(node)

    Validator().visit(tree)

    # ---------- Ensure code uses a Revit Transaction ----------
    if "Transaction(" not in code_text and "with revit.Transaction" not in code_text:
        issues.append("No Revit Transaction detected. Every edit must be wrapped in a Transaction.")

    # ---------- Ensure code does not break Revit API patterns ----------
    if "doc = Document()" in code_text:
        issues.append("Illegal: Cannot instantiate Revit Document manually.")

    if "Autodesk.Revit.UI.UIApplication()" in code_text:
        issues.append("Illegal: Cannot instantiate UIApplication manually.")

    # ---------- Sanity - must manipulate something ----------
    if "FilteredElementCollector" not in code_text and "Create" not in code_text:
        issues.append("No element creation/collection code detected — script may be a no-op.")

    # Simple heuristic: if the script creates/modifies elements,
    # require an explicit Transaction(...) in the code.
    creates_elements = any(
        kw in code_text
        for kw in [
            "Wall.Create", "Floor.Create", "RoofBase", "NewFamilyInstance",
            "doc.Create", "Create(doc", "PlaceGroup", "CreateNew"
        ]
    )
    if creates_elements and "Transaction(" not in code_text:
        issues.append(
            "Element creation detected (e.g. Wall.Create) but no Transaction(...) "
            "found. Wrap modifications inside Transaction(doc, \"...\")."
        )

    return issues

def normalize_code(code_text):
    cleaned = []
    for ln in code_text.splitlines():
        if "import clr" in ln or "AddReference(" in ln:
            continue
        cleaned.append(ln)
    return "\n".join(cleaned)

