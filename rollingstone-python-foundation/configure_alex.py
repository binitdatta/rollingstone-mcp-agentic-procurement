import getpass
import os
from pathlib import Path

from dotenv import load_dotenv, set_key

env_file = Path(".env")

env_file.touch(mode=0o600, exist_ok=True)

os.chmod(env_file, 0o600)

load_dotenv(env_file)

credentials = {
    "ANTHROPIC_API_KEY": "Enter Anthropic API key: ",
    "ROLLINGSTONE_AI_CLIENT_SECRET":
        "Enter ai-procurement-employee client secret: ",
}

for key, prompt in credentials.items():

    value = os.environ.get(key, "").strip()

    if not value:
        value = getpass.getpass(prompt).strip()

    if not value:
        raise SystemExit(f"{key} is required")

    set_key(str(env_file), key, value)

set_key(
    str(env_file),
    "ANTHROPIC_MODEL",
    "claude-sonnet-4-6",
)

os.chmod(env_file, 0o600)

print("PASS: Credentials stored in .env")
print("PASS: File permissions restricted to owner")


gitignore = Path(".gitignore")

existing = (
    gitignore.read_text()
    if gitignore.exists()
    else ""
)

entries = [
    ".env",
    ".env.*",
    "!.env.example",
    ".venv/",
    "audit/",
    "__pycache__/",
    "*.pyc",
]

with gitignore.open("a") as file:

    for entry in entries:

        if entry not in existing.splitlines():
            file.write(f"\n{entry}\n")

print("PASS: Git exclusion configured")


Path(".env.example").write_text(
    "ANTHROPIC_API_KEY=\n"
    "ANTHROPIC_MODEL=claude-sonnet-4-6\n"
    "ROLLINGSTONE_AI_CLIENT_SECRET=\n"
)

print("PASS: Secret-free environment template created")


for filename in (
    "alex_agent.py",
    "alex_web.py",
    "validate_claude.py",
):

    path = Path(filename)

    if not path.exists():
        continue

    source = path.read_text()

    if "from dotenv import load_dotenv" not in source:

        source = (
            "from dotenv import load_dotenv\n"
            "from pathlib import Path\n\n"
            "load_dotenv(Path(__file__).resolve().parent / '.env')\n\n"
            + source
        )

    source = source.replace(
        'client_secret = getpass.getpass(\n'
        '        "Enter ai-procurement-employee client secret: "\n'
        '    ).strip()',

        'client_secret = (\n'
        '        os.environ.get("ROLLINGSTONE_AI_CLIENT_SECRET")\n'
        '        or getpass.getpass(\n'
        '            "Enter ai-procurement-employee client secret: "\n'
        '        )\n'
        '    ).strip()'
    )

    source = source.replace(
        'CLIENT_SECRET = getpass.getpass(\n'
        '        "Enter ai-procurement-employee client secret: "\n'
        '    ).strip()',

        'CLIENT_SECRET = (\n'
        '        os.environ.get("ROLLINGSTONE_AI_CLIENT_SECRET")\n'
        '        or getpass.getpass(\n'
        '            "Enter ai-procurement-employee client secret: "\n'
        '        )\n'
        '    ).strip()'
    )

    source = source.replace(
        'MODEL = "claude-sonnet-4-6"',
        'MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-6")'
    )

    if filename == "alex_web.py":

        if "import markdown" not in source:

            source = (
                "import markdown\n"
                "import bleach\n"
                "from markupsafe import Markup\n\n"
                + source
            )

        marker = 'app = Flask(__name__)'

        renderer = '''
def render_markdown(value):

    html = markdown.markdown(
        value or "",
        extensions=["tables", "fenced_code", "sane_lists"],
    )

    allowed_tags = [
        "p", "h1", "h2", "h3", "h4", "h5", "h6",
        "strong", "em", "b", "i",
        "table", "thead", "tbody", "tr", "th", "td",
        "ul", "ol", "li",
        "blockquote", "pre", "code", "hr", "br",
    ]

    cleaned = bleach.clean(
        html,
        tags=allowed_tags,
        attributes={},
        strip=True,
    )

    return Markup(cleaned)


'''

        if "def render_markdown(" not in source:

            assert marker in source

            source = source.replace(
                marker,
                renderer + marker,
                1,
            )

        source = source.replace(
            'answer=answer,',
            'answer=render_markdown(answer) if answer else None,'
        )

        source = source.replace(
            "white-space: pre-wrap;",
            "white-space: normal;"
        )

        css = """
        .answer table {
            width: 100%;
            border-collapse: collapse;
            margin: 20px 0;
            font-size: 14px;
        }
        .answer th {
            background: #0f172a;
            color: white;
            text-align: left;
            padding: 12px;
        }
        .answer td {
            padding: 12px;
            border: 1px solid #e2e8f0;
        }
        .answer tbody tr:nth-child(even) {
            background: #f8fafc;
        }
        .answer h2, .answer h3 {
            color: #1e3a8a;
            margin-top: 26px;
        }
        .answer hr {
            border: 0;
            border-top: 1px solid #e2e8f0;
            margin: 24px 0;
        }
        .answer li {
            margin-bottom: 8px;
        }
        .answer blockquote {
            border-left: 4px solid #2563eb;
            background: #f8fafc;
            padding: 12px 20px;
            margin-left: 0;
        }
        .answer code {
            background: #e2e8f0;
            padding: 2px 5px;
            border-radius: 4px;
        }
        """

        if ".answer table {" not in source:

            source = source.replace(
                "</style>",
                css + "\n</style>",
                1,
            )

    compile(source, str(path), "exec")

    path.write_text(source)

    print(f"PASS: Updated and syntax-validated {filename}")


print("\n==============================================")
print(" ALEX CONFIGURATION SUCCESSFUL")
print(" Credentials persisted securely in local .env")
print(" Sanitized Markdown rendering enabled")
print("==============================================\n")
