"""Validate only the website portion of the mesh monorepo."""
import ast
from pathlib import Path
from jinja2 import Environment
ROOT = Path(__file__).resolve().parents[2]
def allowed(p):
    return p == 'app.py' or (p.startswith(('lib/', 'routes/')) and p.endswith(('.py','.mjs'))) or (p.startswith('templates/') and p.endswith('.html')) or (p.startswith('static/') and not p.endswith(('.pyc','.log','.env')))
def validate(files):
    env = Environment()
    for name, data in files.items():
        if name.endswith('.py'):
            ast.parse(data, filename=name)
        if name.startswith('templates/') and name.endswith('.html'):
            env.parse(data.decode())
if __name__ == '__main__':
    files = {str(p.relative_to(ROOT)):p.read_bytes() for p in ROOT.rglob('*') if p.is_file() and allowed(str(p.relative_to(ROOT)))}
    validate(files)
    print(f'Validated {len(files)} website source files')
